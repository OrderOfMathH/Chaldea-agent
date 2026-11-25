"""Build synthetic observations around the original offline runtime and its returned records."""
from copy import deepcopy
import json
from unittest.mock import patch

import test_close_recovery_integration01 as lifecycle
import test_execution_contract_fix01 as contract
import test_execution_t1_v2 as runtime_fixture
import test_t1_gap03 as legacy
from execution_t1_recovery import recovery_lifecycle_proof
from owned_t1_recovery_loop import before_capture, consume
from t1_component_events03 import recovery_frame


def attack_inputs(case):
    api = contract.PublicApiTests()
    api.setUp()
    case.addCleanup(api.doCleanups)
    x = api.x
    plan = json.loads(runtime_fixture.T1.read_bytes())
    plan["turns"][0]["regular_actions"] = []
    path = x.root / "short-attack.json"
    path.write_text(json.dumps(plan), encoding="utf8")
    with patch.object(runtime_fixture, "T1", path):
        x.build()
    api.returned_leaf()
    x.colors = "BAABB"
    inspect = x.dispatch(x.request("inspect_cards"))
    x.r.check_effect(inspect["operation_id"], x.effect(inspect))
    request = x.r.request_native("AE-attack", x.frame(scene="battle_cards"), observation_policy={
        "max_gap_ms": 30, "unit": "ms", "source_ref": "fixture:AE1124-logical-clock"})
    # The first dispatch is already on the inspected page.
    preview = dict(request, native_route=["card_1", "card_2", "card_3"])
    returned = x.dispatch(x.r.native_step(x.frame(preview, scene="battle_cards")))
    op = x.h.b.get_operation(returned["operation_id"])
    op["attack_inspection"] = x.h.b.get_operation(op["attack_inspection_id"])
    cards = [step["binding"] for step in op["native_steps"]]
    case.assertEqual(op["attack_inspection_id"], inspect["operation_id"])
    case.assertEqual([c["color"] for c in cards], list("BAA"))
    case.assertEqual(len({c["entity_id"] for c in cards}), 3)
    frames = []
    native = x.frame(op)
    # Emit fresh synthetic optical samples on the fixture's original clock.
    # Fake device screenshots advance 218 ms each. Those are not hit samples.
    for index, sample in enumerate(legacy.EventTests().attack_fixture()[0]):
        tick = x.s.clock()
        clock = {k: tick[k] for k in ("host_id", "boot_id", "domain_id", "source", "unit")}
        pixel = legacy.frame(f"synthetic-hit-timeline-{index}", tick["now_ms"], deepcopy(sample["values"]))
        pixel.update(clock=dict(clock, captured_ms=tick["now_ms"]), context=deepcopy(native["binding"]),
                     operation_id=native["operation_id"])
        frames.append(pixel)
    return frames, op, cards


def optical_source(native):
    raw = native["owned_frame"]
    pixel = legacy.frame(native["frame_id"], native["clock"]["captured_ms"])
    pixel.update(frame_sha256=raw["sha256"], context=deepcopy(native["binding"]),
                 clock=deepcopy(native["clock"]), lifecycle=deepcopy(native["collector"]))
    fields = {}
    for key in ("quest_identity", "party_slots", "hp", "np", "cooldowns", "effects", "enemy",
                "battle_context", "observed_used_skills", "cards"):
        evidence_id = native["field_evidence"][key]
        if evidence_id != native["frame_id"]:
            raise ValueError("recovery fixture field came from another frame: " + key)
        fields[key] = dict(status="candidate", value=native[key], evidence=[
            dict(frame_id=evidence_id, frame_sha256=raw["sha256"])])
    envelope = dict(frame=dict(frame_id=raw["frame_id"], sha256=raw["sha256"]),
                    binding=native["binding"], fields=fields)
    return envelope, pixel


def restore_sources(case):
    api = lifecycle.PublicRecoveryTests()
    api.setUp()
    case.addCleanup(api.doCleanups)
    x = api.x
    op = x.attack()
    consume(x.r, api.projected_failure(op))
    case.assertIsNone(before_capture(x.r))
    after = x.recover_frame()
    proof = recovery_lifecycle_proof(x.r, after)
    before = x.h.state()["t1_recovery"]["frame"]
    return optical_source(before), optical_source(after), proof


def restore_inputs(case):
    before, after, transition = restore_sources(case)
    return recovery_frame(*before), recovery_frame(*after), transition
