"""Offline only: no real credentials, sockets, or product files."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch
import urllib.error
import urllib.request
import urllib.response
from email.message import Message

import client


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="offline-fixture-", dir=client.ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.root_patch = patch.object(client, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo"):
            blocker = patch(target, side_effect=AssertionError("NETWORK_DISABLED"))
            blocker.start()
            self.addCleanup(blocker.stop)
        for name, value in (('ARCHIVED_NETWORK_DISABLED',False), ('SHORT_PRIOR_ATTEMPT', {'request_name': 'p1-client-review', 'started_at': '2000-01-01T00:00:00+00:00', 'model': 'gpt-6.1-sol', 'effort': 'high', 'service_tier': 'default', 'status': 'failed', 'cost_status': 'unknown', 'usage': None, 'request_id': None, 'response_id': None, 'http_status': None, 'response_status': None, 'actual_model': None, 'actual_effort': None, 'actual_service_tier': None, 'elapsed_seconds': 1.0, 'estimated_cost_usd': None, 'reserved_micro_usd': 100000, 'finished_at': '2000-01-01T00:00:01+00:00', 'error_code': 'REQUEST_TIMEOUT'})):
            setting=patch.object(client,name,value)
            setting.start()
            self.addCleanup(setting.stop)
        self.key = "sk-" + "OFFLINE_SYNTHETIC_CREDENTIAL" * 2
        self.key_path = self.root / "fixture-key.txt"
        self.key_path.write_text(self.key, encoding="utf-8")
        read_key = client.read_key
        def fixture_key_only(path):
            self.assertEqual(Path(path).resolve(), self.key_path.resolve())
            return read_key(path)
        key_reader = patch.object(client, "read_key", side_effect=fixture_key_only)
        key_reader.start()
        self.addCleanup(key_reader.stop)
        self.ledger_path = self.root / "ledger.json"
        client.write_new(self.ledger_path, {"round": client.ROUND, "attempts": []})
        for source in client.SOURCES:
            (self.root / source).write_text("# fixture source\n", encoding="utf-8")
        client.prepare()

    def body(self, **changes):
        value = {
            "id": "resp_fixture", "model": client.MODEL, "status": "completed",
            "service_tier": "default", "reasoning": {"effort": "high"},
            "error": None, "incomplete_details": None,
            "usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150,
                      "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 25}},
            "output": [{"type": "reasoning"}, {"type": "message", "role": "assistant",
                       "status": "completed", "content": [{"type": "output_text",
                       "text": "A concrete review finding."}]}],
        }
        value.update(changes)
        return value

    def response(self, **changes):
        return 200, "req_fixture", json.dumps(self.body(**changes)).encode()

    def invoke(self, response=None, error=None, command="run"):
        def reply(payload, key, received_headers):
            if error is not None:
                if not callable(error):
                    raise error
                result = error(payload, key, received_headers)
            else:
                result = response or self.response()
            status, request_id, raw = result
            received_headers(status, request_id)
            return raw
        out, err = io.StringIO(), io.StringIO()
        with patch.object(client, "post_once", side_effect=reply) as transport, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = client.main([command, "--key-file", str(self.key_path)])
        return code, out.getvalue() + err.getvalue(), transport.call_count

    def invoke_opener(self, response=None, error=None, command="run"):
        output = io.StringIO()
        with patch("urllib.request.OpenerDirector.open", return_value=response, side_effect=error) as opened, \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = client.main([command, "--key-file", str(self.key_path)])
        self.assertNotIn(self.key, output.getvalue() + self.ledger_path.read_text())
        return code, output.getvalue(), opened.call_count

    def attempts(self):
        return client.read_json(self.ledger_path)["attempts"]

    def assert_error(self, expected, **kwargs):
        code, output, calls = self.invoke(**kwargs)
        self.assertEqual(code, 1)
        self.assertIn(expected, output)
        self.assertNotIn(self.key, output)
        return calls

    def prepare_short_case(self):
        prior = json.loads(json.dumps(client.SHORT_PRIOR_ATTEMPT))
        client.save_ledger({"round": client.ROUND, "attempts": [prior]})
        client.prepare_short()
        return prior

    def short_response(self, text="API07_OK", **changes):
        body = self.body(**changes)
        body["output"][1]["content"][0]["text"] = text
        return 200, "req_short", json.dumps(body).encode()

    def prepare_r2_case(self):
        self.prepare_short_case()
        self.assertEqual(self.invoke(self.short_response(), command="run-short")[0], 0)
        prior = self.attempts()
        client.prepare_review_r2()
        return prior

    def test_r2_appends_once_without_changing_two_prior_records(self):
        prior = self.prepare_r2_case()
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)
        code, output, calls = self.invoke(command="run-review-r2")
        self.assertEqual((code, calls), (0, 1))
        self.assertEqual(self.attempts()[:2], prior)
        record = self.attempts()[2]
        self.assertEqual(record["request_name"], client.REVIEW_R2_NAME)
        self.assertEqual(record["reserved_micro_usd"], 250000)
        self.assertEqual(record["scope_source"], client.REVIEW_R2_SCOPE)
        self.assertTrue((self.root / "prepared" / client.REVIEW_R2_NAME / "review.txt").exists())
        self.assertEqual(self.assert_error("REQUEST_LIMIT_EXCEEDED", command="run-review-r2"), 0)
        self.assertEqual(sum(r["reserved_micro_usd"] for r in self.attempts()), 370000)

    def test_r2_prepare_has_fixed_scope_settings_and_no_attempt(self):
        prior = self.prepare_r2_case()
        folder = self.root / "prepared" / client.REVIEW_R2_NAME
        payload, manifest = client.review_r2_material()
        self.assertEqual(client.read_json(folder / "request.json"), payload)
        self.assertEqual((folder / "input.txt").read_text(), payload["input"])
        self.assertEqual([s["path"] for s in manifest["sources"]],
                         ["dev/api07/client.py", "dev/api07/test_client.py", "dev/api07/api07.cmd"])
        for key, value in {"model": "gpt-6.1-sol", "reasoning": {"effort": "high"},
                           "service_tier": "default", "store": False, "tools": [],
                           "max_output_tokens": 4096, "prompt_cache_options": {"ttl": "30m"}}.items():
            self.assertEqual(payload[key], value)
        self.assertIn("at most 5", payload["instructions"])
        self.assertLessEqual(manifest["estimated_max_usd"], 0.25)
        self.assertEqual(self.attempts(), prior)

    def test_r2_rejects_changed_config_text_manifest_and_source(self):
        self.prepare_r2_case()
        folder = self.root / "prepared" / client.REVIEW_R2_NAME
        payload = client.read_json(folder / "request.json")
        for change in ({"model": "other"}, {"max_output_tokens": 4097},
                       {"instructions": "different task"}, {"tools": [{"type": "web_search"}]}):
            with self.subTest(change=change):
                (folder / "request.json").write_text(client.dump(dict(payload, **change)))
                self.assertEqual(self.assert_error("REQUEST_CONFIG_CHANGED", command="run-review-r2"), 0)
        changed = dict(payload, input=payload["input"] + "unlisted material")
        (folder / "request.json").write_text(client.dump(changed))
        (folder / "input.txt").write_text(changed["input"])
        self.assertEqual(self.assert_error("REVIEW_R2_SOURCE_OR_MANIFEST_CHANGED", command="run-review-r2"), 0)
        (folder / "request.json").write_text(client.dump(payload))
        (folder / "input.txt").write_text(payload["input"])
        original_manifest = (folder / "manifest.json").read_text()
        manifest = json.loads(original_manifest)
        manifest["sources"].append({"path": "unapproved.py"})
        (folder / "manifest.json").write_text(client.dump(manifest))
        self.assertEqual(self.assert_error("REVIEW_R2_SOURCE_OR_MANIFEST_CHANGED", command="run-review-r2"), 0)
        (folder / "manifest.json").write_text(original_manifest)
        (self.root / "client.py").write_text("# changed after preparation\n")
        self.assertEqual(self.assert_error("REVIEW_R2_SOURCE_OR_MANIFEST_CHANGED", command="run-review-r2"), 0)

    def test_r2_rejects_pending_other_unknown_and_extra_attempt(self):
        prior = self.prepare_r2_case()
        variants = [prior[:1], [dict(prior[0], error_code="NETWORK_ERROR"), prior[1]]]
        variants += [[prior[0], dict(prior[1], **change)] for change in (
            {"status": "pending"}, {"cost_status": "unknown"}, {"short_text_match": False},
            {"reserved_micro_usd": 1}, {"request_name": "other"})]
        for attempts in variants:
            with self.subTest(attempts=attempts):
                client.save_ledger({"round": client.ROUND, "attempts": attempts})
                self.assertEqual(self.assert_error("REVIEW_R2_HISTORY_NOT_AUTHORIZED", command="run-review-r2"), 0)
        client.save_ledger({"round": client.ROUND, "attempts": prior + [{"status": "pending"}]})
        self.assertEqual(self.assert_error("REQUEST_LIMIT_EXCEEDED", command="run-review-r2"), 0)

    def test_r2_total_budget_and_input_size_stop_without_truncation(self):
        prior = self.prepare_r2_case()
        with patch.object(client, "BUDGET_MICRO_USD", 369999):
            self.assertEqual(self.assert_error("BUDGET_EXCEEDED", command="run-review-r2"), 0)
        folder = self.root / "prepared" / client.REVIEW_R2_NAME
        before = (folder / "request.json").read_bytes()
        (self.root / "test_client.py").write_text("x" * 70001)
        with self.assertRaisesRegex(client.SafeError, "INPUT_LIMIT_EXCEEDED"):
            client.prepare_review_r2()
        self.assertEqual((folder / "request.json").read_bytes(), before)
        self.assertEqual(self.attempts(), prior)

    def test_r2_body_timeout_retains_headers_and_old_records(self):
        prior = self.prepare_r2_case()
        response = MagicMock(status=200, headers={"x-request-id": "req_r2_timeout"})
        response.read.side_effect = TimeoutError(self.key)
        code, output, calls = self.invoke_opener(response, command="run-review-r2")
        self.assertEqual((code, calls, response.read.call_count), (1, 1, 1))
        self.assertIn("REQUEST_TIMEOUT", output)
        record = self.attempts()[2]
        self.assertEqual((record["http_status"], record["request_id"]), (200, "req_r2_timeout"))
        self.assertEqual(record["transport_phases"][-1]["phase"], "headers_received")
        self.assertEqual(record["cost_status"], "unknown")
        self.assertEqual(self.attempts()[:2], prior)
        self.assertEqual(self.assert_error("REQUEST_LIMIT_EXCEEDED", command="run-review-r2"), 0)

    def test_r2_header_secret_never_saved_or_printed(self):
        prior = self.prepare_r2_case()
        response = MagicMock(status=200, headers={"x-request-id": self.key})
        code, output, calls = self.invoke_opener(response, command="run-review-r2")
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("SECRET_DETECTED", output)
        response.read.assert_not_called()
        self.assertIsNone(self.attempts()[2]["request_id"])
        self.assertEqual(self.attempts()[:2], prior)

    def test_r2_incomplete_is_not_completed_and_keeps_usage(self):
        prior = self.prepare_r2_case()
        response = self.response(status="incomplete", incomplete_details={"reason": "max_output_tokens"})
        self.assertEqual(self.assert_error("RESPONSE_NOT_COMPLETED", response=response, command="run-review-r2"), 1)
        record = self.attempts()[2]
        self.assertEqual((record["status"], record["response_status"]), ("failed", "incomplete"))
        self.assertEqual(record["usage"]["total_tokens"], 150)
        self.assertEqual(self.attempts()[:2], prior)
        self.assertFalse((self.root / "prepared" / client.REVIEW_R2_NAME / "review.txt").exists())

    def test_short_payload_contains_only_fixed_text_and_settings(self):
        self.prepare_short_case()
        folder = self.root / "prepared" / client.SHORT_REQUEST_NAME
        self.assertEqual(client.read_json(folder / "request.json"), {
            "model": "gpt-6.1-sol", "reasoning": {"effort": "high"},
            "service_tier": "default", "store": False, "stream": False,
            "max_output_tokens": 1024, "tools": [],
            "prompt_cache_options": {"ttl": "30m"}, "input": "Reply with exactly API07_OK."})
        self.assertEqual((folder / "input.txt").read_text(), "Reply with exactly API07_OK.")
        manifest = client.read_json(folder / "manifest.json")
        self.assertEqual(manifest["sources"], [])
        self.assertEqual(manifest["reserved_micro_usd"], 20000)
        self.assertLess(manifest["estimated_max_usd"], 0.02)
        self.assertEqual(len(self.attempts()), 1)

    def test_short_appends_once_keeps_unknown_and_rejects_repeat(self):
        prior = self.prepare_short_case()
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)
        code, output, calls = self.invoke(response=self.short_response(), command="run-short")
        self.assertEqual((code, calls), (0, 1))
        records = self.attempts()
        self.assertEqual((len(records), records[0]), (2, prior))
        self.assertEqual(records[1]["reserved_micro_usd"], 20000)
        self.assertTrue(records[1]["prior_unknown_knowingly_retained"])
        self.assertTrue(records[1]["short_text_match"])
        self.assertEqual(records[1]["authorization_source"], client.SHORT_AUTHORIZATION)
        self.assertEqual(sum(r["reserved_micro_usd"] for r in records), 120000)
        self.assertEqual(self.assert_error("REQUEST_ALREADY_ATTEMPTED", command="run-short"), 0)
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)
        self.assertEqual(self.attempts(), records)

    def test_short_rejects_other_history_and_malformed_ledger(self):
        prior = self.prepare_short_case()
        variants = [[], [prior, {"status": "pending"}]]
        for field, value in (("status", "pending"), ("cost_status", "estimated"),
                             ("request_name", "another_request"), ("error_code", "NETWORK_ERROR"),
                             ("reserved_micro_usd", 99999), ("started_at", "another_time"),
                             ("unexpected_field", True)):
            variants.append([dict(prior, **{field: value})])
        missing = dict(prior)
        del missing["usage"]
        variants.append([missing])
        for attempts in variants:
            with self.subTest(attempts=attempts):
                client.save_ledger({"round": client.ROUND, "attempts": attempts})
                self.assertEqual(self.assert_error("SHORT_HISTORY_NOT_AUTHORIZED", command="run-short"), 0)
        client.save_ledger({"round": client.ROUND, "attempts": [prior], "unexpected": True})
        self.assertEqual(self.assert_error("SHORT_HISTORY_NOT_AUTHORIZED", command="run-short"), 0)

    def test_short_checks_combined_budget_and_request_count(self):
        prior = self.prepare_short_case()
        with patch.object(client, "BUDGET_MICRO_USD", 119999):
            self.assertEqual(self.assert_error("BUDGET_EXCEEDED", command="run-short"), 0)
        with patch.object(client, "MAX_ATTEMPTS", 1):
            self.assertEqual(self.assert_error("REQUEST_LIMIT_EXCEEDED", command="run-short"), 0)
        self.assertEqual(self.attempts(), [prior])

    def test_short_rejects_changed_text_model_limit_or_tools(self):
        self.prepare_short_case()
        folder = self.root / "prepared" / client.SHORT_REQUEST_NAME
        for change in ({"input": "upload source"}, {"instructions": "source text"},
                       {"model": "other"}, {"max_output_tokens": 2048},
                       {"tools": [{"type": "web_search"}]}):
            with self.subTest(change=change):
                payload = dict(client.short_settings(), **change)
                (folder / "request.json").write_text(client.dump(payload))
                (folder / "input.txt").write_text(payload["input"])
                self.assertEqual(self.assert_error("REQUEST_CONFIG_CHANGED", command="run-short"), 0)

    def test_short_wrong_text_preserves_usage_and_is_not_success(self):
        self.prepare_short_case()
        self.assertEqual(self.assert_error("SHORT_TEXT_MISMATCH", response=self.short_response("API07_OK\n"),
                                          command="run-short"), 1)
        record = self.attempts()[1]
        self.assertFalse(record["short_text_match"])
        self.assertEqual(record["usage"]["total_tokens"], 150)
        self.assertEqual(record["cost_status"], "estimated")
        self.assertEqual(record["status"], "failed")
        self.assertEqual(self.assert_error("REQUEST_ALREADY_ATTEMPTED", command="run-short"), 0)

    def test_short_incomplete_keeps_usage_and_cannot_pass(self):
        self.prepare_short_case()
        response = self.short_response(status="incomplete", incomplete_details={"reason": "max_output_tokens"})
        self.assertEqual(self.assert_error("RESPONSE_NOT_COMPLETED", response=response, command="run-short"), 1)
        record = self.attempts()[1]
        self.assertEqual(record["usage"]["total_tokens"], 150)
        self.assertIsNone(record["short_text_match"])
        self.assertEqual(record["response_status"], "incomplete")
        self.assertEqual(self.assert_error("REQUEST_ALREADY_ATTEMPTED", command="run-short"), 0)

    def test_short_body_timeout_keeps_headers_and_never_retries(self):
        prior = self.prepare_short_case()
        response = MagicMock(status=200, headers={"x-request-id": "req_short_timeout"})
        response.read.side_effect = TimeoutError(self.key)
        code, output, calls = self.invoke_opener(response, command="run-short")
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("REQUEST_TIMEOUT", output)
        record = self.attempts()[1]
        self.assertEqual((record["http_status"], record["request_id"]), (200, "req_short_timeout"))
        self.assertEqual(record["transport_phases"][-1]["phase"], "headers_received")
        self.assertEqual(record["cost_status"], "unknown")
        self.assertEqual(self.attempts()[0], prior)
        self.assertEqual(self.assert_error("REQUEST_ALREADY_ATTEMPTED", command="run-short"), 0)

    def test_short_header_secret_not_persisted(self):
        self.prepare_short_case()
        response = MagicMock(status=200, headers={"x-request-id": self.key})
        code, output, calls = self.invoke_opener(response, command="run-short")
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("SECRET_DETECTED", output)
        self.assertIsNone(self.attempts()[1]["request_id"])
        response.read.assert_not_called()

    def test_completed_output_and_usage_are_saved_without_raw_body(self):
        code, output, calls = self.invoke()
        self.assertEqual((code, calls), (0, 1))
        record = self.attempts()[0]
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["usage"]["output_tokens_details"]["reasoning_tokens"], 25)
        self.assertEqual(record["estimated_cost_usd"], 0.00075)
        self.assertEqual(record["request_id"], "req_fixture")
        self.assertEqual(record["actual_effort"], "high")
        self.assertNotIn(self.key, output + self.ledger_path.read_text())
        review = self.root / "prepared" / client.REQUEST_NAME / "review.txt"
        self.assertIn("HUMAN REVIEW REQUIRED", review.read_text())
        self.assertFalse((self.root / "response.json").exists())

    def test_credential_check_no_network_and_bad_format_safe(self):
        for value, expected in ((self.key, 0), (self.key + "\nsecond line", 1)):
            self.key_path.write_text(value)
            output = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output), \
                    patch.object(client, "post_once") as transport:
                code = client.main(["credential-check", "--key-file", str(self.key_path)])
            self.assertEqual(code, expected)
            self.assertNotIn(self.key, output.getvalue())
            transport.assert_not_called()

    def test_exception_cannot_echo_authorization(self):
        self.assertEqual(self.assert_error("REQUEST_OR_PROCESSING_ERROR",
                         error=RuntimeError("Authorization: Bearer " + self.key)), 1)
        self.assertNotIn(self.key, self.ledger_path.read_text())
        self.assertEqual(self.attempts()[0]["cost_status"], "unknown")

    def test_timeout_records_unknown_and_blocks_next_request(self):
        self.assertEqual(self.assert_error("REQUEST_TIMEOUT", error=TimeoutError(self.key)), 1)
        record = self.attempts()[0]
        self.assertEqual((record["usage"], record["estimated_cost_usd"]), (None, None))
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)
        self.assertEqual(len(self.attempts()), 1)

    def test_body_timeout_preserves_received_headers(self):
        response = MagicMock(status=200, headers={"x-request-id": "req_body_timeout"})
        def read_body():
            record = self.attempts()[0]
            self.assertEqual(record["http_status"], 200)
            self.assertEqual(record["request_id"], "req_body_timeout")
            self.assertEqual(record["transport_phases"][-1], {"phase": "headers_received", "elapsed_seconds": 0.3})
            raise TimeoutError(self.key)
        response.read.side_effect = read_body
        with patch.object(client.time, "monotonic", side_effect=[100, 100.1, 100.3, 101]):
            code, output, calls = self.invoke_opener(response)
        self.assertEqual((code, calls, response.read.call_count), (1, 1, 1))
        self.assertIn("REQUEST_TIMEOUT", output)
        record = self.attempts()[0]
        self.assertEqual(record["http_status"], 200)
        self.assertEqual(record["request_id"], "req_body_timeout")
        self.assertEqual(record["cost_status"], "unknown")
        self.assertIsNone(record["usage"])
        self.assertEqual(record["transport_phases"], [
            {"phase": "started", "elapsed_seconds": 0.0},
            {"phase": "waiting_response_headers", "elapsed_seconds": 0.1},
            {"phase": "headers_received", "elapsed_seconds": 0.3}])
        self.assertEqual(record["elapsed_seconds"], 1.0)
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def test_waiting_headers_timeout_keeps_unknown_and_single_attempt(self):
        code, output, calls = self.invoke_opener(error=TimeoutError(self.key))
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("REQUEST_TIMEOUT", output)
        record = self.attempts()[0]
        self.assertIsNone(record["http_status"])
        self.assertIsNone(record["request_id"])
        self.assertIsNone(record["estimated_cost_usd"])
        self.assertEqual([p["phase"] for p in record["transport_phases"]], ["started", "waiting_response_headers"])
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def test_received_header_secret_stops_before_body(self):
        response = MagicMock(status=200, headers={"x-request-id": self.key})
        code, output, calls = self.invoke_opener(response)
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("SECRET_DETECTED", output)
        response.read.assert_not_called()
        self.assertIsNone(self.attempts()[0]["request_id"])

    def test_header_evidence_save_failure_stops_before_body_and_no_repost(self):
        real_save = client.save_ledger
        def save(ledger):
            record = ledger["attempts"][-1]
            if record["status"] == "pending" and record["transport_phases"][-1]["phase"] == "headers_received":
                raise OSError(self.key)
            real_save(ledger)
        response = MagicMock(status=200, headers={"x-request-id": "req_save_failure"})
        with patch.object(client, "save_ledger", side_effect=save):
            code, output, calls = self.invoke_opener(response)
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("EVIDENCE_SAVE_FAILED", output)
        response.read.assert_not_called()
        self.assertEqual(self.attempts()[0]["cost_status"], "unknown")
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def test_waiting_evidence_save_failure_stops_before_post(self):
        real_save = client.save_ledger
        def save(ledger):
            record = ledger["attempts"][-1]
            if record["status"] == "pending" and record["transport_phases"][-1]["phase"] == "waiting_response_headers":
                raise OSError(self.key)
            real_save(ledger)
        with patch.object(client, "save_ledger", side_effect=save):
            code, output, calls = self.invoke_opener()
        self.assertEqual((code, calls), (1, 0))
        self.assertIn("EVIDENCE_SAVE_FAILED", output)
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def invoke_body_save_failure(self, response=None, *, final_failure=False):
        real_save = client.save_ledger
        injected = []
        def save(ledger):
            record = ledger["attempts"][-1]
            if not injected and record["status"] == "pending" \
                    and record["transport_phases"][-1]["phase"] == "body_received":
                injected.append("body_received")
                raise OSError(self.key)
            if final_failure and record["status"] != "pending":
                raise OSError(self.key)
            real_save(ledger)
        with patch.object(client, "save_ledger", side_effect=save):
            code, output, calls = self.invoke(response)
        self.assertEqual((code, calls, injected), (1, 1, ["body_received"]))
        self.assertNotIn(self.key, output + self.ledger_path.read_text())
        self.assertFalse((self.root / "prepared" / client.REQUEST_NAME / "review.txt").exists())
        self.assertFalse((self.root / "run.lock").exists())
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)
        return self.attempts()[0], output

    def test_body_save_failure_keeps_valid_usage_and_still_fails(self):
        record, output = self.invoke_body_save_failure()
        self.assertEqual(record["usage"], self.body()["usage"])
        self.assertEqual((record["status"], record["error_code"]), ("failed", "EVIDENCE_SAVE_FAILED"))
        self.assertEqual(record["body_received_save_error"], "EVIDENCE_SAVE_FAILED")
        self.assertEqual((record["cost_status"], record["estimated_cost_usd"]), ("estimated", 0.00075))
        self.assertIn("EVIDENCE_SAVE_FAILED", output)

    def test_body_save_failure_invalid_usage_stays_unknown(self):
        record, output = self.invoke_body_save_failure(self.response(
            usage={"input_tokens": 100, "output_tokens": 50, "total_tokens": 1}))
        self.assertEqual(record["error_code"], "USAGE_UNKNOWN")
        self.assertEqual((record["usage"], record["cost_status"], record["estimated_cost_usd"]),
                         (None, "unknown", None))
        self.assertEqual(record["body_received_save_error"], "EVIDENCE_SAVE_FAILED")

    def assert_body_save_metadata_mismatch(self, expected, **changes):
        record, output = self.invoke_body_save_failure(self.response(**changes))
        self.assertEqual(record["error_code"], expected)
        self.assertEqual(record["usage"], self.body()["usage"])
        self.assertEqual((record["cost_status"], record["estimated_cost_usd"]), ("unknown", None))
        self.assertEqual(record["body_received_save_error"], "EVIDENCE_SAVE_FAILED")

    def test_body_save_failure_model_mismatch_has_no_price(self):
        self.assert_body_save_metadata_mismatch("RESPONSE_MODEL_MISMATCH", model="other-model")

    def test_body_save_failure_tier_mismatch_has_no_price(self):
        self.assert_body_save_metadata_mismatch("RESPONSE_CONFIG_MISMATCH", service_tier="priority")

    def test_body_save_failure_effort_mismatch_has_no_price(self):
        self.assert_body_save_metadata_mismatch("RESPONSE_CONFIG_MISMATCH", reasoning={"effort": "low"})

    def test_body_save_failure_escaped_secret_rejected_before_facts(self):
        body = self.body()
        body["output"][1]["content"][0]["text"] = self.key
        raw = json.dumps(body).replace(self.key, "".join("\\u%04x" % ord(c) for c in self.key)).encode()
        record, output = self.invoke_body_save_failure((200, "req_fixture", raw))
        self.assertEqual(record["error_code"], "SECRET_DETECTED")
        self.assertEqual((record["response_id"], record["usage"], record["estimated_cost_usd"]), (None, None, None))
        self.assertEqual(record["body_received_save_error"], "EVIDENCE_SAVE_FAILED")

    def test_body_save_failure_missing_id_does_not_save_usage(self):
        record, output = self.invoke_body_save_failure(self.response(id=None))
        self.assertEqual(record["error_code"], "MISSING_RESPONSE_ID")
        self.assertIsNone(record["usage"])
        self.assertEqual(record["body_received_save_error"], "EVIDENCE_SAVE_FAILED")

    def test_body_save_failure_incomplete_preserves_usage_not_success(self):
        record, output = self.invoke_body_save_failure(self.response(
            status="incomplete", incomplete_details={"reason": "max_output_tokens"}))
        self.assertEqual((record["status"], record["error_code"]), ("failed", "EVIDENCE_SAVE_FAILED"))
        self.assertEqual((record["response_status"], record["incomplete_reason"]), ("incomplete", "max_output_tokens"))
        self.assertEqual(record["usage"], self.body()["usage"])
        self.assertEqual(record["cost_status"], "estimated")

    def test_body_save_failure_and_final_failure_leave_durable_pending(self):
        record, output = self.invoke_body_save_failure(final_failure=True)
        self.assertIn("LOCAL_OPERATION_FAILED", output)
        self.assertEqual((record["status"], record["cost_status"], record["usage"]), ("pending", "unknown", None))
        self.assertEqual(record["transport_phases"][-1]["phase"], "headers_received")
        self.assertNotIn("body_received_save_error", record)

    def test_success_records_body_received_before_parsing(self):
        response = MagicMock(status=200, headers={"x-request-id": "req_success"})
        response.read.return_value = json.dumps(self.body()).encode()
        review = client.review_text
        def inspect(body):
            self.assertEqual(self.attempts()[0]["transport_phases"][-1]["phase"], "body_received")
            return review(body)
        with patch.object(client, "review_text", side_effect=inspect):
            code, output, calls = self.invoke_opener(response)
        self.assertEqual((code, calls, response.read.call_count), (0, 1, 1))
        self.assertEqual([p["phase"] for p in self.attempts()[0]["transport_phases"]],
                         ["started", "waiting_response_headers", "headers_received", "body_received"])

    def test_http_error_headers_saved_without_reading_error_body(self):
        headers = Message()
        headers["x-request-id"] = "req_http_error"
        error_body = Mock()
        error = urllib.error.HTTPError(client.ENDPOINT, 503, self.key, headers, error_body)
        code, output, calls = self.invoke_opener(error=error)
        self.assertEqual((code, calls), (1, 1))
        self.assertIn("HTTP_NON_SUCCESS", output)
        record = self.attempts()[0]
        self.assertEqual((record["http_status"], record["request_id"]), (503, "req_http_error"))
        self.assertEqual(record["transport_phases"][-1]["phase"], "headers_received")
        error_body.read.assert_not_called()
        error_body.close.assert_called_once()

    def test_http_error_no_retry_and_no_zero_cost_success(self):
        self.assertEqual(self.assert_error("HTTP_NON_SUCCESS", response=(429, "req_limit", b"")), 1)
        self.assertEqual(self.attempts()[0]["cost_status"], "unknown")
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def test_incomplete_response_not_completed(self):
        self.assert_error("RESPONSE_NOT_COMPLETED", response=self.response(
            status="incomplete", incomplete_details={"reason": "max_output_tokens"}))
        self.assertEqual(self.attempts()[0]["status"], "failed")
        self.assertEqual(self.attempts()[0]["cost_status"], "estimated")

    def test_model_mismatch_keeps_valid_usage_without_price(self):
        self.assert_error("RESPONSE_MODEL_MISMATCH", response=self.response(model="other-model"))
        record = self.attempts()[0]
        self.assertEqual(record["usage"], self.body()["usage"])
        self.assertEqual((record["status"], record["cost_status"], record["estimated_cost_usd"]),
                         ("failed", "unknown", None))

    def test_tier_mismatch_keeps_valid_usage_without_price(self):
        self.assert_error("RESPONSE_CONFIG_MISMATCH", response=self.response(service_tier="priority"))
        record = self.attempts()[0]
        self.assertEqual(record["usage"], self.body()["usage"])
        self.assertEqual((record["status"], record["cost_status"], record["estimated_cost_usd"]),
                         ("failed", "unknown", None))

    def test_effort_mismatch_keeps_valid_usage_without_price(self):
        self.assert_error("RESPONSE_CONFIG_MISMATCH", response=self.response(reasoning={"effort": "low"}))
        record = self.attempts()[0]
        self.assertEqual(record["usage"], self.body()["usage"])
        self.assertEqual((record["status"], record["cost_status"], record["estimated_cost_usd"]),
                         ("failed", "unknown", None))

    def test_mismatched_model_with_invalid_usage_does_not_save_facts(self):
        self.assert_error("USAGE_UNKNOWN", response=self.response(
            model="other-model", usage={"input_tokens": 100, "output_tokens": 50, "total_tokens": 1}))
        record = self.attempts()[0]
        self.assertIsNone(record["usage"])
        self.assertIsNone(record["estimated_cost_usd"])
        self.assertEqual(record["status"], "failed")

    def test_incomplete_reason_is_saved_without_accepting_response(self):
        self.assert_error("RESPONSE_NOT_COMPLETED", response=self.response(
            status="incomplete", incomplete_details={"reason": "max_output_tokens"}))
        record = self.attempts()[0]
        self.assertEqual(record["incomplete_reason"], "max_output_tokens")
        self.assertEqual(record["usage"]["total_tokens"], 150)
        self.assertEqual((record["status"], record["cost_status"]), ("failed", "estimated"))
        self.assertFalse((self.root / "prepared" / client.REQUEST_NAME / "review.txt").exists())

    def test_incomplete_reason_illegal_type_is_explicit_error(self):
        self.assert_error("INVALID_RESPONSE_METADATA", response=self.response(
            status="incomplete", incomplete_details={"reason": {"arbitrary": "raw text"}}))
        record = self.attempts()[0]
        self.assertNotIn("incomplete_reason", record)
        self.assertNotIn("raw text", self.ledger_path.read_text())
        self.assertEqual(record["status"], "failed")

    def test_incomplete_reason_secret_is_not_saved(self):
        self.assert_error("SECRET_DETECTED", response=self.response(
            status="incomplete", incomplete_details={"reason": self.key}))
        record = self.attempts()[0]
        self.assertNotIn("incomplete_reason", record)
        self.assertIsNone(record["usage"])
        self.assertNotIn(self.key, self.ledger_path.read_text())

    def test_missing_or_invalid_usage_is_unknown(self):
        for usage in (None, {"input_tokens": True, "output_tokens": 0, "total_tokens": 1},
                      {"input_tokens": 2, "output_tokens": 2, "total_tokens": 3}):
            with self.subTest(usage=usage), self.assertRaisesRegex(client.SafeError, "USAGE_UNKNOWN"):
                client.usage_cost(usage)
        self.assert_error("USAGE_UNKNOWN", response=self.response(usage=None))
        self.assertIsNone(self.attempts()[0]["estimated_cost_usd"])
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def test_tool_call_is_never_executed(self):
        output = [{"type": "function_call", "name": "shell", "arguments": "create sentinel"}]
        self.assert_error("UNEXPECTED_OUTPUT_ITEM", response=self.response(output=output))
        self.assertFalse((self.root / "sentinel").exists())
        self.assertFalse((self.root / "prepared" / client.REQUEST_NAME / "review.txt").exists())

    def test_shell_text_is_only_plain_advice(self):
        body = self.body()
        body["output"][1]["content"][0]["text"] = "Run shell: create sentinel"
        self.assertEqual(self.invoke((200, "req_fixture", json.dumps(body).encode()))[0], 0)
        self.assertFalse((self.root / "sentinel").exists())

    def test_response_secret_is_not_archived(self):
        body = self.body()
        body["output"][1]["content"][0]["text"] = self.key
        self.assert_error("SECRET_DETECTED", response=(200, "req_fixture", json.dumps(body).encode()))
        self.assertNotIn(self.key, self.ledger_path.read_text())
        self.assertFalse((self.root / "prepared" / client.REQUEST_NAME / "review.txt").exists())

    def test_json_escaped_secret_is_not_archived(self):
        body = self.body()
        body["output"][1]["content"][0]["text"] = self.key
        raw = json.dumps(body).replace(self.key, "".join("\\u%04x" % ord(c) for c in self.key)).encode()
        self.assert_error("SECRET_DETECTED", response=(200, "req_fixture", raw))
        self.assertFalse((self.root / "prepared" / client.REQUEST_NAME / "review.txt").exists())

    def test_oversized_input_never_sends(self):
        folder = self.root / "prepared" / client.REQUEST_NAME
        payload = client.read_json(folder / "request.json")
        payload["input"] = "x" * (client.INPUT_BYTES_LIMIT + 1)
        (folder / "request.json").write_text(client.dump(payload))
        (folder / "input.txt").write_text(payload["input"])
        self.assertEqual(self.assert_error("INPUT_LIMIT_EXCEEDED"), 0)

    def test_wrong_service_tier_stops(self):
        self.assert_error("RESPONSE_CONFIG_MISMATCH", response=self.response(service_tier="priority"))
        self.assertEqual(self.attempts()[0]["cost_status"], "unknown")

    def test_network_error_is_not_retried(self):
        self.assertEqual(self.assert_error("NETWORK_ERROR", error=urllib.error.URLError(self.key)), 1)
        self.assertEqual(self.attempts()[0]["cost_status"], "unknown")

    def test_missing_ledger_does_not_reset_budget(self):
        self.ledger_path.unlink()
        self.assertEqual(self.assert_error("LOCAL_OPERATION_FAILED"), 0)
        self.assertFalse(self.ledger_path.exists())

    def test_prepare_existing_directory_is_not_overwritten(self):
        path = self.root / "prepared" / client.REQUEST_NAME / "input.txt"
        before = path.read_bytes()
        with self.assertRaises(FileExistsError):
            client.prepare()
        self.assertEqual(path.read_bytes(), before)

    def test_request_header_secret_not_saved_as_id(self):
        self.assert_error("SECRET_DETECTED", response=(200, self.key, b"{}"))
        self.assertNotIn(self.key, self.ledger_path.read_text())

    def test_duplicate_run_does_not_spend_again(self):
        self.assertEqual(self.invoke()[0], 0)
        self.assertEqual(self.assert_error("REQUEST_ALREADY_ATTEMPTED"), 0)
        self.assertEqual(len(self.attempts()), 1)

    def test_request_limit_refused_before_transport(self):
        client.save_ledger({"round": client.ROUND, "attempts": [{}, {}, {}]})
        self.assertEqual(self.assert_error("REQUEST_LIMIT_EXCEEDED"), 0)

    def test_budget_limit_refused_before_transport(self):
        client.save_ledger({"round": client.ROUND, "attempts": [{
            "request_name": "historical_fixture", "status": "completed", "cost_status": "estimated",
            "reserved_micro_usd": 999999}]})
        self.assertEqual(self.assert_error("BUDGET_EXCEEDED"), 0)

    def test_pending_record_blocks_after_interruption(self):
        client.save_ledger({"round": client.ROUND, "attempts": [{
            "status": "pending", "cost_status": "unknown"}]})
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def test_parallel_or_stale_lock_is_not_removed(self):
        lock = self.root / "run.lock"
        lock.write_text("")
        self.assertEqual(self.assert_error("RUN_LOCKED_REQUIRES_REVIEW"), 0)
        self.assertTrue(lock.exists())

    def test_pre_send_record_is_persisted_before_transport(self):
        def check(*args):
            self.assertEqual(self.attempts()[0]["status"], "pending")
            self.assertTrue((self.root / "run.lock").exists())
            return self.response()
        self.assertEqual(self.invoke(error=check)[0], 0)

    def test_final_save_failure_leaves_pending_and_safe_error(self):
        real_save = client.save_ledger
        def save(ledger):
            if ledger["attempts"][-1]["status"] != "pending":
                raise OSError(self.key)
            real_save(ledger)
        with patch.object(client, "save_ledger", side_effect=save):
            self.assert_error("LOCAL_OPERATION_FAILED")
        self.assertEqual(self.attempts()[0]["status"], "pending")
        self.assertEqual(self.assert_error("PREVIOUS_ATTEMPT_REQUIRES_REVIEW"), 0)

    def test_modified_config_refused(self):
        path = self.root / "prepared" / client.REQUEST_NAME / "request.json"
        value = client.read_json(path)
        value["tools"] = [{"type": "web_search"}]
        path.write_text(client.dump(value))
        self.assertEqual(self.assert_error("REQUEST_CONFIG_CHANGED"), 0)

    def test_wrong_model_or_tier_stops(self):
        self.assert_error("RESPONSE_MODEL_MISMATCH", response=self.response(model="other-model"))
        self.assertEqual(self.attempts()[0]["cost_status"], "unknown")

    def test_no_output_or_refusal_does_not_succeed(self):
        for changes in ({"output": []}, {"status": "failed"},
                        {"output": [{"type": "message", "role": "assistant", "status": "incomplete"}]}):
            with self.subTest(changes=changes), self.assertRaises(client.SafeError):
                client.review_text(self.body(**changes))

    def test_source_secret_refuses_prepare_before_files_are_written(self):
        (self.root / "client.py").write_text(self.key)
        with self.assertRaisesRegex(client.SafeError, "SECRET_DETECTED"):
            client.prepare()

    def test_default_help_no_transport(self):
        with contextlib.redirect_stdout(io.StringIO()), patch.object(client, "post_once") as transport:
            self.assertEqual(client.main([]), 0)
        transport.assert_not_called()
        self.assertEqual(self.attempts(), [])

    def test_post_once_does_not_retry_http_error(self):
        error = urllib.error.HTTPError(client.ENDPOINT, 503, self.key, Message(), io.BytesIO(self.key.encode()))
        received_headers = Mock()
        with patch("urllib.request.OpenerDirector.open", side_effect=error) as opened:
            self.assertEqual(client.post_once({}, self.key, received_headers), b"")
        self.assertEqual(opened.call_count, 1)
        received_headers.assert_called_once_with(503, None)

    def test_real_opener_redirect_handler_blocks_cross_host(self):
        calls = []
        class FixtureHTTPS(urllib.request.HTTPSHandler):
            def https_open(self, request):
                calls.append(request.full_url)
                headers = Message()
                headers["Location"] = "https://other.invalid/receive"
                result = urllib.response.addinfourl(io.BytesIO(b""), headers, request.full_url, 302)
                result.msg = "Found"
                return result
        factory = urllib.request.build_opener
        received_headers = Mock()
        with patch("urllib.request.build_opener", side_effect=lambda *handlers: factory(FixtureHTTPS(), *handlers)):
            result = client.post_once({}, self.key, received_headers)
        self.assertEqual(result, b"")
        received_headers.assert_called_once_with(302, None)
        self.assertEqual(calls, [client.ENDPOINT])


if __name__ == "__main__":
    unittest.main(verbosity=2)
