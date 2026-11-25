"""Offline workflow cases. All writes, decisions and commits below are fixtures."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from shutil import copyfile

import board


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.c = self.root / "collaboration"
        self.c.mkdir()
        copyfile(board.__file__, self.c / "board.py")
        self.write("task.md", "synthetic")
        self.write("plan.md", "synthetic plan")
        self.db = {"tasks": [{"id": "TEST", "write_paths": ["dev/example.py"], "events": []}]}
        self.events = self.db["tasks"][0]["events"]
        self.add("BACKLOG")
        self.add("PLANNING")
        self.add("PLAN_REVIEW", "plan.md")
        self.sha = "a" * 40
        self.plan_sha = hashlib.sha256((self.c / "plan.md").read_bytes()).hexdigest()

    def write(self, name, value):
        text = value if isinstance(value, str) else json.dumps(value)
        (self.c / name).write_text(text, encoding="utf-8")

    def add(self, state, name="task.md", revision=None):
        event = dict(state=state, owner="fixture", evidence="collaboration/" + name, change="fixture")
        if revision:
            event["revision"] = revision
        self.events.append(event)

    def decide(self, state, kind, verdict, **extra):
        name = "decision-" + str(len(self.events)) + ".json"
        obj = dict(task="TEST", kind=kind, reviewer="Codex 00", reason="fixture", issues=["I"],
                   subject="collaboration/plan.md", revision=self.plan_sha if kind == "plan" else self.sha,
                   verdict=verdict)
        obj.update(extra)
        self.write(name, obj)
        self.add(state, name)
        return "collaboration/" + name

    def validate(self):
        board.validate(self.root, self.db)

    def approved(self):
        self.decide("READY", "plan", "APPROVED")
        self.add("IN_PROGRESS")

    def test_approval_submission_pass_merge(self):
        self.approved()
        self.add("CODE_REVIEW", revision=self.sha)
        self.decide("VERIFIED", "code", "PASS")
        self.add("MERGED", revision="b" * 40)
        self.validate()

    def test_unapproved_and_changed_plan(self):
        self.add("IN_PROGRESS")
        with self.assertRaises(ValueError):
            self.validate()
        self.events.pop()
        self.approved()
        self.write("plan.md", "new revision")
        with self.assertRaisesRegex(ValueError, "submitted plan"):
            self.validate()

    def test_wrong_and_duplicate_commit(self):
        self.approved()
        self.add("CODE_REVIEW", revision=self.sha)
        self.decide("VERIFIED", "code", "PASS", revision="b" * 40)
        with self.assertRaisesRegex(ValueError, "wrong reviewed"):
            self.validate()
        self.events.pop()
        self.decide("CHANGES_REQUIRED", "code", "CHANGES_REQUIRED")
        self.add("IN_PROGRESS")
        self.add("CODE_REVIEW", revision=self.sha)
        with self.assertRaisesRegex(ValueError, "already"):
            self.validate()

    def test_insufficient_evidence_supplements_original(self):
        self.approved()
        self.add("CODE_REVIEW", revision=self.sha)
        original = self.decide("BLOCKED", "code", "NOT_VERIFIED")
        self.decide("VERIFIED", "code", "PASS", supplements=original,
                    new_evidence="collaboration/task.md")
        self.validate()

    def test_two_failed_repairs_pause(self):
        for _ in range(2):
            self.decide("CHANGES_REQUIRED", "plan", "CHANGES_REQUIRED")
            self.add("PLANNING")
            self.add("PLAN_REVIEW", "plan.md")
        self.decide("CHANGES_REQUIRED", "plan", "CHANGES_REQUIRED")
        with self.assertRaisesRegex(ValueError, "PAUSED"):
            self.validate()
        self.events[-1]["state"] = "PAUSED"
        self.validate()
        self.add("PLANNING")
        with self.assertRaisesRegex(ValueError, "owner resolution"):
            self.validate()

    def test_parallel_write_overlap(self):
        self.approved()
        other = copy.deepcopy(self.db["tasks"][0])
        other.update(id="OTHER", write_paths=["dev"])
        name = "other.json"
        original = board.read_json(self.root / other["events"][3]["evidence"])
        self.write(name, dict(original, task="OTHER"))
        other["events"][3]["evidence"] = "collaboration/" + name
        self.db["tasks"].append(other)
        with self.assertRaisesRegex(ValueError, "write conflict"):
            self.validate()

    def test_cli_handoff_and_duplicate_delivery(self):
        self.approved()
        self.events.pop()
        self.write("TASK_REGISTRY.json", self.db)
        cmd = [sys.executable, "-B", str(self.c / "board.py"), "move", "TEST",
               "--from", "READY", "--to", "IN_PROGRESS", "--owner", "Dev",
               "--evidence", "collaboration/task.md", "--change", "receipt received"]
        first = subprocess.run(cmd, capture_output=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        saved = (self.c / "TASK_REGISTRY.json").read_bytes()
        second = subprocess.run(cmd, capture_output=True)
        self.assertNotEqual(second.returncode, 0)
        self.assertEqual(saved, (self.c / "TASK_REGISTRY.json").read_bytes())

    def test_cli_accepts_only_existing_candidate(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(self.root), "-c", "user.name=Fixture",
                                            "-c", "user.email=test@example.invalid", "-c",
                                            "commit.gpgsign=false", *args], text=True).strip()

        git("init", "-q")
        git("commit", "--allow-empty", "-qm", "fixture base")
        self.db["tasks"][0]["base"] = git("rev-parse", "HEAD")
        git("commit", "--allow-empty", "-qm", "fixture submission")
        self.approved()
        self.write("TASK_REGISTRY.json", self.db)
        cmd = [sys.executable, "-B", str(self.c / "board.py"), "move", "TEST", "--from",
               "IN_PROGRESS", "--to", "CODE_REVIEW", "--owner", "Codex 00", "--evidence",
               "collaboration/task.md", "--change", "fixture submission", "--revision"]
        self.assertNotEqual(subprocess.run(cmd + [self.sha], capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run(cmd + [git("rev-parse", "HEAD")], capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
