"""Isolated S0 historical read. Evidence is supplied by an independent local auditor."""
from copy import deepcopy
from registration import require_registration, same


def check_window(previous, window, batch, proof):
    from execution_timing import valid_clock,CLOCK
    scope=require_registration(batch,proof)
    q=window["request"]
    if (q["run_family"]!=batch["run_family"] or q["binding"]["plan_sha256"]!=batch["plan_sha256"] or
        not same(q["binding"]["scope"],batch["scope"]) or q["child_task_id"]!=scope["child_task_id"] or
        q["binding"]["file_sha256"]!=proof["frozen_binding"]["file_sha256"] or
        not all(same(q[k],scope[k]) for k in ("request_id","authorization_ref","operator",
                                              "max_frames","max_inputs","lifecycle_actions"))):
        raise ValueError("s0_window_grant_scope_changed")
    start,end=q["issued"],q["expires"]
    if (not all(valid_clock(c) for c in (start,end)) or not all(start[k]==end[k] for k in CLOCK) or
        not 0<end["now_ms"]-start["now_ms"]<=scope["timeout_ms"]):
        raise ValueError("s0_window_clock_or_grant_changed")
    if previous:
        prior=previous["request"]["expires"]
        if all(start[k]==prior[k] for k in CLOCK):
            if start["now_ms"]<prior["now_ms"]:raise ValueError("s0_overlapping_time_ranges")
        elif previous["request"]["request_id"]!=proof["settled_window_ids"][-1]:
            raise ValueError("s0_window_cross_boot_order_unknown")


def project(original, budget, batches, *, visible=None, settled=None, evidence=None):
    if len(batches)<=3:
        return original(budget,batches)
    settled={} if settled is None else settled
    historical=batches[:3]
    selected=batches if visible is None else visible
    if not same(batches[:len(selected)],selected) or not same(selected[:len(budget["time_batches"])],budget["time_batches"]):
        raise ValueError("s0_time_batch_history_changed")
    if len(batches)>3 and (not evidence or not same(historical,evidence["legacy"])):
        raise ValueError("s0_original_registration_evidence_required")
    result=original(budget,historical)
    if not same(result["time_batches"],selected[:3]):
        raise ValueError("s0_frozen_time_prefix_changed")
    used=result["used"]["timeout_ms"]
    previous=historical[-1] if historical else {}
    ids=[b["batch_id"] for b in batches]
    if len(set(ids))!=len(ids):
        raise ValueError("duplicate_time_batch")
    for i,row in enumerate(batches[3:],3):
        proof=evidence["registrations"].get(row["batch_id"])
        scope=require_registration(row,proof)
        boundary=proof["settled_window_ids"]
        n=min(len(boundary),len(settled))
        if not boundary or list(settled)[:n]!=boundary[:n] or not all(same(row.get(k),previous[k]) for k in ("run_family","plan_sha256","scope")):
            raise ValueError("s0_batch_boundary_or_binding_changed")
        before,at,extra,end=(row.get(k) for k in ("expected_total_ms","expected_used_ms","additional_ms","effective_total_ms"))
        if (any(type(v) is not int for v in (before,at,extra,end)) or before!=previous["effective_total_ms"] or
            not previous["expected_used_ms"]<=at<=before or extra<=0 or end!=before+extra or
            (len(settled)>=len(boundary) and at!=settled[boundary[-1]]) or
            row.get("automatic_renewal") is not False or row.get("resources_added") is not False or
            scope["child_task_id"]!=historical[-1]["observation_scope"]["child_task_id"]):
            raise ValueError("s0_batch_CAS_or_scope_changed")
        previous=row
        if i>=len(selected):
            if len(boundary)<=len(settled) or at<used:
                raise ValueError("s0_frozen_time_prefix_omits_prior_batch")
            continue
        if len(settled)<len(boundary) or used<at or result["total"]["timeout_ms"]!=before:
            raise ValueError("s0_batch_not_visible_at_boundary")
        result["time_batches"].append(deepcopy(row))
        result["total"]["timeout_ms"]=end
        result["remaining"]["timeout_ms"]+=extra
    return result
