"""Verify the separately deployed Alice reader before selecting its owner launcher."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

PLAN_ID = "alice-max-t1-independent-test-20261029"
FILE_SHA = "ca54cfe5fec1f8ee16a43a3e97162b4d26ebff031900471889e7d4070bd7873c"
PRODUCER = "current-t1-fields03-alice08-candidate"
APP = Path("dev/fgo_automata")
REQUIRED = {"inspect": ("party_slots", "cards", "card_selection"), "swap": ("party_slots",),
            "result": ("scene", "attack_result", "enemy")}


def require_registration(record):
    errors = []
    def sha(value):
        return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value)
    if not sha(record.get("adapter_sha256")):
        errors.append("missing_registered_adapter_sha")
    if record and (record.get("evidence_kind") != "real_capture" or not record.get("verifier_id")
                   or not sha(record.get("acceptance_evidence_sha256"))):
        errors.append("missing_native_registration")
    for stage, fields in REQUIRED.items():
        for field in fields:
            if field not in record.get("stage_fields", {}).get(stage, ()) or field not in record.get("fields", ()):
                errors.append("missing_stage_field:" + stage + "." + field)
    if errors:
        raise ValueError("alice_owner_registration:" + ",".join(errors))


def inspect_install(root, *, candidate_stage=None):
    sys.path[:0] = [str(root / APP), str(root / "dev/codex_bridge")]
    import current_t1_adapter03 as adapter
    import current_t1_publication01 as publication
    from observation_contract import ACCEPTED_VISUAL_SOURCES
    from turn_plan import load_plan

    path = root / APP / "plans" / (PLAN_ID + ".json")
    if hashlib.sha256(path.read_bytes()).hexdigest() != FILE_SHA:
        raise ValueError("alice_install_plan_sha_mismatch")
    plan = load_plan(path)
    runtime = SimpleNamespace(_check=lambda: {"handoff": {"plan": plan}})
    reader = publication.reader(runtime)  # Verifies the publisher and resource manifest pins.
    try:
        if type(reader) is not adapter.CurrentT1Fields03 or reader.damage is not True or adapter.VERSION != PRODUCER:
            raise ValueError("alice_install_reader_mismatch")
        adapter_sha=hashlib.sha256(Path(adapter.__file__).read_bytes()).hexdigest()
        if candidate_stage is not None:
            if candidate_stage not in REQUIRED:
                raise ValueError('alice_candidate_stage_unsupported')
            reader._reader('battle')
            if candidate_stage=='inspect':
                reader._reader('card_state')
            elif candidate_stage=='result':
                reader._reader('result')
            from execution_owned_runtime import OwnedRuntime
            from task_session import READ_T1, T1_METHODS
            if (not callable(getattr(OwnedRuntime,'review_current_stage',None)) or
                    'review_current_stage' not in READ_T1 or 'review_current_stage' not in T1_METHODS):
                raise ValueError('alice_stage_candidate_consumer_missing')
            return dict(stage=candidate_stage,fields=list(REQUIRED[candidate_stage]),adapter_sha256=adapter_sha,
                        reader=type(reader).__name__,producer=PRODUCER,accepted=False,can_launch=False)
        record = ACCEPTED_VISUAL_SOURCES.get(PRODUCER, {})
        require_registration(record)
        if (record["adapter_sha256"] != adapter_sha
                or record["verifier_id"] != adapter.VERIFIER_ID):
            raise ValueError("alice_install_adapter_or_verifier_mismatch")
        return record
    finally:
        publication.close(runtime)


def _probe_command(product_root, python, request, remaining_ms, *flags):
    root = product_root / "installations/alice"
    launcher = root / APP / "launcher.py"
    if not launcher.is_file():
        raise ValueError("alice_registered_installation_missing")
    try:
        proc = subprocess.run([str(python), "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), str(root), *flags],
                              capture_output=True, timeout=remaining_ms/1000,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("alice_install_probe_scope_timeout") from exc
    if proc.returncode:
        raise ValueError("alice_install_probe_failed:" + proc.stderr.decode("utf8", errors="backslashreplace").strip())
    return (str(root), [str(python), str(launcher), "--task-session", str(request)]), json.loads(proc.stdout)


def registered_command(product_root, python, request, remaining_ms):
    from observation_contract import ACCEPTED_VISUAL_SOURCES
    record = ACCEPTED_VISUAL_SOURCES.get(PRODUCER, {})
    require_registration(record)
    command, observed = _probe_command(product_root, python, request, remaining_ms)
    if observed != record:
        raise ValueError("alice_install_registry_mismatch")
    return command


def first_inspect_install(root):
    observed=inspect_install(root,candidate_stage='inspect')
    from owned_task_loop import first_inspect_projection, load_native_battle_marker
    if not callable(first_inspect_projection):
        raise ValueError('alice_first_inspect_host_missing')
    _,_,pins=load_native_battle_marker()
    return dict(observed,first_leaf='inspect_cards',marker_sha256=pins['code_sha256'])


def registered_first_inspect_command(product_root, python, request, remaining_ms):
    """Deployment selection after 06 validates the dedicated original-entry child scope."""
    command, observed=_probe_command(product_root,python,request,remaining_ms,'--first-inspect-owner')
    if (observed.get('first_leaf')!='inspect_cards' or observed.get('stage')!='inspect'
            or observed.get('producer')!=PRODUCER or observed.get('fields')!=list(REQUIRED['inspect'])
            or observed.get('accepted') is not False or observed.get('can_launch') is not False):
        raise ValueError('alice_first_inspect_install_mismatch')
    return command


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--candidate-stage',choices=tuple(REQUIRED))
    mode.add_argument('--first-inspect-owner',action='store_true')
    args=parser.parse_args()
    print(json.dumps(first_inspect_install(args.root) if args.first_inspect_owner
                     else inspect_install(args.root,candidate_stage=args.candidate_stage)))
