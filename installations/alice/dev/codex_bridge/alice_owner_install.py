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


def inspect_install(root):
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
        record = ACCEPTED_VISUAL_SOURCES.get(PRODUCER, {})
        require_registration(record)
        if (record["adapter_sha256"] != hashlib.sha256(Path(adapter.__file__).read_bytes()).hexdigest()
                or record["verifier_id"] != adapter.VERIFIER_ID):
            raise ValueError("alice_install_adapter_or_verifier_mismatch")
        return record
    finally:
        publication.close(runtime)


def registered_command(product_root, python, request, remaining_ms):
    from observation_contract import ACCEPTED_VISUAL_SOURCES
    record = ACCEPTED_VISUAL_SOURCES.get(PRODUCER, {})
    require_registration(record)
    root = product_root / "installations/alice"
    launcher = root / APP / "launcher.py"
    if not launcher.is_file():
        raise ValueError("alice_registered_installation_missing")
    try:
        proc = subprocess.run([str(python), "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), str(root)],
                              capture_output=True, timeout=remaining_ms/1000,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("alice_install_probe_scope_timeout") from exc
    if proc.returncode:
        raise ValueError("alice_install_probe_failed:" + proc.stderr.decode("utf8", errors="backslashreplace").strip())
    if json.loads(proc.stdout) != record:
        raise ValueError("alice_install_registry_mismatch")
    return str(root), [str(python), str(launcher), "--task-session", str(request)]


if __name__ == "__main__":
    print(json.dumps(inspect_install(Path(sys.argv[1]))))
