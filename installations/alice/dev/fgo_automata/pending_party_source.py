"""Read the party source already bound to the original pending operation."""
import math


CONTEXT = ("session_id", "plan_sha256", "quest_attempt_id", "wave", "turn",
           "party_generation", "card_generation")
CLOCK = ("host_id", "boot_id", "domain_id", "source", "unit")


def choose_pending_party_source(operation, request_frame, *, request_signature, context, current_clock):
    status = operation["status"]
    steps = operation.get("native_steps") or []
    if status == "intent" and not steps:
        if not request_signature or request_signature != operation.get("request_sha256"):
            raise ValueError("pending_party_original_request_changed")
        prior = request_frame
    elif status in ("dispatched", "returned") and steps:
        prior = operation.get("pre_observation") or {}
        if (not steps[0].get("step_id") or not prior.get("frame_id") or
                prior["frame_id"] != steps[0].get("frame_id")):
            raise ValueError("pending_party_original_step_frame_changed")
    else:
        raise ValueError("pending_party_no_valid_source_for_operation_status")

    binding = prior.get("binding", {})
    for key in CONTEXT:
        frame_key = "identity_generation" if key == "party_generation" else key
        if (context.get(key) is None or operation["context"].get(key) != context[key] or
                binding.get(frame_key) != context[key]):
            raise ValueError("pending_party_context_changed:" + key)
    source_clock = prior.get("clock", {})
    issued = operation.get("native_timing", {}).get("clock", {})
    if any(current_clock.get(k) is None or current_clock[k] != source_clock.get(k) or
           current_clock[k] != issued.get(k) for k in CLOCK):
        raise ValueError("pending_party_clock_changed")
    captured, now = source_clock.get("captured_ms"), current_clock.get("now_ms")
    if (not all(type(v) in (int, float) and math.isfinite(v) for v in (captured, now)) or
            not 0 <= captured < now):
        raise ValueError("pending_party_source_not_earlier")
    slots = prior.get("party_slots")
    if (not prior.get("frame_id") or prior.get("field_evidence", {}).get("party_slots") != prior["frame_id"] or
            not isinstance(slots, dict) or len(slots) != 6 or
            any(type(slot) is not int for slot in slots.values()) or set(slots.values()) != set(range(1, 7))):
        raise ValueError("pending_party_verified_six_slots_missing")
    return prior
