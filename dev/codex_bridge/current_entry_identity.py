import hashlib, json, uuid

_HEX = frozenset("0123456789abcdef")
_BUDGET_FIXED = {"max_inputs": 3, "entries": 1, "ap": 0, "retreats": 0, "support_refreshes": 0, "close": 0, "launch": 0, "refills": 0, "quartz": 0, "command_spells": 0}


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_hex64(v: object) -> bool:
    return isinstance(v, str) and len(v) == 64 and all(c in _HEX for c in v)


def identity(authorization_ref: str, binding: dict, device_binding: dict, budget: dict) -> dict:
    try:
        valid_ref = isinstance(authorization_ref, str) and authorization_ref.startswith("00/") and str(uuid.UUID(authorization_ref[3:])) == authorization_ref[3:]
    except ValueError:
        valid_ref = False
    if not valid_ref:
        raise ValueError("invalid authorization_ref")
    if not (isinstance(binding, dict) and set(binding) == {"file_sha256", "plan_sha256", "scope"}
            and _is_hex64(binding["file_sha256"]) and _is_hex64(binding["plan_sha256"])
            and isinstance(binding["scope"], dict) and set(binding["scope"]) == {"first_turn", "last_turn", "plan_sha256"}
            and all(_is_int(binding["scope"][k]) and binding["scope"][k] == 1 for k in ("first_turn", "last_turn"))
            and isinstance(binding["scope"]["plan_sha256"], str) and binding["scope"]["plan_sha256"] == binding["plan_sha256"]):
        raise ValueError("invalid binding")
    if not (isinstance(device_binding, dict) and set(device_binding) == {"instance", "created_timestamp"}
            and isinstance(device_binding["instance"], str) and device_binding["instance"] == "1"
            and _is_int(device_binding["created_timestamp"]) and device_binding["created_timestamp"] > 0):
        raise ValueError("invalid device_binding")
    if not (isinstance(budget, dict) and set(budget) == {"timeout_ms", *_BUDGET_FIXED}
            and all(_is_int(v) for v in budget.values()) and 1 <= budget["timeout_ms"] <= 60000
            and all(budget[k] == v for k, v in _BUDGET_FIXED.items())):
        raise ValueError("invalid budget")
    payload = json.dumps({"authorization_ref": authorization_ref, "binding": binding, "device_binding": device_binding, "budget": budget}, sort_keys=True, separators=(",", ":"))
    return {
        "task_id": hashlib.sha256(f"current-entry:task:{authorization_ref}".encode("utf-8")).hexdigest()[:32],
        "scope_id": "current-entry-" + hashlib.sha256(f"current-entry:scope:{authorization_ref}".encode("utf-8")).hexdigest()[:32],
        "fingerprint": hashlib.sha256(f"current-entry:fingerprint:{payload}".encode("utf-8")).hexdigest(),
    }
