"""Exact minimal 01 patches. Writes ONLY requested new isolated candidate folder."""
from pathlib import Path
import hashlib,difflib,json
APP=Path(__file__).resolve().parents[1]/'fgo_automata'
BASE={
 'execution_trial.py':'db8099cacaf3abc60bbb5ff4f52e7f8eab465f14977bcbb0436e7725e547895d',
 'execution_t1_recovery.py':'0ca8bbe4026f204166c93ae7f063abb9f409bd2f5a8f814ec2edb72018d37399',
 'owned_t1_recovery_loop.py':'ee09dabbe8f01cb525f7b26eea455ce895be561cc4e5d182f817defd51695c46',
 'owned_task_loop.py':'56c8c12cdd3437f22e7a5c8267b610e1440e317700c2a77ef604a9bf37bfd5d6',
 'execution_entry.py':'3a264bc7af97ff2c237af3b75c4c8910742582f1af6fffc8c2dc3e5a6b190a41'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def once(s,a,b):
    if s.count(a)!=1:raise ValueError('candidate_hunk_not_unique:'+a[:80])
    return s.replace(a,b,1)
def build(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);diffs=[];pins={}
    for name,base in BASE.items():
        p=APP/name
        if sha(p)!=base:raise ValueError('01_base_changed:'+name)
        old=p.read_text(encoding='utf8');s=old
        if name=='execution_trial.py':
            s=once(s,"TEAM_PREPARATION_LEAVES=", "from recovery_auth06 import (SCHEMA as RECOVERY_AUTH06_SCHEMA, install_guard, selected_row,\n    save_trial, select as recovery_select, reserve_guard, serialized)\n\nTEAM_PREPARATION_LEAVES=")
            s=once(s,"        require(not s.get('result_review_only')", "        if a.get('recovery_authority06'):install_guard(runtime,a,a['recovery_kind06'])\n        require(not s.get('result_review_only')")
            s=once(s,"        prior=s.get('supervised_trial')","        prior=selected_row(s,a)")
            s=once(s,"        s['supervised_trial']=row;runtime.bridge.store.save(db,s)","        save_trial(s,a,row);runtime.bridge.store.save(db,s)")
            s=once(s,"s=runtime._check();row=s.get('supervised_trial');", "s=runtime._check();row=recovery_select(runtime,role) if role else s.get('supervised_trial');")
            s=once(s,'def reserve(runtime, request_id, role, action_ref, frame, point, costs=None):','@serialized\ndef reserve(runtime, request_id, role, action_ref, frame, point, costs=None):')
            s=once(s,"        row=s['supervised_trial'];require(request_id not in row['requests']", "        reserve_guard(runtime,current['authorization'],role,costs)\n        row=selected_row(s,current['authorization']);require(request_id not in row['requests']")
        elif name=='execution_t1_recovery.py':
            s=once(s,"IDENTITY=", "from recovery_auth06 import (SCHEMA as RECOVERY_AUTH06_SCHEMA, lifecycle_install_guard, lifecycle_guard)\n\nIDENTITY=")
            s=once(s,"        old=s.get('t1_lifecycle_trial')", "        lifecycle_install_guard(r,a,s)\n        old=s.get('t1_lifecycle_trial')")
            s=once(s,"        expected=dict(app_pids=[] if action=='close' else None", "        lifecycle_guard(r,action)\n        expected=dict(app_pids=[] if action=='close' else None")
        elif name=='owned_t1_recovery_loop.py':
            s=once(s,'def before_capture(runtime):', '''def ensure_authority(runtime,purpose):
    from task_service import TaskService
    service=TaskService(runtime.bridge.store.directory.parent.parent)
    receipt=service.consume_recovery_authorization(runtime._state()['task_id'],runtime,purpose)
    require(receipt is None or receipt['status']=='installed','recovery_authority_inspect_required')
    return receipt


def before_capture(runtime):''')
            s=once(s,"    s=runtime._check();trial=s.get('t1_lifecycle_trial')", "    old=runtime._check().get('t1_recovery')\n    if old and old['attack_id']==op['operation_id']:return\n    ensure_authority(runtime,'recovery')\n    s=runtime._check();trial=s.get('t1_lifecycle_trial')")
        elif name=='owned_task_loop.py':
            s=once(s,"    if s['phase']=='reentry_required':\n        # Retain", "    if s['phase']=='reentry_required':\n        from owned_t1_recovery_loop import ensure_authority\n        ensure_authority(runtime,'reentry')\n        # Retain")
            # Prevent automatic B3 transfer after this independently bounded reentry.
            key="    if (s.get('t1_recovery') or {}).get('failure') and not s['t1_recovery'].get('commit') and s['phase']=='recovering':"
            s=once(s,key,"    if s.get('recovery_post_enter06'):return 'reentry_scope_ended_reconcile_new_authority'\n"+key)
        elif name=='execution_entry.py':
            s=once(s,"        permission=normal_entry_authority(runtime,s.get('supervised_trial',{}).get('authorization',{}))",
                "        from recovery_auth06 import select as recovery_select\n        permission=normal_entry_authority(runtime,(recovery_select(runtime,'enter_quest') or {}).get('authorization',{}))")
            s=once(s,"                s['battle_entry_handoff']=handoff;s.pop('battle_entry_rebound',None)",
                "                from recovery_auth06 import note_enter\n                note_enter(runtime,s,handoff)\n                s['battle_entry_handoff']=handoff;s.pop('battle_entry_rebound',None)")
        compile(s,name,'exec');(out/name).write_text(s,encoding='utf8')
        diffs.extend(difflib.unified_diff(old.splitlines(True),s.splitlines(True),
            fromfile='a/dev/fgo_automata/'+name,tofile='b/dev/fgo_automata/'+name))
        pins[name]=dict(base_sha256=base,candidate_sha256=sha(out/name))
    (out/'consumer01.patch').write_text(''.join(diffs),encoding='utf8')
    (out/'base-pins.json').write_text(json.dumps(pins,indent=2),encoding='utf8')
    return pins
