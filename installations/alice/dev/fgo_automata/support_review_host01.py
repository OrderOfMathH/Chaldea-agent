"""One read-only owner window for the existing current-Support contract."""
from copy import deepcopy
from pathlib import Path
import threading
import uuid
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'codex_bridge'))


def run(scope_file,*,session_factory=None,fixture_reader=None):
    from task_service import TaskService
    from store import Store
    from legacy import digest
    from monitor_reader import load_json
    from task_bootstrap import write
    from clock_contract import read_clock
    from execution_native import require
    from execution_entry_reconcile import capture_current_support_review,review_selection,commit_selection,SCHEMA
    from support_review_window06 import claim_locked,settle_locked,validate_scope
    scope=load_json(Path(scope_file).read_bytes())
    service=TaskService(scope['root']);parent=scope['task_id'];rid=scope['request_id']
    b=service._bridge(parent);request=service.entry_reconciliation_request(parent,rid)
    # Preload immutable code/resources before the new timed device window.
    if session_factory is None:
        require(fixture_reader is None,'fixture_reader_forbidden_on_device')
        from execution_player_restore import load_reader
        load_reader()
        if scope['device_config']['capture_encoding']=='mumu_native_rgba_v1':
            from owned_team_loop import native_projection
            native_projection()
    record=service.reserve_current_support_review(parent,rid,scope,request['family_budget_sha256'])
    if record['status']!='reserved':
        return dict(status='already_claimed_no_automatic_reconnect',window=record,device_connected=False)
    owner=None;timer=None;watcher=None;watch_done=threading.Event();result=None;outcome='failed'
    claim_id=uuid.uuid4().hex
    with Store(service.directory/'session-host').owner():
        service._require_released_entry_owner(parent)
        validate_scope(service,parent,request,scope,read_clock())
        with b.store.connect() as db:state=b.store.state(db)
        require(b.store.stop_file.exists() and state['phase']=='stopped','stopped_task_readonly_only')
        stop=b.store.stop_file.stat();signature=(stop.st_mtime_ns,stop.st_ctime_ns)
        require(scope['device_config']['instance']==state['local_execution_receipt']['frame']['binding']['instance'],
                'readonly_instance_changed')
        record=claim_locked(service,parent,rid,claim_id)
        directory=service.path(parent)/('owner01-support-review-'+scope['window_id'])
        directory.mkdir(parents=True,exist_ok=False)
        health_path=service.directory/'session-host/state.json'
        prior_health=load_json(health_path.read_bytes()) if health_path.exists() else {}
        health=dict(prior_health,task_id=parent,phase='running',owner_released=False,
                    device_connected=False,lease_held=False,review_window_id=scope['window_id'])
        write(health_path,health)
        def renewed_stop():
            try:
                st=b.store.stop_file.stat();return (st.st_mtime_ns,st.st_ctime_ns)!=signature
            except OSError:return True
        try:
            if session_factory is None:
                from launcher import open_device_session
                session_factory=open_device_session
            require(not renewed_stop(),'new_STOP_before_support_connect')
            # DeviceSession owns creation of its directory (exist_ok=False).
            # Keep host receipts outside it; never pre-create a session folder.
            owner=session_factory(**scope['device_config'],directory=directory/'device',deadline=scope['expires'])
            owner.support_review_claim_id=claim_id
            health.update(device_connected=True,lease_held=True)
            write(health_path,health)
            def watch_stop():
                while not watch_done.wait(.05):
                    if renewed_stop():owner.stop();return
            watcher=threading.Thread(target=watch_stop,daemon=True);watcher.start()
            timer=threading.Timer(max(.001,(scope['expires']['now_ms']-read_clock()['now_ms'])/1000),owner.stop)
            timer.daemon=True;timer.start()
            require(not renewed_stop(),'new_STOP_during_support_connect')
            review_scope=dict(schema=SCHEMA,review_id=rid,task_binding=request['task_binding'],
                scope=scope['binding']['scope'],action_id=request['action_id'],entry_sha256=request['entry_sha256'],
                operator=scope['operator'],authorization_ref=scope['authorization_ref'],expires=scope['expires'])
            frame=capture_current_support_review(b,owner,review_scope)
            require(not renewed_stop(),'new_STOP_during_support_capture')
            review=review_selection(b,owner,frame,review_scope,fixture_reader=fixture_reader)
            require(not renewed_stop(),'new_STOP_before_support_commit')
            committed=False
            if review['status']=='player_support_restore_verified':
                commit_selection(b,rid);committed=True;outcome='review_committed'
            else:outcome='stopped'
            result=dict(status='support_review_committed' if committed else 'support_review_blocked',
                task_id=parent,request_id=rid,window_id=scope['window_id'],review_status=review['status'],
                blockers=review['blockers'],frame=frame,review_sha256=review['sha256'],
                original_action_effect_verified=False,current_support_verified=committed,
                device_connected=True,game_inputs=0,game_lifecycle_actions=0,automatic_retry=False)
            write(directory/'result.json',result)
        except Exception as exc:
            write(directory/'failure.json',dict(status='blocked',error=type(exc).__name__,reason=str(exc),
                device_connected=owner is not None,game_inputs=0,automatic_retry=False))
            raise
        finally:
            if timer:timer.cancel()
            watch_done.set()
            if watcher:watcher.join(.2)
            try:
                if owner:owner.disconnect()
                health.update(phase='stopped',owner_released=True,device_connected=False,lease_held=False)
                write(health_path,health)
            finally:
                closed=settle_locked(service,parent,rid,claim_id,outcome,read_clock())
                write(directory/'window-receipt.json',closed)
        result.update(device_disconnected=True,window=closed)
        write(directory/'result.json',result)
        return result
