"""Consume 03's actual offline packet and original bytes without forging capture."""
from copy import deepcopy
import hashlib
from pathlib import Path
import struct
from legacy import ROOT
from monitor_reader import bounded_read,load_json
from observation_contract import FIELDS,FIELD,validate_shape


def read_candidates(path,frame_root=ROOT):
    if path is None:return dict(status='not_configured',device_dispatch=False,live_observation=False)
    path=Path(path).resolve();raw=bounded_read(path,2*1024*1024);packet=load_json(raw)
    if packet.get('schema_version')!='vision03-candidates-1':raise ValueError('candidate_schema_not_supported')
    if packet.get('clock') is not None or packet.get('freshness')!='not_established_offline':
        raise ValueError('offline_packet_cannot_claim_capture_clock')
    frame=packet['frame'];root=Path(frame_root).resolve();target=Path(frame['path']).resolve()
    if root not in target.parents:raise ValueError('candidate_frame_outside_evidence_root')
    data=bounded_read(target,32*1024*1024)
    if hashlib.sha256(data).hexdigest()!=frame['sha256']:raise ValueError('candidate_original_frame_hash_mismatch')
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or data[12:16]!=b'IHDR':raise ValueError('candidate_png_header_required')
    width,height=struct.unpack('>II',data[16:24])
    if (width,height)!=(frame['width'],frame['height']):raise ValueError('candidate_frame_dimensions_mismatch')
    review={};fields=packet['fields']
    if set(fields)!=set(FIELDS):raise ValueError('candidate_field_set_mismatch')
    for name,value in fields.items():
        validate_shape(value,FIELD)
        if value['status']=='verified' or value['verified_by'] is not None:
            raise ValueError('candidate_packet_cannot_grant_verification')
        for ev in value['evidence']:
            if ev['frame_id']!=frame['frame_id'] or ev['frame_sha256']!=frame['sha256'] or ev['producer_id']!='vision03-candidates-1':
                raise ValueError('candidate_field_frame_mismatch:'+name)
        review[name]=dict(status=value['status'],value=deepcopy(value['value']),evidence=deepcopy(value['evidence']))
    return dict(status='historical_candidate',schema_version='automata-candidate-read-1',
        publication_sha256=hashlib.sha256(raw).hexdigest(),source_file=str(path),original_frame=dict(frame),
        original_frame_hash_matches=True,original_context=deepcopy(packet.get('context',{})),
        producer_adapter_sha256=packet.get('models',{}).get('adapter_sha256'),fields=review,
        fresh=False,frame_age_ms=None,publication_latency_ms=None,clock=None,layer='candidate',
        blockers=['historical_capture_clock_missing','collector_lifecycle_unbound',
                  'not_bound_to_current_session_attempt','independent_field_acceptance_missing'],
        verified_observation=None,verified_for_execution=False,live_observation=False,device_dispatch=False)
