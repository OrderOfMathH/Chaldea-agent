"""Validate the shared engineering queue, or record one evidenced handoff."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

CONTROL = Path(__file__).resolve().parent
REGISTRY = CONTROL / "TASK_REGISTRY.json"
ROOT = CONTROL.parent
TRANSITIONS = {
    "BACKLOG": {"PLANNING"},
    "PLANNING": {"PLAN_REVIEW", "READY"},
    "PLAN_REVIEW": {"READY", "CHANGES_REQUIRED"},
    "READY": {"IN_PROGRESS"},
    "IN_PROGRESS": {"CODE_REVIEW", "PLANNING"},
    "CODE_REVIEW": {"VERIFIED", "CHANGES_REQUIRED"},
    "CHANGES_REQUIRED": {"PLANNING", "IN_PROGRESS"},
    "PAUSED": {"PLANNING", "IN_PROGRESS", "CODE_REVIEW"},
    "BLOCKED": {"PLANNING", "IN_PROGRESS", "CODE_REVIEW", "VERIFIED"},
    "VERIFIED": {"MERGED"},
    "CANCELLED": set(),
    "MERGED": set(),
}
HOLD = {"PAUSED", "BLOCKED", "CANCELLED"}
FINAL = {"CANCELLED", "MERGED"}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def evidence(root, relative):
    path = (root / relative).resolve()
    require(not Path(relative).is_absolute() and path.is_relative_to(root.resolve())
            and path.is_file(), f"missing or external evidence {relative}")
    return path


def validate_task(root, task):
    events = task["events"]
    require(events and events[0]["state"] == "BACKLOG", "start at BACKLOG")
    before = None
    plan = None
    approved = False
    candidate = None
    signed = set()
    waiting_for_evidence = None
    escalation = False
    rejected = {}
    for ev in events:
        state = ev["state"]
        require(state in TRANSITIONS and ev["owner"].strip() and ev["change"].strip(),
                "state, owner and material change are required")
        path = evidence(root, ev["evidence"])
        if before is not None:
            require(before not in FINAL and (state in TRANSITIONS[before] or state in HOLD),
                    f"invalid transition {before} -> {state}")
        if escalation and state not in HOLD:
            decision = read_json(path) if path.suffix == ".json" else {}
            require(state == "PLANNING" and decision.get("task") == task["id"]
                    and decision.get("kind") == "owner_resolution" and decision.get("source"),
                    "owner resolution and replanning required after repeated failure")
            escalation = False
            rejected.clear()
        if state == "PLANNING":
            approved = False
            plan = None
        if state == "PLAN_REVIEW":
            plan = ev["evidence"]
        if state == "IN_PROGRESS":
            require(approved, "development requires an approved plan")
        if state == "CODE_REVIEW":
            require(approved and re.fullmatch("[0-9a-f]{40}", ev.get("revision", "")),
                    "approved plan and full candidate SHA required")
            candidate = ev["revision"]
            require(candidate not in signed, "this commit already has a formal decision")
        # Plan/code decisions stay in the reviewers' files. A pause for unrelated
        # reasons may point instead to ordinary evidence (e.g. a lost receipt).
        decision = read_json(path) if path.suffix == ".json" else {}
        judging = (state in {"READY", "VERIFIED", "CHANGES_REQUIRED"} or
                   (before in {"PLAN_REVIEW", "CODE_REVIEW"} and state in {"BLOCKED", "PAUSED"}
                    and decision.get("kind") in {"plan", "code"}))
        if judging:
            kind = "code" if before == "CODE_REVIEW" or state == "VERIFIED" else "plan"
            require(decision.get("kind") == kind and decision.get("task") == task["id"]
                    and decision.get("reviewer") == "Codex 00" and decision.get("reason"),
                    "decision must identify this task and independent 00 reviewer")
            verdict = decision["verdict"]
            if kind == "plan":
                p = evidence(root, decision["subject"])
                require((plan == decision["subject"] or (before == "PLANNING" and state == "READY"))
                        and hashlib.sha256(p.read_bytes()).hexdigest() == decision["revision"],
                        "decision and submitted plan do not match")
                approved = verdict == "APPROVED"
            else:
                require(candidate and decision["revision"] == candidate, "wrong reviewed commit")
                if before == "BLOCKED":
                    require(waiting_for_evidence and decision.get("supplements") == waiting_for_evidence
                            and decision.get("new_evidence"), "link the existing review and new evidence")
                    evidence(root, decision["new_evidence"])
                signed.add(candidate)
                waiting_for_evidence = ev["evidence"] if verdict == "NOT_VERIFIED" else None
            issue_ids = decision.get("issues", [])
            if verdict == "CHANGES_REQUIRED":
                require(isinstance(issue_ids, list) and issue_ids and len(set(issue_ids)) == len(issue_ids),
                        "stable unique issue IDs required")
                for issue in issue_ids:
                    rejected[issue] = rejected.get(issue, 0) + 1
                rejected = {i: rejected[i] for i in issue_ids}
                expected = "PAUSED" if any(rejected[i] >= 3 for i in issue_ids) else "CHANGES_REQUIRED"
                escalation = expected == "PAUSED"
            else:
                allow = {"plan": {"APPROVED": "READY", "BLOCKED": "BLOCKED"},
                         "code": {"PASS": "VERIFIED", "BLOCKED": "BLOCKED", "NOT_VERIFIED": "BLOCKED"}}
                expected = allow[kind].get(verdict)
            require(expected == state, f"{verdict} requires {expected}")
        if state == "MERGED":
            require(before == "VERIFIED" and re.fullmatch("[0-9a-f]{40}", ev.get("revision", "")),
                    "MERGED requires the actual merge commit")
        before = state


def validate(root, db):
    ids = [t["id"] for t in db["tasks"]]
    require(len(set(ids)) == len(ids), "duplicate task ID")
    active_paths = []
    for task in db["tasks"]:
        validate_task(root, task)
        if task["events"][-1]["state"] == "IN_PROGRESS":
            require(task.get("write_paths"), "an active developer needs explicit write paths")
            for name in task["write_paths"]:
                part = Path(name)
                require(not part.is_absolute() and ".." not in part.parts and part.parts
                        and not any(c in name for c in "*?[]"), "use explicit repository paths")
                for other_id, other in active_paths:
                    require(task["id"] == other_id or not (part == other or other in part.parents
                            or part in other.parents), f"write conflict with {other_id}: {name}")
                active_paths.append((task["id"], part))


def record(args):
    lock = REGISTRY.with_suffix(".lock")
    try:
        handle = lock.open("x", encoding="ascii")
    except FileExistsError as exc:
        raise ValueError("board in use; verify the current writer before recovery") from exc
    temp = None
    try:
        with handle:
            db = read_json(REGISTRY)
            task = next((t for t in db["tasks"] if t["id"] == args.task), None)
            require(task and task["events"][-1]["state"] == args.previous,
                    "unknown task or stale source state; reread status")
            if args.to in {"CODE_REVIEW", "MERGED"}:
                require(re.fullmatch("[0-9a-f]{40}", args.revision or ""), "full commit SHA required")
                commit_check = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-t", args.revision],
                                              capture_output=True, text=True)
                require(commit_check.returncode == 0 and commit_check.stdout.strip() == "commit",
                        "candidate commit unavailable in this checkout")
                if args.to == "CODE_REVIEW":
                    base_check = subprocess.run(["git", "-C", str(ROOT), "merge-base",
                                                 "--is-ancestor", task["base"], args.revision])
                    require(base_check.returncode == 0 and task["base"] != args.revision,
                            "candidate must follow the declared base")
            event = dict(state=args.to, owner=args.owner, evidence=args.evidence, change=args.change)
            if args.revision:
                event["revision"] = args.revision
            task["events"].append(event)
            validate(ROOT, db)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                             delete=False, dir=REGISTRY.parent) as f:
                temp = Path(f.name)
                json.dump(db, f, indent=2, ensure_ascii=False)
                f.write("\n")
            os.replace(temp, REGISTRY)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "check"):
        sub.add_parser(name)
    move = sub.add_parser("move")
    move.add_argument("task")
    move.add_argument("--from", dest="previous", required=True)
    for name in ("to", "owner", "evidence", "change"):
        move.add_argument("--" + name, required=True)
    move.add_argument("--revision")
    args = parser.parse_args()
    if args.command == "move":
        record(args)
    db = read_json(REGISTRY)
    validate(ROOT, db)
    for t in db["tasks"]:
        ev = t["events"][-1]
        print(t["id"], ev["state"], ev["owner"], ev["evidence"], sep=" | ")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(str(exc))
