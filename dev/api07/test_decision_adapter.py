"""Synthetic responses + injected view only; no live API/bridge/device evidence."""

import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from decision_adapter import AdapterError, DecisionAdapter, HostReplyError, ReceiptLookupError, SubmissionError
from decision_adapter import build_request, parse_decision


CHECKPOINT = {"checkpoint_id": "checkpoint-synthetic-1", "allowed_choices": ["continue_local", "pause", "stop"]}


def response(choice="pause", **extra):
    decision = {"checkpoint_id": CHECKPOINT["checkpoint_id"], "choice": choice, **extra}
    return {
        "id": "resp_synthetic_1", "status": "completed", "model": "gpt-6.1-sol",
        "reasoning": {"effort": "high"}, "service_tier": "default",
        "usage": {"input_tokens": 5, "output_tokens": 6, "total_tokens": 11},
        "output": [{"type": "reasoning"}, {"type": "message", "status": "completed", "role": "assistant",
                    "content": [{"type": "output_text", "text": json.dumps(decision)}]}],
    }


class SyntheticView:
    """Scripted facade shape, not a SessionHost or any actual protocol."""

    def __init__(self):
        self.checkpoint = copy.deepcopy(CHECKPOINT)
        self.calls = []
        self.receipts = {}
        self.reply = {"status": "returned", "result": {"synthetic": True}, "retry_allowed": False}
        self.submit_error = None
        self.inspect_error = None
        self.save_receipt = True
        self.current_reply = None
        self.on_read = None

    def get_checkpoint(self, task_id):
        self.calls.append(("get", task_id))
        if self.on_read:
            callback, self.on_read = self.on_read, None
            callback()
        if self.current_reply is not None:
            return self.current_reply
        return {"status": "returned", "result": {"task_id": task_id, "checkpoint": self.checkpoint}}

    def submit_decision(self, task_id, checkpoint_id, choice, *, request_id):
        self.calls.append(("submit", task_id, checkpoint_id, choice, request_id))
        reply = {**self.reply, "request_id": request_id}
        if self.save_receipt:
            self.receipts[request_id] = reply
        if self.submit_error:
            raise self.submit_error
        return reply

    def inspect_request(self, request_id):
        self.calls.append(("inspect", request_id))
        if self.inspect_error:
            raise self.inspect_error
        result = {"status": "not_found", "request_id": request_id}
        if request_id in self.receipts:
            result.update(status="found", receipt=self.receipts[request_id])
        return {"status": "returned", "result": result, "retry_allowed": False}


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="api07-adapter-synthetic-")
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "audit.sqlite3"
        self.view = SyntheticView()
        self.adapter = DecisionAdapter(self.view, self.path)
        self.addCleanup(self.adapter.close)

    def submit(self, body=None, request_id="local-1", evidence_kind="synthetic_response"):
        return self.adapter.submit("task-synthetic-1", CHECKPOINT, response() if body is None else body,
                                   request_id=request_id, api_request_id="req_synthetic_1", evidence_kind=evidence_kind)

    def submit_count(self):
        return sum(call[0] == "submit" for call in self.view.calls)

    def test_pause_submission_trace_and_receipt(self):
        result = self.submit()
        self.assertEqual(self.submit_count(), 1)
        self.assertFalse(result["replayed"])
        self.assertEqual(result["receipt_lookup"]["result"]["receipt"], result["submit_reply"])
        stored = json.loads(self.adapter._stored("local-1"))
        self.assertEqual(stored["api"]["actual_model"], "gpt-6.1-sol")
        self.assertEqual(stored["api"]["evidence_kind"], "synthetic_response")
        self.assertEqual(stored["api"]["usage"]["total_tokens"], 11)
        self.assertEqual(self.view.calls[1], ("submit", "task-synthetic-1", CHECKPOINT["checkpoint_id"], "pause", "local-1"))

    def test_request_projects_only_opaque_id_and_choices(self):
        cp = {**CHECKPOINT, "store": {"authorization": "synthetic-secret"}, "path": "C:/private/example", "token": "sk-" + "x" * 24}
        payload = build_request(cp)
        self.assertEqual(json.loads(payload["input"]), CHECKPOINT)
        text = json.dumps(payload)
        for forbidden in ("synthetic-secret", "C:/private/example", "sk-" + "x" * 24):
            self.assertNotIn(forbidden, text)
        schema = payload["text"]["format"]["schema"]
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["choice"]["enum"], CHECKPOINT["allowed_choices"])
        for cp in ({**CHECKPOINT, "checkpoint_id": "C:/private/file"},
                   {**CHECKPOINT, "checkpoint_id": "sk-" + "x" * 24},
                   {**CHECKPOINT, "allowed_choices": ["continue_local"]},
                   {**CHECKPOINT, "allowed_choices": ["pause", "shell"]}):
            with self.subTest(cp=cp), self.assertRaises(AdapterError):
                build_request(cp)

    def test_extra_commands_coordinates_source_and_budget_rejected(self):
        for extra in ({"command": "tap"}, {"x": 10}, {"source": "actual_codex"},
                      {"budget": 10}, {"api_request_id": "forged"}, {"usage": {}}, {"runtime": {}}):
            with self.subTest(extra=extra), self.assertRaises(AdapterError):
                self.submit(response(**extra))
        self.assertEqual(self.view.calls, [])
        self.assertEqual(self.adapter.db.execute("SELECT COUNT(*) FROM requests").fetchone()[0], 0)

    def test_cross_checkpoint_and_disallowed_choice(self):
        for body in (response(checkpoint_id="different"), response(choice="tap")):
            with self.assertRaises(AdapterError):
                self.submit(body)
        cp = {**CHECKPOINT, "allowed_choices": ["pause"]}
        with self.assertRaises(AdapterError):
            parse_decision(response("continue_local"), cp)
        self.assertEqual(self.view.calls, [])

    def test_review_prose_empty_markdown_duplicate_keys_rejected(self):
        for text in ("源码没有明显问题", "", "```json\n{}\n```", "null", "[]",
                     '{"checkpoint_id":"checkpoint-synthetic-1","choice":"pause","choice":"stop"}'):
            body = response()
            body["output"][1]["content"][0]["text"] = text
            with self.subTest(text=text), self.assertRaises(AdapterError):
                self.submit(body)
        self.assertEqual(self.view.calls, [])

    def test_incomplete_refusal_tool_and_interrupted_messages_rejected(self):
        bodies = []
        for status in ("incomplete", "failed", "cancelled", "in_progress", "queued"):
            bodies.append({**response(), "status": status})
        bodies.extend([{**response(), "error": {"code": "synthetic"}},
                       {**response(), "incomplete_details": {"reason": "max_output_tokens"}},
                       {**response(), "output": []}])
        for mutation in ("refusal", "function_call", "message_incomplete", "extra_message", "extra_text"):
            body = response()
            if mutation == "refusal":
                body["output"][1]["content"] = [{"type": "refusal", "refusal": "synthetic"}]
            elif mutation == "function_call":
                body["output"].append({"type": "function_call", "name": "tap"})
            elif mutation == "message_incomplete":
                body["output"][1]["status"] = "incomplete"
            elif mutation == "extra_message":
                body["output"].append(copy.deepcopy(body["output"][1]))
            else:
                body["output"][1]["content"].append({"type": "output_text", "text": "{}"})
            bodies.append(body)
        for body in bodies:
            with self.subTest(body=body), self.assertRaises(AdapterError):
                self.submit(body)
        self.assertEqual(self.view.calls, [])

    def test_trace_is_required_and_never_taken_from_decision(self):
        body = response()
        body["usage"]["total_tokens"] = 99
        with self.assertRaisesRegex(AdapterError, "INVALID_API_USAGE"):
            self.submit(body)
        with self.assertRaisesRegex(AdapterError, "INVALID_API_EVIDENCE_KIND"):
            self.submit(evidence_kind="actual_codex")
        self.assertEqual(self.view.calls, [])

    def test_credential_shaped_metadata_is_rejected_before_journal(self):
        for field in ("model", "id", "service_tier"):
            body = response()
            body[field] = "prefix_sk-" + "SYNTHETIC_ONLY" * 2
            with self.subTest(field=field), self.assertRaises(AdapterError):
                self.submit(body)
        self.assertEqual(self.view.calls, [])
        self.assertEqual(self.adapter.db.execute("SELECT COUNT(*) FROM requests").fetchone()[0], 0)

    def test_checkpoint_changed_between_model_and_submission(self):
        self.view.checkpoint["checkpoint_id"] = "checkpoint-synthetic-2"
        with self.assertRaisesRegex(AdapterError, "CHECKPOINT_CHANGED"):
            self.submit()
        self.assertEqual(self.submit_count(), 0)
        self.view.checkpoint = {**CHECKPOINT, "allowed_choices": ["stop"]}
        with self.assertRaisesRegex(AdapterError, "CHECKPOINT_CHANGED"):
            self.submit()
        self.assertEqual(self.submit_count(), 0)

    def test_blocked_checkpoint_preserves_original_reply(self):
        self.view.current_reply = {"status": "blocked", "reason": "synthetic_owner_changed"}
        with self.assertRaises(HostReplyError) as caught:
            self.submit()
        self.assertIs(caught.exception.reply, self.view.current_reply)
        self.assertEqual(self.submit_count(), 0)

    def test_host_expiry_stop_reconciliation_and_generation_errors_preserved(self):
        for index, reason in enumerate(("expired", "STOP", "reconciliation", "owner_changed", "generation_changed", "frame_changed", "consumed")):
            self.view.reply = {"status": "blocked", "reason": "synthetic_" + reason, "retry_allowed": False}
            result = self.submit(request_id="blocked-" + str(index))
            self.assertEqual(result["submit_reply"]["reason"], "synthetic_" + reason)
            self.assertEqual(result["receipt_lookup"]["result"]["receipt"], result["submit_reply"])
        self.assertEqual(self.submit_count(), 7)

    def test_repeated_consumed_request_only_inspects(self):
        self.submit()
        self.view.checkpoint["checkpoint_id"] = "consumed-and-replaced"
        result = self.submit()
        self.assertTrue(result["replayed"])
        self.assertIsNone(result["submit_reply"])
        self.assertEqual(self.submit_count(), 1)
        self.assertEqual(sum(c[0] == "get" for c in self.view.calls), 1)

    def test_same_id_different_choice_is_conflict(self):
        self.submit()
        with self.assertRaisesRegex(AdapterError, "LOCAL_REQUEST_ID_CONFLICT"):
            self.submit(response("stop"))
        self.assertEqual(self.submit_count(), 1)

    def test_lost_reply_found_survives_reopen_without_resubmit(self):
        self.view.submit_error = ConnectionResetError("synthetic lost reply")
        with self.assertRaises(SubmissionError) as caught:
            self.submit()
        self.assertIs(caught.exception.original_error, self.view.submit_error)
        self.assertEqual(caught.exception.receipt_lookup["result"]["status"], "found")
        reopened = DecisionAdapter(self.view, self.path)
        self.addCleanup(reopened.close)
        result = reopened.recover("local-1")
        self.assertEqual(result["result"]["status"], "found")
        self.submit()
        self.assertEqual(self.submit_count(), 1)

    def test_lost_reply_not_found_never_authorizes_resend(self):
        self.view.save_receipt = False
        self.view.submit_error = TimeoutError("synthetic timeout")
        with self.assertRaises(SubmissionError) as caught:
            self.submit()
        self.assertEqual(caught.exception.receipt_lookup["result"]["status"], "not_found")
        self.assertEqual(self.submit()["receipt_lookup"]["result"]["status"], "not_found")
        self.assertEqual(self.submit_count(), 1)

    def test_lost_reply_and_failed_lookup_both_errors_explicit(self):
        self.view.submit_error = TimeoutError("synthetic timeout")
        self.view.inspect_error = ConnectionError("synthetic lookup failure")
        with self.assertRaises(SubmissionError) as caught:
            self.submit()
        self.assertIs(caught.exception.lookup_error, self.view.inspect_error)
        self.assertIs(caught.exception.original_error, self.view.submit_error)
        with self.assertRaises(ConnectionError):
            self.adapter.recover("local-1")
        self.assertEqual(self.submit_count(), 1)

    def test_uncertain_receipt_does_not_become_success_or_resubmit(self):
        self.view.reply = {"status": "uncertain", "reason": "synthetic_disconnected", "retry_allowed": False}
        result = self.submit()
        self.assertEqual(result["submit_reply"]["status"], "uncertain")
        self.assertEqual(self.submit()["receipt_lookup"]["result"]["receipt"]["status"], "uncertain")
        self.assertEqual(self.submit_count(), 1)

    def test_post_submit_lookup_failure_preserves_original_reply_and_cause(self):
        for status in ("returned", "blocked", "uncertain"):
            with self.subTest(status=status):
                self.view.reply = dict(status=status, detail="synthetic private reply", retry_allowed=False)
                self.view.inspect_error = ValueError("synthetic private lookup failure")
                with self.assertRaises(ReceiptLookupError) as caught:
                    self.submit(request_id=status)
                error = caught.exception
                self.assertEqual(error.request_id, status)
                self.assertIs(error.submit_reply, self.view.receipts[status])
                self.assertEqual(error.submit_reply["status"], status)
                self.assertIs(error.lookup_error, self.view.inspect_error)
                self.assertIs(error.__cause__, self.view.inspect_error)
                self.assertEqual(str(error), "RECEIPT_LOOKUP_FAILED:" + status)
                with self.assertRaises(ValueError) as direct:
                    self.adapter.recover(status)
                self.assertIs(direct.exception, self.view.inspect_error)
                self.view.inspect_error = None
                reopened = DecisionAdapter(self.view, self.path)
                self.addCleanup(reopened.close)
                result = reopened.submit("task-synthetic-1", CHECKPOINT, response(), request_id=status,
                                         api_request_id="req_synthetic_1", evidence_kind="synthetic_response")
                self.assertTrue(result["replayed"])
                self.assertIsNone(result["submit_reply"])
                self.assertEqual(result["receipt_lookup"]["result"]["receipt"], error.submit_reply)
        self.assertEqual(self.submit_count(), 3)

    def test_post_submit_failed_lookup_then_not_found_does_not_resend(self):
        self.view.save_receipt = False
        self.view.inspect_error = ValueError("synthetic malformed endpoint")
        with self.assertRaises(ReceiptLookupError) as caught:
            self.submit()
        self.assertEqual(caught.exception.submit_reply["status"], "returned")
        self.view.inspect_error = None
        replay = self.submit()
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["receipt_lookup"]["result"]["status"], "not_found")
        self.assertEqual(self.submit_count(), 1)

    def test_journal_failure_prevents_submit(self):
        self.adapter.db.execute("PRAGMA query_only = ON")
        with self.assertRaises(sqlite3.OperationalError):
            self.submit()
        self.assertEqual(self.submit_count(), 0)

    def test_competing_adapter_same_id_only_one_submit(self):
        second = DecisionAdapter(self.view, self.path)
        self.addCleanup(second.close)
        self.view.on_read = lambda: second.submit(
            "task-synthetic-1", CHECKPOINT, response(), request_id="local-1",
            api_request_id="req_synthetic_1", evidence_kind="synthetic_response")
        result = self.submit()
        self.assertTrue(result["replayed"])
        self.assertEqual(self.submit_count(), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
