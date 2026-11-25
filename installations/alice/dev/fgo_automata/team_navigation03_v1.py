"""Offline/current-owner team pixels; no capture, input or plan-filled identity."""
from copy import deepcopy
import hashlib,json,time
from pathlib import Path
import cv2
import numpy as np
from support_vision import read_image,crop,score_template

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/team_navigation03_v1'
VERSION='team-navigation03-1'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

class TeamNavigation03:
    def __init__(self):
        self.assets_sha256=sha(ASSETS/'manifest.json')
        self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        self.sift=cv2.SIFT_create();self.matcher=cv2.BFMatcher();self.refs=[];self.templates={}
        for e in self.meta['entries']:
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('team_asset_changed')
            im=read_image(p)
            if e['role']=='atlas_face':
                kp,des=self.sift.detectAndCompute(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY),None)
                if des is not None:self.refs.append((e,kp,des))
            else:self.templates[e['role']]=im

    def template(self,im,key,box,minimum=.985):
        region=crop(im,box);hit=score_template(region,self.templates[key],(1.,));hit['value']=None
        if hit['box']:
            x,y,w,h=hit['box'];patch=crop(region,[x,y,w,h])
            hit['color_error']=float(np.mean(np.abs(patch.astype('float32')-self.templates[key].astype('float32'))))
            hit['box']=[box[0]+x,box[1]+y,w,h]
            if hit['score']>=minimum and hit['color_error']<=12:hit['value']=True
        return hit

    def analyze(self,path):
        start=time.perf_counter();raw=read_image(path);h,w=raw.shape[:2]
        if abs(w/h-16/9)>.012:raise ValueError('team_full_16x9_required')
        im=cv2.resize(raw,(1280,720),interpolation=cv2.INTER_AREA)
        page=self.template(im,'page',[935,0,335,90]);button=self.template(im,'start',[1085,630,180,80])
        result=dict(version=VERSION,frame_sha256=sha(path),source_path=str(Path(path).resolve()),resolution=[w,h],
            assets_sha256=self.assets_sha256,scene='team_confirmation' if page['value'] and button['value'] else None,
            page=page,start_control=button,slots=[],mystic_code=dict(id=None,level=None,reason='icon_only_level_hidden'),
            master_control=self.template(im,'master_control',[5,642,177,67]),
            ap_current=None,ap_cost=None,ap_reason='not_visible_TOTAL_COST_is_not_AP',
            selected_support=None,accepted=False,device_dispatch=False,independent_test_battles=0)
        if result['scene'] is None:return result
        for slot in range(1,7):
            box=[35+201*(slot-1),180,175,250];roi=crop(im,box)
            kp,des=self.sift.detectAndCompute(cv2.cvtColor(roi,cv2.COLOR_BGR2GRAY),None);scores={}
            if des is not None:
                for entry,rkp,rd in self.refs:
                    pairs=self.matcher.knnMatch(rd,des,k=2)
                    good=[a for a,b in pairs if a.distance<.7*b.distance];count=0
                    if len(good)>=4:
                        _,mask=cv2.findHomography(np.float32([rkp[a.queryIdx].pt for a in good]),np.float32([kp[a.trainIdx].pt for a in good]),cv2.RANSAC,3)
                        count=int(mask.sum()) if mask is not None else 0
                    identity=entry['atlas_id']
                    if count>scores.get(identity,{}).get('inliers',-1):scores[identity]=dict(atlas_id=identity,inliers=count,reference=entry['file'])
            ranked=sorted(scores.values(),key=lambda s:s['inliers'],reverse=True)
            identity=None;method='unresolved_Atlas_face';reference=None
            if len(ranked)>1 and ranked[0]['inliers']>=12 and ranked[0]['inliers']-ranked[1]['inliers']>=8:
                identity=ranked[0]['atlas_id'];reference=ranked[0]['reference'];method='Atlas_face_SIFT_RANSAC'
            kazura=self.template(im,'kazura_face',box)
            if kazura['value'] and identity in (None,1001800):
                identity=1001800;method='manual_native_face_calibration_crosschecked_Atlas';reference='kazura_face.png'
            support=self.template(im,'support_mark',[max(0,box[0]-7),160,230,65])
            result['slots'].append(dict(slot=slot,atlas_id=identity,roi=box,method=method,reference=reference,
                scores=ranked[:3],support=True if support['value'] else None,support_evidence=support,
                confidence=None,accepted=False))
        result['algorithm_ms']=(time.perf_counter()-start)*1000
        return result

def bind_observed_party(report,plan):
    """Map observed IDs to logical member IDs; never replace observed slots."""
    party=[];conflicts=[];members=plan['party']
    rows=report['slots']
    if len(members)==3:rows=[r for r in rows if r['slot'] in (1,2,3)]
    if len(rows)!=len(members):return dict(party=None,conflicts=[],reason='observed_declared_party_incomplete')
    for row in rows:
        matches=[m for m in members if (m.get('data_ref') or {}).get('svt_id')==row['atlas_id']]
        if len(matches)!=1:return dict(party=None,conflicts=[],reason='unknown_or_duplicate_identity')
        m=matches[0];party.append(dict(party_member_id=m['party_member_id'],svt_id=row['atlas_id'],slot=row['slot']))
        if row['slot']!=m['initial_slot']:conflicts.append(dict(member=m['party_member_id'],observed=row['slot'],expected=m['initial_slot']))
    if len({m['party_member_id'] for m in party})!=len(members):return dict(party=None,conflicts=[],reason='duplicate_identity')
    return dict(party=party,conflicts=conflicts,reason='actual_observed_slots_retained')

def selection_continuity(report,entry):
    pending=entry.state.get('pending') or {};chosen=entry.state.get('last_support') or {}
    unknown=dict(selected_support=None,status='unknown',reason='selected_action_or_unique_support_poststate_missing')
    rows=[r for r in report['slots'] if r['support'] is True]
    wanted=chosen.get('values',{}).get('servant_id')
    if (pending.get('kind')!='select_support' or pending.get('dispatch_state')!='awaiting_effect' or
        chosen.get('row_id')!=pending.get('target',{}).get('row_id') or not chosen.get('candidate_id') or
        type(wanted)is not int or len(rows)!=1 or rows[0]['atlas_id']!=wanted):return unknown
    path=entry.directory/'events.jsonl'
    if not path.is_file() or path.stat().st_size>8*1024*1024:return unknown
    events=[json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s]
    receipts=[e for e in events if e.get('event')=='dispatch_returned_effect_unverified' and e.get('action_id')==pending['action_id']
        and e.get('receipt',{}).get('actual_device_dispatch') is True]
    intents=[e for e in events if e.get('event')=='dispatch_intent' and e.get('action',{}).get('action_id')==pending['action_id']]
    if len(receipts)!=1 or len(intents)!=1:return unknown
    # Correlated role/variant proof only; no prior NP/CE/skills copied as pixels.
    selected=dict(candidate_id=chosen['candidate_id'],row_id=chosen['row_id'],selectable=True,
        values=dict(servant_id=rows[0]['atlas_id'],class_name=rows[0].get('class_name')),id_namespaces=dict(servant_id='atlas_svt_id'),
        field_evidence_ids=dict(servant_id=report['frame_sha256'],class_name=report['frame_sha256']))
    return dict(status='candidate',selected_support=selected,action_id=pending['action_id'],
        team_slot=rows[0]['slot'],events_sha256=sha(path),same_friend_name_proven=None,
        reason='unique_observed_SUPPORT_identity_and_single_recorded_select_receipt',accepted=False)

def project_owned_team(runtime,frame,reader,*,expected_code_sha256,expected_assets_sha256):
    from native_observation import binding_from_state
    with runtime.session.mutex:
        runtime.validate_frame(frame);state=runtime._check()
        if runtime.mode!='production':raise ValueError('team_owned_production_or_original_reconciliation_required')
        if type(reader) is not TeamNavigation03:raise ValueError('fixed_team_reader_required')
        if sha(__file__)!=expected_code_sha256 or reader.assets_sha256!=expected_assets_sha256:raise ValueError('team_fixed_version_required')
        if frame['source'] not in ('mumu_adb_original','mumu_adb_raw_lossless_png'):raise ValueError('team_real_owned_frame_required')
        report=reader.analyze(frame['original_path']);runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['scene']!='team_confirmation':raise ValueError('team_current_page_required')
        report['source_representation']={k:deepcopy(frame.get(k)) for k in ('source','capture_encoding','png_hash_domain','capture_provenance')}
        entry=getattr(runtime,'entry_session',None)
        if entry is None:raise ValueError('original_pending_entry_required')
        if entry.state['context']['quest_attempt_id']!=runtime.task_binding['quest_attempt_id']:raise ValueError('team_attempt_changed')
        if entry.state['context']['run_id']!=runtime.task_binding['session_id']:raise ValueError('team_task_changed')
        pending=entry.state.get('pending') or {}
        if frame['capture_started']['now_ms']<=pending.get('dispatch_ms',float('inf')):raise ValueError('team_poststate_precedes_dispatch')
        previous_path=entry.directory.parent/'owner01'/(pending['frame_id']+'.json')
        if not previous_path.is_file():raise ValueError('team_selection_source_receipt_missing')
        previous=json.loads(previous_path.read_text(encoding='utf-8'))
        for key in ('host_id','boot_id','domain_id','source','unit'):
            if previous['capture_started'][key]!=frame['capture_started'][key]:raise ValueError('team_lineage_clock_changed')
        old_binding=deepcopy(previous['binding']);new_binding=deepcopy(frame['binding'])
        # MuMu launch_time is elapsed runtime telemetry, not instance identity.
        # Keep all boot/PID/display/instance identity fields and both originals.
        for binding in (old_binding,new_binding):binding.get('instance_info',{}).pop('launch_time',None)
        if old_binding!=new_binding:raise ValueError('team_lineage_device_changed')
        bound=bind_observed_party(report,state['handoff']['plan']);continuity=selection_continuity(report,entry)
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,resolution=frame['resolution'],scene='team_confirmation',region='JP',
            quest_identity=None,party=bound['party'],party_conflicts=bound['conflicts'],
            selected_support=continuity['selected_support'],mystic_code=None,ap_current=None,ap_cost=None,
            controls=[],production_accepted=False,team_report=report,selection_continuity=continuity)
        if continuity['selected_support'] is not None:
            x,y,w,h=report['start_control']['box'];scale=frame['resolution'][0]/1280
            value['controls'].append(dict(role='enter_quest',frame_id=frame['frame_id'],
                binding=dict(quest_identity=entry.state['contract']['settings']['quest_identity'],
                    candidate_id=continuity['selected_support']['candidate_id']),
                evidence_id=report['frame_sha256'],enabled=True,
                rect=[round(x*scale),round(y*scale),round((x+w)*scale),round((y+h)*scale)]))
        # Unknown AP/costume and any real formation conflict are intentionally
        # left for the original C validator. No enter button is dispatched here.
        runtime.validate_frame(frame);runtime._pin_native(value)
        return value

if __name__=='__main__':
    import argparse
    from types import SimpleNamespace
    parser=argparse.ArgumentParser(description='Existing team image offline replay only')
    parser.add_argument('--image',required=True);parser.add_argument('--entry-dir',required=True)
    parser.add_argument('--output',required=True);args=parser.parse_args()
    out=Path(args.output);out.mkdir(parents=True,exist_ok=False);entrydir=Path(args.entry_dir)
    entry=SimpleNamespace(directory=entrydir,state=json.loads((entrydir/'state.json').read_text(encoding='utf-8')))
    reader=TeamNavigation03();report=reader.analyze(args.image)
    result=dict(report=report,bound=bind_observed_party(report,entry.state['plan']),
        selection_continuity=selection_continuity(report,entry),current_execution_evidence=False)
    (out/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(scene=report['scene'],slots=[s['atlas_id'] for s in report['slots']],
        conflicts=result['bound']['conflicts'],algorithm_ms=report.get('algorithm_ms'))))
