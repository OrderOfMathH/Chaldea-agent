"""Read existing publications only. No collector, controller or trust promotion."""
import hashlib
import json
from pathlib import Path
from observation_contract import inspect_envelope


def load_json(raw):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('duplicate_json_key:'+key)
            result[key]=value
        return result
    def nonfinite(value):raise ValueError('nonfinite_json:'+value)
    return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=pairs,parse_constant=nonfinite)


def bounded_read(path,limit):
    with path.open('rb') as stream:raw=stream.read(limit+1)
    if len(raw)>limit:raise ValueError('publication_or_sample_too_large')
    return raw


def sample_hash(directory,name,expected):
    target=(directory/name).resolve() if isinstance(name,str) else None
    if target is None or target.parent!=directory:raise ValueError('sample_path_outside_observer_directory')
    return target.is_file() and hashlib.sha256(bounded_read(target,32*1024*1024)).hexdigest()==expected


def read_monitor(directory,expected_binding=None,attachment=None,previous=None,now=None,required_fields=None,*,max_age_ms=1500):
    base=dict(live_observation=False,current_capture_candidate=False,verified_for_execution=False,device_dispatch=False,
              frame_age_ms=None,publication_latency_ms=None,verified_observation=None)
    if directory is None:return dict(base,status='not_configured')
    directory=Path(directory).resolve()
    # Once a new envelope exists, never silently fall back to older data.
    path=directory/'observation.json'
    if not path.exists():path=directory/'latest.json'
    if not path.exists():return dict(base,status='unavailable',blockers=['publication_missing'])
    if path.resolve().parent!=directory:raise ValueError('publication_outside_observer_directory')
    raw=bounded_read(path,2*1024*1024);data=load_json(raw)
    finished=(directory/'result.json').exists() or (directory/'STOP').exists()
    common=dict(publication_file=path.name,publication_sha256=hashlib.sha256(raw).hexdigest(),
                collector_finished=finished,candidate=data)
    if not isinstance(data,dict):raise ValueError('unsupported_monitor_schema')
    if data.get('schema_version')=='vision-preview-1':
        valid=None;sample=data.get('sample')
        if isinstance(sample,dict):valid=sample_hash(directory,sample.get('path'),sample.get('sha256'))
        reasons=['legacy_clock_domain_missing','session_plan_attempt_identity_unbound','collector_lifecycle_unbound']
        if finished:reasons.append('collector_finished')
        if data.get('expired') is not False:reasons.append('producer_expired_or_unknown')
        return dict(base,**common,status='stale_or_finished' if finished else 'legacy_unbound',layer='candidate',
                    fresh=False,sample_hash_matches=valid,clock_status='unverified',blockers=reasons,
                    note='Raw captured_ms has no proven boot/domain; no effective frame age or latency.')
    if data.get('schema_version') not in ('automata-observation-envelope-1','automata-observation-envelope-2'):
        raise ValueError('unsupported_monitor_schema')
    if now is None:
        from clock_contract import read_clock
        now=read_clock()
    options={} if required_fields is None else dict(required_fields=required_fields)
    result=inspect_envelope(data,expected_binding,attachment,now,previous,max_age_ms=max_age_ms,**options)
    frame=data.get('frame');valid=False
    if isinstance(frame,dict):valid=sample_hash(directory,frame.get('relative_path'),frame.get('sha256'))
    if not valid:result['blockers'].append('frame_artifact_missing_or_hash_mismatch')
    if finished:result['blockers'].append('collector_finished')
    if result['blockers']:
        result.update(fresh=False,live_observation=False,current_capture_candidate=False,next_watermark=None,is_new_frame=False,
                      layer='candidate',verified_observation=None)
    result.update(common,sample_hash_matches=valid,status='fresh_candidate' if result['fresh'] else 'quarantined')
    return result
