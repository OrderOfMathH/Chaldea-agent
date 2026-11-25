import json
import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import delegate_antigravity as delegate


class DelegationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "source.txt").write_text("例", encoding="utf-8")
        (self.root / "private.txt").write_text("sentinel-never-send", encoding="utf-8")
        self.spec = dict(task_id="case", task="Synthetic test", inputs=["source.txt"],
                         outputs=["result.py"], acceptance="Return one file.", timeout_seconds=8)

    def invoke(self, child):
        # A real Python child exercises stdin/stdout, cwd, deadlines and exit status without calling agy.
        with patch.object(delegate, "arguments", return_value=[sys.executable, "-I", "-c", child]):
            run, receipt = delegate.delegate(self.spec, self.root, sys.executable)
        self.assertEqual(receipt, json.loads((run / "receipt.json").read_bytes()))
        return run, {**receipt["attempts"][-1], **receipt} if receipt["attempts"] else receipt

    def reply(self, files, status="SUCCESS", code=0, extra=""):
        body = {"status": status, "structured_output": {"files": files}}
        return self.invoke(extra + "\nprint(" + repr(json.dumps({"event": "result", "result": body}))
                           + ")\nraise SystemExit(" + str(code) + ")")

    def test_single_turn_and_staged_file(self):
        check = """
import json, pathlib, sys
message, = sys.stdin.readlines()
text = json.loads(message)['message']['content']
assert 'sentinel-never-send' not in text
assert json.loads(text.split('\\n', 1)[1])['sources'] == {'source.txt': '\\u4f8b'}
assert not pathlib.Path('source.txt').exists()
"""
        run, r = self.reply([dict(path="result.py", content="# test\n")], extra=check)
        self.assertEqual(("awaiting_review", 1, 0), (r["state"], r["cli_starts"], r["exit_code"]))
        self.assertEqual((run / "candidate/result.py").read_bytes(), b"# test\n")
        self.assertFalse((self.root / "result.py").exists())
        self.assertEqual((run / "inputs/source.txt").read_bytes(), (self.root / "source.txt").read_bytes())
        with self.assertRaises(FileExistsError):
            self.invoke("raise AssertionError('duplicate launched')")

    def test_unsafe_paths_before_launch(self):
        for name in ("/abs.py", "../out", "a/./b", "a\\b", "C:out.py", "x:y", "NUL.txt",
                     "docs/NUL", "part./out", "a//b", "x~1/out", "trail "):
            with self.subTest(name=name), self.assertRaises(ValueError):
                delegate.paths([name])
        for names in (["Result.py", "result.py"], ["A", "a/b"]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                delegate.paths(names)
        self.spec["task_id"] = "../escape"
        with self.assertRaises(ValueError):
            delegate.delegate(self.spec, self.root, sys.executable)

    def test_unlisted_output_after_valid_file_cannot_publish(self):
        run, r = self.reply([dict(path="result.py", content="first"),
                             dict(path="../outside", content="extra")])
        self.assertEqual(("failed", []), (r["state"], r["staged"]))
        self.assertFalse((run / "candidate").exists())
        self.assertFalse((run / "staging").exists())

    def test_missing_and_duplicate_files(self):
        file = dict(path="result.py", content="")
        for files in ([], [file, file]):
            with self.assertRaises(ValueError):
                delegate.proposal_files({"files": files}, self.spec["outputs"])

    def test_nonzero_even_when_response_claims_success(self):
        run, r = self.reply([dict(path="result.py", content="example")], code=9)
        self.assertEqual(("failed", 9, []), (r["state"], r["exit_code"], r["staged"]))
        self.assertFalse((run / "candidate").exists())

    def test_error_status_even_on_zero_exit(self):
        _, r = self.reply([], status="ERROR")
        self.assertEqual(("failed", "ERROR", 0), (r["state"], r["cli_status"], r["exit_code"]))

    def test_invalid_json_and_log_privacy(self):
        _, r = self.invoke("import sys; print('not json'); print('HTTP 429 private-'+'label',file=sys.stderr)")
        self.assertEqual(("failed", ["HTTP 429"]), (r["state"], r["diagnostics"]))
        self.assertNotIn("private-label", json.dumps(r))

    def test_reports_tool_use(self):
        event = {"event": "step_update", "step_update": {"step_type": "tool", "tool_name": "test"}}
        run, r = self.reply([dict(path="result.py", content="")], extra=f"print({json.dumps(event)!r})")
        self.assertTrue(r["tool_or_subagent_event"])
        self.assertEqual("failed", r["state"])
        self.assertFalse((run / "candidate").exists())

    def test_timeout_and_no_replay(self):
        self.spec["timeout_seconds"] = 2
        self.spec["task"] = "t" * 250000
        cid = "00000000-0000-0000-0000-000000000001"
        init = {"event": "init", "conversation_id": cid, "init": {}}
        run, r = self.invoke(f"import time; print({json.dumps(init)!r}, flush=True); time.sleep(15)")
        self.assertEqual(("timed_out", 1, []), (r["state"], r["cli_starts"], r["staged"]))
        self.assertEqual(cid, r["conversation_id"])
        self.assertFalse((run / "candidate").exists())
        with self.assertRaises(FileExistsError):
            self.invoke("raise AssertionError('timed out task replayed')")

    def test_deadline_after_complete_answer_recovers_without_staging(self):
        self.spec["timeout_seconds"] = 2
        event = {"event": "result", "result": {"status": "SUCCESS", "structured_output": {
            "files": [{"path": "result.py", "content": "done"}]}}}
        run, r = self.invoke(f"import time; print({json.dumps(event)!r}, flush=True); time.sleep(20)")
        self.assertEqual(("timed_out", "SUCCESS", 1), (r["state"], r["cli_status"], len(r["attempts"])))
        self.assertEqual({"result.py": "done"}, json.loads((run / "returned.json").read_bytes()))
        self.assertFalse((run / "candidate").exists())

    def test_link_to_other_directory_not_copied(self):
        with tempfile.TemporaryDirectory() as external:
            target = Path(external).resolve()
            (target / "source.txt").write_bytes(b"external")
            link = self.root / "link"
            if os.name == "nt":
                subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                               check=True, capture_output=True)
            else:
                link.symlink_to(target, target_is_directory=True)
            self.spec["inputs"] = ["link/source.txt"]
            run, r = self.invoke("raise AssertionError('linked source dispatched')")
            self.assertEqual(("failed", 0), (r["state"], r["cli_starts"]))
            self.assertFalse((run / "inputs").exists())

    def test_retry_only_on_transient_prelaunch_failure(self):
        real_popen = subprocess.Popen
        calls = []

        def fail_once(*args, **kwargs):
            calls.append(args[0])
            if len(calls) == 1:
                raise BlockingIOError(errno.EAGAIN, "transient")
            return real_popen(*args, **kwargs)

        with patch.object(subprocess, "Popen", side_effect=fail_once):
            _, r = self.reply([dict(path="result.py", content="fixed")])
        first, second = r["attempts"]
        self.assertEqual(("awaiting_review", 1, 2), (r["state"], r["cli_starts"], len(calls)))
        self.assertEqual("transient_os_launch_failure", first["retry_reason"])
        self.assertEqual((1, delegate.MODEL), (second["retry_of"], second["requested_model"]))

    def model_case(self, *, listing=None, rejected=None, twice=False):
        selected = []
        rejected = rejected if rejected is not None else {
            "status": "ERROR", "error": 'invalid model selection (--model "test" --effort "high"): unknown model',
            "response": "", "num_turns": 0, "usage": {"total_tokens": 0}}
        def child_args(exe, timeout, model):
            selected.append(model)
            refused = len(selected) == 1 or twice
            result = rejected if refused else {"status": "SUCCESS", "structured_output": {
                "files": [{"path": "result.py", "content": "# fallback"}]}}
            init = {"event": "init", "init": {"model": model, "permission_mode": "strict"}}
            code = (f"print({json.dumps(init)!r}); print({json.dumps({'event':'result','result':result})!r});"
                    f"raise SystemExit({1 if refused else 0})")
            return [exe, "-I", "-c", code]
        listed = subprocess.CompletedProcess([], 0, listing or b"claude-sonnet-5-5-high\tClaude Sonnet\n", b"")
        with patch.object(delegate, "arguments", side_effect=child_args), \
                patch.object(subprocess, "run", return_value=listed) as catalog:
            run, r = delegate.delegate(self.spec, self.root, sys.executable)
        if catalog.called:
            self.assertEqual([sys.executable, "models"], catalog.call_args.args[0])
        return run, r, selected

    def test_model_fallback_from_actual_listing(self):
        _, r, models = self.model_case(listing=b"unknown-fast\tOther\nclaude-opus-5-5-medium\tOpus\n")
        self.assertEqual([delegate.MODEL, "claude-opus-5-5-medium"], models)
        a, b = r["attempts"]
        self.assertEqual(("ERROR", 1, 0), (a["cli_status"], a["exit_code"], a["num_turns"]))
        self.assertEqual((1, "medium", models[1], "SUCCESS"),
                         (b["retry_of"], b["requested_effort"], b["cli_init"]["model"], b["cli_status"]))
        argv = delegate.arguments("agy", 10, models[1])
        self.assertEqual("medium", argv[argv.index("--effort") + 1])
        self.assertEqual("awaiting_review", r["state"])

    def test_no_third_try_on_second_refusal(self):
        _, r, models = self.model_case(twice=True)
        self.assertEqual(("failed", 2, 2), (r["state"], r["cli_starts"], len(models)))

    def test_no_fallback_if_catalog_has_no_supported_model(self):
        _, r, models = self.model_case(listing=b"unlisted-orchestrator\tOther\n")
        self.assertEqual(("failed", [], [delegate.MODEL]),
                         (r["state"], r["catalog"]["listed_alternatives"], models))

    def test_opus_only_and_included_quota_settings(self):
        self.spec["opus_only"] = True
        _, r, models = self.model_case(listing=b"claude-sonnet-5-5-high\tSonnet\n")
        self.assertEqual(("failed", [], [delegate.MODEL]),
                         (r["state"], r["catalog"]["listed_alternatives"], models))
        self.spec["task_id"] = "opus-medium"
        _, r, models = self.model_case(listing=b"claude-opus-5-5-medium\tOpus\n")
        self.assertEqual(("awaiting_review", [delegate.MODEL, "claude-opus-5-5-medium"]),
                         (r["state"], models))
        argv = delegate.arguments("agy", 10, delegate.MODEL)
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertIs(settings["useG1Credits"], False)
        self.assertEqual(settings["toolPermission"], "strict")

    def test_explicit_neon(self):
        self.spec["model"] = delegate.NEON
        args = delegate.arguments("agy", 20, delegate.NEON)
        self.assertEqual([delegate.NEON, "high"], [args[args.index(k)+1] for k in ("--model", "--effort")])
        settings = json.loads(args[args.index("--settings")+1])
        self.assertIs(settings["useG1Credits"], False)
        self.assertEqual(settings["toolPermission"], "strict")
        event = {"event":"init","init":{"model":delegate.NEON,"permission_mode":"strict"}}
        _, r = self.reply([dict(path="result.py", content="")], extra=f"print({json.dumps(event)!r})")
        self.assertEqual(("awaiting_review", delegate.NEON, delegate.NEON),
                         (r["state"], r["requested_model"], r["cli_init"]["model"]))

    def test_neon_refusal_stays_on_requested_model(self):
        self.spec["model"] = delegate.NEON
        _, r, models = self.model_case()
        self.assertEqual(("failed", [delegate.NEON]), (r["state"], models))
        self.assertNotIn("catalog", r)

    def test_conflicting_and_unknown_selection_before_launch(self):
        for model in (delegate.NEON, delegate.CARBON, delegate.ARGON, "other"):
            with self.subTest(model=model), self.assertRaises(ValueError):
                delegate.delegate(dict(self.spec, model=model, opus_only=True), self.root, sys.executable)

    def test_explicit_argon_runs_or_reports_refusal_without_switching(self):
        self.spec["model"] = delegate.ARGON
        event = {"event":"init","init":{"model":delegate.ARGON,"permission_mode":"strict"}}
        _, receipt = self.reply([dict(path="result.py", content="")], extra=f"print({json.dumps(event)!r})")
        self.assertEqual(("awaiting_review", delegate.ARGON), (receipt["state"], receipt["cli_init"]["model"]))
        self.spec["task_id"] = "argon-rejected"
        _, receipt, models = self.model_case()
        self.assertEqual(("failed", [delegate.ARGON]), (receipt["state"], models))
        self.assertNotIn("catalog", receipt)

    def test_explicit_carbon_and_its_refusal(self):
        self.spec["model"] = delegate.CARBON
        event = {"event":"init","init":{"model":delegate.CARBON,"permission_mode":"strict"}}
        _, receipt = self.reply([dict(path="result.py", content="")], extra=f"print({json.dumps(event)!r})")
        self.assertEqual(("awaiting_review", delegate.CARBON, "high"),
                         (receipt["state"], receipt["cli_init"]["model"], receipt["requested_effort"]))
        self.spec["task_id"] = "carbon-rejected"
        _, receipt, models = self.model_case()
        self.assertEqual(("failed", [delegate.CARBON]), (receipt["state"], models))
        self.assertNotIn("catalog", receipt)

    def test_locked_cwd_does_not_discard_returned_proposal(self):
        remove = delegate.shutil.rmtree
        def locked(path, *args, **kwargs):
            if Path(path).name.startswith("agy-proposal-"):
                self.addCleanup(remove, path)
                raise PermissionError("simulated Windows cwd lock")
            return remove(path, *args, **kwargs)
        with patch.object(delegate.shutil, "rmtree", side_effect=locked):
            run, receipt = self.reply([dict(path="result.py", content="retained")])
        self.assertEqual((receipt["state"], receipt["cli_starts"]), ("awaiting_review", 1))
        self.assertIn("simulated Windows cwd lock", receipt["workspace_cleanup_error"])
        self.assertEqual((run / "candidate/result.py").read_text(), "retained")

    def test_no_retry_if_rejection_has_nonzero_usage(self):
        _, r, models = self.model_case(rejected={"status": "ERROR", "error": "invalid model selection (test)",
                                                "num_turns": 0, "usage": {"total_tokens": 9}})
        self.assertEqual(("failed", [delegate.MODEL]), (r["state"], models))
        self.assertNotIn("catalog", r)

    def test_no_retry_if_remote_result_unknown(self):
        _, r, models = self.model_case(rejected={"status": "ERROR", "error": "HTTP 503",
                                                "num_turns": 0, "usage": {"total_tokens": 0}})
        self.assertEqual(("failed", [delegate.MODEL]), (r["state"], models))
        self.assertNotIn("catalog", r)
        self.spec["task_id"] = "contradiction"
        _, r, models = self.model_case(rejected={
            "status": "ERROR", "error": "invalid model selection (test)", "num_turns": 0,
            "usage": {"total_tokens": 0}, "structured_output": {"files": []}})
        self.assertEqual(("failed", [delegate.MODEL]), (r["state"], models))

    def test_explicit_runtime_model_mismatch_rejects_candidate(self):
        init = {"event": "init", "init": {"model": "another-model"}}
        run, r = self.reply([dict(path="result.py", content="")], extra=f"print({json.dumps(init)!r})")
        self.assertEqual(("failed", 1), (r["state"], len(r["attempts"])))
        self.assertFalse((run / "candidate").exists())

    def test_malformed_step_leaves_failed_receipt(self):
        _, r = self.invoke('print(\'{"event":"step_update","step_update":null}\')')
        self.assertEqual(("failed", 1), (r["state"], len(r["attempts"])))


if __name__ == "__main__":
    unittest.main()
