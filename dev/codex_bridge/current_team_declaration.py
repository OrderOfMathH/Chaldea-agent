"""Trusted independent current-Team declaration check (equality/types only).

Grants no game actions, carries no inherited selection permission and never
attributes the scene to a prior operation (selection_attribution='unknown').
"""
from registration import same
from current_entry_grant import trusted
import re

SCHEMA = "automata-independent-current-team-declaration-1"
_HEX = re.compile(r"[0-9a-f]{64}")
_IDS = ("target_task_id", "run_family", "quest_label", "normal_entry_authority_id", "operator")
_HASHES = ("plan_file_sha256", "plan_sha256")
_OBS = frozenset(("request_id", "task_id", "frame_id", "sha256"))
_EXPECTED = frozenset(_IDS + _HASHES + ("subject", "current_team_observation"))
_FIXED = {"schema": SCHEMA, "confirms_current_quest_and_team": True, "selection_attribution": "unknown"}
_KEYS = _EXPECTED | frozenset(_FIXED) | {"authorization_ref"}
FIRST_OWNER_FRAME='target_owner_first_frame'
ENTRY_LEAVES={'team_open_master_equipment':1,'team_return_master_equipment':1,'enter_quest':1}


def _text(v):
    return type(v) is str and bool(v.strip())


def _hex(v):
    return type(v) is str and _HEX.fullmatch(v) is not None


def _check_expected(e):
    if type(e) is not dict or frozenset(e) != _EXPECTED:
        raise ValueError("expected_keys_invalid")
    for k in _IDS:
        if not _text(e[k]):
            raise ValueError("expected_%s_invalid" % k)
    for k in _HASHES:
        if not _hex(e[k]):
            raise ValueError("expected_%s_invalid" % k)
    s = e["subject"]
    if type(s) is not dict or set(s) != {"instance","created_timestamp"} or type(s["created_timestamp"]) is not int or s["created_timestamp"] <= 0 or s.get("instance") != "1":
        raise ValueError("expected_subject_invalid")
    o = e["current_team_observation"]
    if isinstance(o,dict) and o.get('kind')==FIRST_OWNER_FRAME:
        if (set(o)!={'kind','request_id','task_id'} or o['task_id']!=e['target_task_id'] or not _text(o['request_id'])):
            raise ValueError('current_entry_own_request_required')
        return
    if type(o) is not dict or frozenset(o) != _OBS or not all(_text(o[k]) for k in _OBS) or not _hex(o["sha256"]):
        raise ValueError("expected_current_team_observation_invalid")


def resolve_declaration(source, reference, expected):
    if not _text(reference):
        raise ValueError("reference_invalid")
    _check_expected(expected)
    raw = trusted(source, reference)
    decl = raw.get('player_declaration', raw)
    if not isinstance(decl,dict):raise ValueError('declaration_not_dict')
    own=expected['current_team_observation'].get('kind')==FIRST_OWNER_FRAME
    if frozenset(decl) != (_KEYS|{'allowed_entry_leaves'} if own else _KEYS):
        raise ValueError("declaration_keys_invalid")
    if own and not same(decl['allowed_entry_leaves'],ENTRY_LEAVES):
        raise ValueError('current_entry_stage_leaf_permission_required')
    for k, v in _FIXED.items():
        if not same(decl[k], v):
            raise ValueError("%s_mismatch" % k)
    if not same(decl["authorization_ref"], reference):
        raise ValueError("authorization_ref_mismatch")
    for k in sorted(_EXPECTED):
        if not same(decl[k], expected[k]):
            raise ValueError("%s_mismatch" % k)
    return decl
