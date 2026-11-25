"""Original adjacent capture receipts for fixed03 confirmation. No collector."""
from copy import deepcopy
import hashlib,json
from pathlib import Path
from execution_native import require
from execution_pages import digest
from execution_timing import CLOCK

VERSION='formation-pair01-20261104-1'


def pair_from_receipts(current,owner_events,requests,task_events,directory):
    """Read-only historical consistency; does NOT grant current freshness."""
    directory=Path(directory).resolve()
    published=[(i,e['frame']) for i,e in enumerate(owner_events) if e.get('event')=='capture_published']
    matches=[j for j,(_,f) in enumerate(published) if f['frame_id']==current['frame_id']]
    require(len(matches)==1,'formation_current_capture_receipt_required')
    j=matches[0];require(j>0,'formation_reference_frame_required')
    previous_index,previous=published[j-1];current_index,original=published[j]
    require(j==len(published)-1 and all(current.get(k)==v for k,v in original.items()),
        'formation_current_capture_not_latest_or_changed')
    require(previous['capture_generation']+1==current['capture_generation'] and
        previous['device_session_id']==current['device_session_id'] and
        previous['lifecycle_generation']==current['lifecycle_generation'], 'formation_pair_generation_changed')
    require(previous['binding']==current['binding'] and previous['resolution']==current['resolution'] and
        previous['source']==current['source'],'formation_pair_device_changed')
    a=previous['capture_started'];b=current['capture_started']
    require(all(a.get(k) is not None and a.get(k)==b.get(k) for k in (*CLOCK,'source','unit')) and
        0<b['now_ms']-a['now_ms']<=2000,'formation_pair_clock_or_gap_changed')
    interval=owner_events[previous_index+1:current_index+1]
    require(all(e.get('session_id')==current['device_session_id'] for e in owner_events),
        'formation_pair_owner_changed')
    require(not any(e.get('event','').startswith(('input_','lifecycle_')) or
        e.get('event') in ('fault','command_timeout','disconnected','connected') for e in interval),
        'formation_pair_intervening_input_or_lifecycle')
    # Each picture must belong to a returned capture of THIS original runtime.
    for f in (previous,current):
        captured=[r for r in requests.values() if r.get('kind')=='capture' and r.get('status')=='returned' and
            r.get('result')==dict(frame_id=f['frame_id'],sha256=f['sha256'])]
        require(len(captured)==1,'formation_pair_runtime_receipt_missing')
        path=Path(f['original_path']).resolve()
        require(path.parent==directory and path.stem==f['frame_id'],'formation_pair_path_unbound')
        saved=json.loads(path.with_suffix('.json').read_bytes())
        require(all(f.get(k)==v for k,v in saved.items()) and
            hashlib.sha256(path.read_bytes()).hexdigest()==f['sha256'],'formation_pair_original_changed')
    bound=[e for e in task_events if e.get('event') in ('runtime_event_bound','runtime_navigation_event_bound') and
        e.get('clock',{}).get('now_ms',float('inf'))<=b['now_ms']]
    require(bound and bound[-1]['runtime_event']==current['runtime_event'] and
        bound[-1]['clock']['now_ms']<=a['now_ms'] and
        all(bound[-1]['clock'][k]==b[k] for k in CLOCK),'formation_pair_runtime_event_changed')
    return dict(version=VERSION,previous=deepcopy(previous),current_frame_id=current['frame_id'],
        current_sha256=current['sha256'],event=deepcopy(current['runtime_event']),
        owner_log_sha256=digest(owner_events),task_event_sha256=digest(task_events),
        current_authorization=None,historical_consistency_only=True)


def current_confirmation_pixels(runtime,current,vision,pins):
    """Called only after publication; v3 needs the actual current sidecar."""
    from execution_entry_reconcile import load_reader
    from support_native_overlap01 import verified_source_after_publication
    with runtime.session.mutex:
        png=runtime.validate_frame(current);s=runtime._check()
        fixed,expected=load_reader('team_confirm_formation')
        require(vision is fixed and pins==expected,'formation_pair_fixed_reader_required')
        events_path=runtime.session.directory/'events.jsonl';data=events_path.read_bytes()
        require(len(data)<=8*1024*1024,'formation_pair_owner_journal_oversized')
        events=[json.loads(line) for line in data.splitlines()]
        with runtime.bridge.store.connect() as db:
            rows=db.execute('SELECT body FROM events ORDER BY seq DESC LIMIT 2001').fetchall()
        require(len(rows)<2001,'formation_pair_task_journal_oversized')
        journal=[json.loads(r[0]) for r in reversed(rows)]
        proof=pair_from_receipts(current,events,s['owned_runtime']['requests'],journal,runtime.session.directory)
        previous=proof['previous'];old=Path(previous['original_path']).read_bytes()
        # Old source integrity is checked, but its clock is never made current.
        verified_source_after_publication(runtime,previous,old)
        verified_source_after_publication(runtime,current,png)
        report=vision.analyze(current['original_path'],frame_id=current['frame_id'],previous_path=previous['original_path'])
        runtime.validate_frame(current)
        require(runtime._check()==s and events_path.read_bytes()==data,'formation_pair_state_changed')
        report['owner_pair_receipt']=proof
        return report
