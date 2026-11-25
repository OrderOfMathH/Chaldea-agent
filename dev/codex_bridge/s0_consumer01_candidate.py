"""Produce minimal same-owner consumer candidate, never patch shared 01."""
from pathlib import Path
import hashlib,difflib,json
APP=Path(__file__).resolve().parents[1]/'fgo_automata'
BASE='6587a0510a7bd709b6de2b68f35f8073c73b2b8d41c339989100548b0850ce86'

def build(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    p=APP/'execution_entry_continue.py';raw=p.read_bytes();old=raw.decode('utf8').replace('\r\n','\n');base=hashlib.sha256(raw).hexdigest()
    if base!=BASE:raise ValueError('01_base_changed:execution_entry_continue.py')
    marker='def attach_entry(runtime,state):'
    helper='''def review_existing_child_support(service,request_id,session,*,fixture_reader=None):
    """Original owner already connected under the charged S0 window/host lock.

    No new owner, no input, no continuation initialization. Caller disconnects
    and settles the same window in finally; lost replies only inspect.
    """
    service.claim_child_support_observation(request_id,session)
    if fixture_reader is None:
        from execution_player_restore import load_reader
        load_reader()  # Original fixed reader warm-up BEFORE the single capture.
    intent=service.begin_child_support_capture(request_id,session)
    frame=session.capture()
    frame.update(deepcopy(intent['context']),owner=deepcopy(session.lease.owner),
        device_session_id=session.session_id,consumer_readable=session.clock())
    session.last_frame=deepcopy(frame)
    service.review_child_support_observation(request_id,session,frame,fixture_reader=fixture_reader)
    receipt=service.commit_child_support_observation(request_id,session)
    session.s0_support_request_id=request_id
    return receipt


'''
    assert old.count(marker)==1
    new=old.replace(marker,helper+marker,1)
    line="    session=runtime.session\n"
    addition='''    session=runtime.session
    if checkpoint.get('outcome')=='player_support_restored' and state.get('phase')=='paused':
        from task_service import TaskService
        service=TaskService(runtime.bridge.store.directory.parent.parent)
        ident=getattr(session,'s0_support_request_id',None)
        require(ident is not None,'current_child_support_receipt_required_before_attach')
        current=service.consume_child_support_checkpoint(ident,session)
        require(current['historical_checkpoint_sha256']==digest(checkpoint),'child_support_history_changed')
        runtime.entry_session=ReentrySession(Path(state['entry_session_path']),current['entry_state'])
        return
'''
    assert new.count(line)==1;new=new.replace(line,addition,1);compile(new,p.name,'exec')
    (out/p.name).write_text(new,encoding='utf8')
    (out/'consumer01.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),
        fromfile='a/dev/fgo_automata/'+p.name,tofile='b/dev/fgo_automata/'+p.name)),encoding='utf8')
    pins=dict(file=p.name,base_sha256=base,candidate_sha256=hashlib.sha256((out/p.name).read_bytes()).hexdigest())
    (out/'base-pins.json').write_text(json.dumps(pins,indent=2),encoding='utf8');return pins
