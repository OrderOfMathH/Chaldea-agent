from copy import deepcopy

_CLOCK_KEYS = ("host_id", "boot_id", "domain_id", "source", "unit")


def _need(cond, msg):
    if not cond:
        raise ValueError(msg)


def _str(v, name):
    _need(isinstance(v, str) and bool(v.strip()), f"{name} invalid")
    return v


def _int(v, name):
    _need(isinstance(v, int) and not isinstance(v, bool), f"{name} invalid")
    return v


def _clock(v, name):
    _need(isinstance(v, dict), f"{name} invalid")
    dom = tuple(_str(v.get(k), f"{name}.{k}") for k in _CLOCK_KEYS)
    now = _int(v.get("now_ms"), f"{name}.now_ms")
    _need(dom[4] == 'ms' and now >= 0, f"{name} clock invalid")
    return dom, now


def _frame(v, name, owner, sid, dev):
    _need(isinstance(v, dict), f"{name} invalid")
    fid, sha = _str(v.get("frame_id"), f"{name}.frame_id"), _str(v.get("sha256"), f"{name}.sha256")
    _need(v.get('source')=='mumu_native_raw_lossless_png' and v.get('capture_encoding')=='native_rgba_v1',
          f'{name} original native pixels required')
    _need(v.get("owner") == owner and v.get("device_session_id") == sid and v.get("binding") == dev, f"{name} binding mismatch")
    return v, fid, sha, _clock(v.get("capture_started"), f"{name}.capture_started")


def validate_source(task):
    from s1_grant import original_instance_created
    _need(isinstance(task, dict), "task invalid")
    task_id = _str(task.get("task_id"), "task_id")
    _need(task.get("mode") == "s1_support" and task.get("status") == "completed", "task mode/status invalid")
    sup, att = task.get("s1_support"), task.get("s1_attempt")
    _need(isinstance(sup, dict) and isinstance(att, dict), "s1_support/s1_attempt invalid")
    scope_id, dev = _str(sup.get("scope_id"), "scope_id"), sup.get("device_binding")
    _need(isinstance(dev,dict) and dev==dict(instance='1',created_timestamp=original_instance_created()), "device_binding invalid")
    _need(sup.get("action") == "select_support" and sup.get("stop_at") == "team", "s1_support invalid")
    op_id = _str(att.get("operation_id"), "operation_id")
    _need(att.get("status") == "team_observed" and att.get("scope_id") == scope_id, "s1_attempt status/scope invalid")
    _need(att.get("input_reserved") is True and att.get("owner_released") is True, "lease state invalid")
    bind, ticket = att.get("binding"), att.get("ticket")
    _need(isinstance(bind, dict) and isinstance(ticket, dict), "binding/ticket invalid")
    owner, sid = bind.get("owner"), _str(bind.get("device_session_id"), "device_session_id")
    _need(isinstance(owner,dict) and owner.get('device_session_id')==sid and owner.get('lease_id'), 'owner invalid')
    actual = bind.get('device_binding') or {}
    _need(str(actual.get('instance'))=='1' and len(actual.get('instance_identity') or [])>=3 and
          actual['instance_identity'][2]==dev['created_timestamp'] and ticket.get('kind')=='select_support'
          and ticket.get('action_id')==op_id, 'binding/ticket invalid')
    dev=actual
    sf, sf_id, sf_sha, s_clk = _frame(att.get("support_frame"), "support_frame", owner, sid, dev)
    tf, tf_id, tf_sha, t_clk = _frame(att.get("team_frame"), "team_frame", owner, sid, dev)
    sel, team, rcpt, tc = att.get("selection"), att.get("team"), att.get("native_receipt"), att.get("team_consumption")
    _need(all(isinstance(x, dict) for x in (sel, team, rcpt, tc)), "attempt records invalid")
    _need(sf_id!=tf_id and sf_sha!=tf_sha and ticket.get('target')==
          {k:sel[k] for k in ('row_id','candidate_id','list_generation')} and
          att['request_id']==task.get('request_id') and task.get('game_actions')==1,
          'original selection occurrence changed')
    _need(sf_id != tf_id and sel.get("frame_id") == sf_id and sel.get("frame_sha256") == sf_sha, "selection/frame mismatch")
    _need(team.get("status") == "observed" and team.get("operation_id") == op_id and team.get("team_frame_id") == tf_id and team.get("team_sha256") == tf_sha, "team mismatch")
    cmd = rcpt.get("native_command")
    _need(rcpt.get('effect_confirmed') is False,'native return is not an effect receipt')
    bnd = cmd.get("boundary") if isinstance(cmd, dict) else None
    seq = _int(att.get("command_sequence"), "command_sequence")
    _need(isinstance(bnd, dict) and rcpt.get("kind") == "native_call_returned" and rcpt.get("actual_device_dispatch") is True and rcpt.get("command_kind") == "tap" and _int(cmd.get("sequence"), "sequence") == seq and seq >= 0 and bnd.get("operation_id") == op_id, "native_receipt invalid")
    _need(tc.get("operation_id") == op_id and tc.get("frame_id") == tf_id and tc.get("sha256") == tf_sha, "team_consumption mismatch")
    send_clk, ret_clk = _clock(bnd.get("at"), "boundary.at"), _clock(att.get("native_returned_at"), "native_returned_at")
    tc_cap, tc_end = _clock(tc.get("capture_started"), "tc.capture_started"), _clock(tc.get("consumed_at"), "tc.consumed_at")
    clks = (s_clk, send_clk, ret_clk, t_clk, tc_end)
    _need(tc_cap == t_clk and len({c[0] for c in clks}) == 1, "clock mismatch")
    s_ms, send_ms, ret_ms, t_ms, tc_ms = (c[1] for c in clks)
    send_age, tc_age = _int(bnd.get("elapsed_ms"), "boundary.elapsed_ms"), _int(tc.get("elapsed_ms"), "tc.elapsed_ms")
    _need(s_ms <= send_ms <= ret_ms <= t_ms <= tc_ms and send_age == send_ms - s_ms and tc_age == tc_ms - t_ms and 0 <= send_age <= 1500 and 0 <= tc_age <= 1500, "timing invalid")
    for obj in (ticket, sel, rcpt):
        _need(("operation_id" not in obj or obj["operation_id"] == op_id) and ("scope_id" not in obj or obj["scope_id"] == scope_id), "identity contradiction")
    if "returned_at" in rcpt:
        _need(_clock(rcpt["returned_at"], "native_receipt.returned_at") == ret_clk, "returned_at mismatch")
    return {
        "source_task_id": task_id,
        "operation_id": op_id,
        "selection": deepcopy(sel),
        "support_frame": deepcopy(sf),
        "team_frame": deepcopy(tf),
        "team": deepcopy(team),
        "native_receipt": deepcopy(rcpt),
    }
