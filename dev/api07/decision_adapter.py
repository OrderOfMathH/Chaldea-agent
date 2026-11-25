"""Offline candidate: narrow Responses parsing and original SessionTaskView calls.

No HTTP client, credential reads, game operations or production-root selection.
The caller supplies the view, its checkpoint and transport-observed API metadata.
"""

import json
import re
import sqlite3


CHOICES = ("continue_local", "pause", "stop")
EVIDENCE_KINDS = ("synthetic_response", "observed_api_response")


class AdapterError(ValueError):
    pass


class HostReplyError(AdapterError):
    def __init__(self, reply):
        super().__init__("HOST_CHECKPOINT_NOT_RETURNED")
        self.reply = reply


class SubmissionError(RuntimeError):
    def __init__(self, request_id, original_error, receipt_lookup, lookup_error):
        super().__init__("SUBMISSION_INTERRUPTED_LOOKUP_ONLY:" + request_id)
        self.request_id = request_id
        self.original_error = original_error
        self.receipt_lookup = receipt_lookup
        self.lookup_error = lookup_error


class ReceiptLookupError(RuntimeError):
    def __init__(self, request_id, submit_reply, lookup_error):
        super().__init__("RECEIPT_LOOKUP_FAILED:" + request_id)
        self.request_id = request_id
        self.submit_reply = submit_reply
        self.lookup_error = lookup_error


def _identifier(value):
    # Only opaque identifiers enter a model request, never paths or free text.
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", value):
        raise AdapterError("INVALID_OPAQUE_IDENTIFIER")
    if re.search(r"sk-[A-Za-z0-9_-]{16,}", value):
        raise AdapterError("CREDENTIAL_SHAPED_IDENTIFIER")
    return value


def checkpoint_fields(checkpoint):
    if not isinstance(checkpoint, dict):
        raise AdapterError("INVALID_CHECKPOINT")
    checkpoint_id = _identifier(checkpoint.get("checkpoint_id"))
    choices = checkpoint.get("allowed_choices")
    if not isinstance(choices, list) or not choices \
            or any(not isinstance(c, str) or c not in CHOICES for c in choices) \
            or len(set(choices)) != len(choices):
        raise AdapterError("INVALID_ALLOWED_CHOICES")
    return {"checkpoint_id": checkpoint_id, "allowed_choices": list(choices)}


def build_request(checkpoint):
    """Unsent candidate for pause/stop wiring only; no visual decision evidence."""
    fields = checkpoint_fields(checkpoint)
    if not any(c in fields["allowed_choices"] for c in ("pause", "stop")):
        raise AdapterError("NO_NON_ACTION_CHOICE_FOR_WIRING_TEST")
    return {
        "model": "gpt-6.1-sol", "reasoning": {"effort": "high"},
        "service_tier": "default", "store": False, "stream": False,
        "tools": [], "max_output_tokens": 4096,
        "instructions": (
            "Return only the checkpoint_id and one allowed choice. "
            "This is a pause/stop wiring test with no game observations. "
            "Choose pause if allowed, otherwise stop. Do not infer game state. "
            "Do not include commands, coordinates, provenance or budget claims."
        ),
        "input": json.dumps(fields, ensure_ascii=True),
        "text": {"format": {
            "type": "json_schema", "name": "checkpoint_decision", "strict": True,
            "schema": {
                "type": "object", "additionalProperties": False,
                "properties": {
                    "checkpoint_id": {"type": "string", "enum": [fields["checkpoint_id"]]},
                    "choice": {"type": "string", "enum": fields["allowed_choices"]},
                },
                "required": ["checkpoint_id", "choice"],
            },
        }},
    }


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AdapterError("DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def parse_decision(response, checkpoint):
    fields = checkpoint_fields(checkpoint)
    if not isinstance(response, dict) or response.get("status") != "completed" \
            or response.get("error") is not None \
            or response.get("incomplete_details") is not None:
        raise AdapterError("RESPONSE_NOT_COMPLETED")
    output = response.get("output")
    if not isinstance(output, list):
        raise AdapterError("INVALID_OUTPUT")
    messages = []
    for item in output:
        if not isinstance(item, dict):
            raise AdapterError("INVALID_OUTPUT")
        if item.get("type") == "reasoning":
            continue
        if item.get("type") != "message":
            raise AdapterError("UNEXPECTED_OUTPUT_ITEM")
        messages.append(item)
    if len(messages) != 1:
        raise AdapterError("EXPECTED_ONE_MESSAGE")
    message = messages[0]
    content = message.get("content")
    if message.get("role") != "assistant" or message.get("status") != "completed" \
            or not isinstance(content, list) or len(content) != 1 \
            or not isinstance(content[0], dict) or content[0].get("type") != "output_text" \
            or not isinstance(content[0].get("text"), str):
        raise AdapterError("EXPECTED_COMPLETED_DECISION_TEXT")
    try:
        decision = json.loads(content[0]["text"], object_pairs_hook=_unique_object)
    except json.JSONDecodeError as error:
        raise AdapterError("INVALID_DECISION_JSON") from error
    if not isinstance(decision, dict) or set(decision) != {"checkpoint_id", "choice"}:
        raise AdapterError("UNEXPECTED_DECISION_FIELDS")
    if decision["checkpoint_id"] != fields["checkpoint_id"]:
        raise AdapterError("CROSS_CHECKPOINT_DECISION")
    if not isinstance(decision["choice"], str) or decision["choice"] not in fields["allowed_choices"]:
        raise AdapterError("CHOICE_NOT_ALLOWED")
    return decision


def _trace(response, api_request_id, evidence_kind):
    # Outer envelope/header metadata belongs to the trusted local API caller.
    # It is trace data, never SessionHost authentication or proof of a live call.
    if evidence_kind not in EVIDENCE_KINDS:
        raise AdapterError("INVALID_API_EVIDENCE_KIND")
    usage = response.get("usage")
    keys = ("input_tokens", "output_tokens", "total_tokens")
    if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0 for k in keys) \
            or usage["input_tokens"] + usage["output_tokens"] != usage["total_tokens"]:
        raise AdapterError("INVALID_API_USAGE")
    reasoning = response.get("reasoning")
    if not isinstance(reasoning, dict):
        raise AdapterError("MISSING_API_EFFORT")
    model = response.get("model")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", model) \
            or re.search(r"sk-[A-Za-z0-9_-]{16,}", model):
        raise AdapterError("INVALID_API_MODEL")
    return {
        "evidence_kind": evidence_kind,
        "api_request_id": _identifier(api_request_id),
        "api_response_id": _identifier(response.get("id")),
        "actual_model": model,
        "actual_effort": _identifier(reasoning.get("effort")),
        "actual_service_tier": _identifier(response.get("service_tier")),
        "usage": {k: usage[k] for k in keys},
    }


class DecisionAdapter:
    def __init__(self, view, journal_path):
        self.view = view
        self.db = sqlite3.connect(journal_path)
        # A committed original ID survives a lost reply/process restart. Host
        # dedup alone cannot enforce the caller's stronger lookup-only rule.
        self.db.execute("CREATE TABLE IF NOT EXISTS requests (request_id TEXT PRIMARY KEY, intent TEXT NOT NULL)")
        self.db.commit()

    def close(self):
        self.db.close()

    def _stored(self, request_id):
        row = self.db.execute("SELECT intent FROM requests WHERE request_id = ?", (request_id,)).fetchone()
        return row[0] if row else None

    def recover(self, request_id):
        if self._stored(request_id) is None:
            raise AdapterError("LOCAL_REQUEST_NOT_RECORDED")
        return self.view.inspect_request(request_id)

    def submit(self, task_id, checkpoint, response, *, request_id, api_request_id, evidence_kind):
        if not isinstance(request_id, str) or not request_id or len(request_id) > 160:
            raise AdapterError("INVALID_LOCAL_REQUEST_ID")
        decision = parse_decision(response, checkpoint)
        trace = _trace(response, api_request_id, evidence_kind)
        intent = json.dumps({"task_id": _identifier(task_id), "decision": decision, "api": trace}, sort_keys=True)
        stored = self._stored(request_id)
        if stored is not None:
            if stored != intent:
                raise AdapterError("LOCAL_REQUEST_ID_CONFLICT")
            return {"request_id": request_id, "replayed": True, "submit_reply": None,
                    "receipt_lookup": self.recover(request_id)}

        current = self.view.get_checkpoint(task_id)
        if not isinstance(current, dict) or current.get("status") != "returned":
            raise HostReplyError(current)
        result = current.get("result")
        if not isinstance(result, dict) or result.get("task_id") != task_id:
            raise AdapterError("HOST_CHECKPOINT_TASK_MISMATCH")
        latest = checkpoint_fields(result.get("checkpoint"))
        if latest["checkpoint_id"] != decision["checkpoint_id"] \
                or decision["choice"] not in latest["allowed_choices"]:
            raise AdapterError("CHECKPOINT_CHANGED")
        try:
            with self.db:
                self.db.execute("INSERT INTO requests VALUES (?, ?)", (request_id, intent))
        except sqlite3.IntegrityError:
            # Another local caller may have committed this ID after our SELECT.
            if self._stored(request_id) != intent:
                raise AdapterError("LOCAL_REQUEST_ID_CONFLICT")
            return {"request_id": request_id, "replayed": True, "submit_reply": None,
                    "receipt_lookup": self.recover(request_id)}
        try:
            reply = self.view.submit_decision(task_id, decision["checkpoint_id"], decision["choice"],
                                              request_id=request_id)
        except Exception as original_error:
            receipt, lookup_error = None, None
            try:
                receipt = self.recover(request_id)
            except Exception as error:
                lookup_error = error
            raise SubmissionError(request_id, original_error, receipt, lookup_error) from original_error
        # Preserve blocked/uncertain and the original receipt verbatim. A returned
        # continue_local is a recorded choice, not a successful game action.
        try:
            receipt = self.recover(request_id)
        except Exception as lookup_error:
            raise ReceiptLookupError(request_id, reply, lookup_error) from lookup_error
        return {"request_id": request_id, "replayed": False, "submit_reply": reply,
                "receipt_lookup": receipt}
