"""Offline audit of 04 handoff, historical real capture, and refusal evidence."""
import argparse
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import statistics
import sys

from sampling04_catalog import ROOT, APP, ALIASES, read, save, sha
sys.path[:0]=[str(ROOT/'dev'),str(ROOT/'dev/codex_bridge')]
from vision03_evaluation import split_audit
from codex_bridge.monitor_reader import read_monitor


def audit_catalog(catalog):
    rows=deepcopy(catalog['samples'])
    for row in rows:
        row['battle_family']=ALIASES.get(row['battle_family'],row['battle_family'])
    trained=[ALIASES.get(f,f) for f in catalog['model_training_families']]
    result=split_audit(rows,trained)
    sources=defaultdict(set)
    ids=set()
    for row in rows:
        if row['sample_id'] in ids: result['problems'].append(dict(reason='duplicate_sample_id'))
        ids.add(row['sample_id'])
        if row.get('source_video_sha256'):
            sources[row['source_video_sha256']].add((row['battle_family'],row['split']))
        if row.get('split')=='independent_test' and (row.get('annotation_status')!='second_review_accepted' or row.get('sealed_before_capture') is not True):
            result['problems'].append(dict(reason='independent_sample_not_sealed_and_reviewed'))
    for key,groups in sources.items():
        if len(groups)>1: result['problems'].append(dict(reason='source_video_cross_family_or_split',sha256=key))
    result['valid']=not result['problems']
    result['independent_test_battles']=len({r['battle_family'] for r in rows if r['split']=='independent_test'}) if result['valid'] else 0
    return result


def audit_label(label):
    errors=[]
    if not label.get('annotation_basis'): errors.append('basis_missing')
    if label.get('observable') is False and (label.get('damage_value') is not None or label.get('actual_critical') is not None):
        errors.append('unobservable_must_remain_unknown')
    if type(label.get('actual_critical')) not in (bool,type(None)): errors.append('critical_not_tristate')
    if label.get('actual_critical') is False and 'absent CRITICAL only'==label.get('annotation_basis'):
        errors.append('absence_not_negative_evidence')
    box=label.get('bbox_xyxy');size=label.get('image',{}).get('size')
    if box and size and not (0<=box[0]<box[2]<=size[0] and 0<=box[1]<box[3]<=size[1]):
        errors.append('bbox_outside_frame')
    return errors


def verify(handoff):
    handoff=Path(handoff)
    checked={};errors=[];unavailable=[]
    def check(item):
        if isinstance(item,dict):
            if 'path' in item and 'sha256' in item:
                path=Path(item['path'])
                if item.get('available') is False:
                    unavailable.append(str(path))
                else:
                    if str(path) not in checked: checked[str(path)]=sha(path)
                    if checked[str(path)]!=item['sha256']:errors.append('hash_mismatch:'+str(path))
            for key,value in item.items():
                if key not in ('path','sha256'):check(value)
        elif isinstance(item,list):
            for value in item: check(value)
    manifest=read(handoff/'manifest.json');check(manifest)
    for entry in manifest['files']:check(read(entry['path']))
    catalog=read(handoff/'dataset.json');audit=audit_catalog(catalog)
    errors.extend(str(p) for p in audit['problems'])
    for sample in catalog['samples']:
        if sha(sample['image'])!=sample['sha256']:errors.append('sample_hash:'+sample['sample_id'])
    labels=read(handoff/'visible-hit-labels.json')['labels']
    for label in labels:errors.extend(label['sample_id']+':'+e for e in audit_label(label))
    cap=APP/'evidence/sampling04_20261024/current-01'
    run=read(cap/'result.json');latencies=[]
    for row in run['frames']:
        frame=row['frame'];receipt=row['receipt'];seq=frame['sequence']
        if sha(cap/'publication'/frame['relative_path'])!=frame['sha256']:errors.append('raw_frame_hash')
        original=read(cap/('envelope-%04d.json'%seq))
        if any(original[k]!=receipt[k] for k in ('frame','clock','binding','lifecycle')):errors.append('capture_receipt_changed')
        review=read(cap/row['review_path'])
        if not review['current_capture_candidate'] or review['live_observation'] or review['device_dispatch']:
            errors.append('historical_candidate_layer')
        if any(v['status']!='unknown' for v in original['fields'].values()): errors.append('unexpected_promoted_field')
        clock=receipt['clock']
        latencies.append(dict(sequence=seq, capture_ms=row['capture_completed_ms']-clock['captured_ms'],
            producer_stamp_ms=clock['published_ms']-clock['captured_ms'],
            publication_write_complete_ms=row.get('publication_completed_ms'),
            inference_ms=None,upload_complete_ms=None))
    stopped=read(cap/'review-after-stop.json')
    if stopped['current_capture_candidate'] or stopped['fresh']:errors.append('stopped_capture_still_fresh')
    # Real current clock: never inject old time to make archives current.
    current_review=read_monitor(cap/'publication',run['binding'],read(cap/'publication/collector-identity.json'))
    if current_review['fresh'] or current_review['live_observation']:errors.append('archive_promoted_now')
    refused=read(APP/'evidence/sampling04_20261024/current-02-20261025/result.json')
    if refused['frames'] or refused['game_actions']!=0 or refused['probe_lock_present_after_exit']:
        errors.append('failed_capture_did_not_stop_cleanly')
    return dict(schema_version='sampling04-verification-1',valid=not errors,errors=errors,
        hash_checked_references=len(checked),unavailable_sources=unavailable,catalog_audit=audit,
        regression_frames=len(catalog['samples']),visible_hit_labels=len(labels),
        historical_real_frames=len(run['frames']),historical_running_reviews=4,
        current_scene_confirmed=False,current_capture_outcome=refused['outcome'],current_capture_error=refused['error'],
        archive_review_now={k:current_review.get(k) for k in ('fresh','frame_age_ms','clock_status','blockers','live_observation')},
        timings=dict(rows=latencies,capture_mean_ms=statistics.mean(r['capture_ms'] for r in latencies),
            producer_stamp_mean_ms=statistics.mean(r['producer_stamp_ms'] for r in latencies),
            publication_completion_measured=False,inference_measured=False,upload_completion_measured=False,
            note='Four historical samples only; producer stamp precedes file write, NOT complete publication latency'),
        independent_test_battles=0,game_actions=0,device_connected_by_verifier=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--handoff',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    if args.output.exists():raise FileExistsError('Preserve earlier verification')
    result=verify(args.handoff);save(args.output,result)
    print('valid=%s; references=%s; independent_battles=%s'%(result['valid'],result['hash_checked_references'],result['independent_test_battles']))
    sys.exit(0 if result['valid'] else 1)
