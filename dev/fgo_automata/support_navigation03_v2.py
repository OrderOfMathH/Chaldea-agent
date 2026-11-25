"""Bounded JP support pixel reader. No device, capture, input or caller fields.

Manual same-source name calibration is development evidence, not independent
accuracy. Only the original owner may pin the supervised navigation projection.
"""
from copy import deepcopy
import hashlib,json
from pathlib import Path
import cv2
import numpy as np
from support_vision import crop,score_template,read_image,SupportVision
from support_policy import digest

APP=Path(__file__).resolve().parent
VERSION='support-navigation03-2'
ASSETS=APP/'recognition/support_navigation03/releases/v2'
PINNED_DEPENDENCIES={'support_vision.py': '93cb0a4a8b9ad2253b362aacbd4f6acababc23c61327591a06ae3654ff0b45f4', 'support_mash_cv.py': 'cd3ea0090c2f5da5f1188ab906e539434c57d967b6592b0b56233c09fa7f7748'}

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

class SupportNavigation03:
    def __init__(self):
        for name, expected in PINNED_DEPENDENCIES.items():
            if sha(APP/name)!=expected:raise ValueError("frozen_navigation_dependency_changed:"+name)
        self.assets_sha256=sha(ASSETS/'manifest.json')
        self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        self.refs={}
        for k,e in self.meta['entries'].items():
            p=ASSETS/(k+'.png')
            if sha(p)!=e['sha256']:raise ValueError('support_navigation_asset_changed')
            self.refs[k]=read_image(p)
        if self.meta['atlas']['id']!=205400 or self.meta['atlas']['className']!='archer':raise ValueError('name_mapping_changed')
        self.reader=SupportVision()

    def hit(self,image,key,box):
        region=crop(image,box);hit=score_template(region,self.refs[key],(1.,))
        hit['present']=False;hit['color_error']=None
        if hit['box'] and hit['score']>=.975:
            matched=crop(region,hit['box'])
            error=float(np.mean(np.abs(matched.astype('float32')-self.refs[key].astype('float32'))))
            hit.update(color_error=error,present=error<=12)
        if hit['box']:
            x,y,w,h=hit['box'];hit['box']=[x+box[0],y+box[1],w,h]
        return hit

    def analyze(self,path,plan,*,list_generation=None,support_snapshot=None):
        report=self.reader.analyze(path,plan,list_generation=list_generation,captured_ms=0,support_snapshot=support_snapshot)
        report['captured_ms']=None
        im=cv2.resize(read_image(path),(1280,720),interpolation=cv2.INTER_AREA)
        refresh=self.hit(im,'refresh',[875,90,110,85])
        # Supported full JP layout: inspect the visible white scrollbar thumb,
        # not list contents or a missing servant. Coordinates are canonical.
        bar=crop(im,[1230,173,40,534]);hsv=cv2.cvtColor(bar,cv2.COLOR_BGR2HSV)
        mask=((hsv[:,:,1]<65)&(hsv[:,:,2]>205)).astype('uint8')
        _,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
        thumbs=[list(map(int,s[:4])) for s in stats[1:] if 12<=s[2]<=38 and 28<=s[3]<=160 and s[4]>500]
        scroll=dict(status='unknown',thumb=None,at_bottom=None,gesture=None,reason='visible_scrollbar_thumb_not_unique')
        if len(thumbs)==1:
            x,y,w,h=thumbs[0];bottom=y+h+173
            scroll.update(status='candidate',thumb=[x+1230,y+173,w,h],at_bottom=bottom>=700,
                reason='white_thumb_in_calibrated_JP_track_not_target_absence')
            if bottom<700:scroll['gesture']=dict(start=[1000,600],end=[1000,330],duration_ms=300)
        report['navigation03']=dict(version=VERSION,assets_sha256=self.assets_sha256,
            refresh=refresh,scroll=scroll,source_calibration_only=True,independent_test_battles=0,
            team_confirmation=dict(status='unsupported',reason='same_candidate_team_poststate_not_calibrated'),
            ap_recovery=dict(status='unsupported',reason='AP_apple_inventory_confirm_poststate_frames_missing',
                allowed_types=['gold','silver','bronze','copper'],forbidden_types=['rainbow','quartz'],
                ap_current=None,ap_max=None,ap_cost=None,inventory=None,selected_type=None,
                selected_count=None,confirmation=None,post_ap=None,post_inventory=None))
        for row in report['support_rows']:
            y=row['box'][1]+20
            hit=self.hit(im,'tiamat_name',[345,y+38,290,105]);row['diagnostics']['servant_id']=hit
            archer=max((self.hit(im,k,[40,y-20,60,55]) for k in ('archer','archer_grand')),key=lambda h:(h['present'],h['score']))
            row['diagnostics']['class_name']=archer
            identity=hit['present'] and archer['present']
            if identity:
                box=hit['box'];eid=digest(dict(frame=report['frame_sha256'],row=row['row_id'],box=box,asset=self.assets_sha256))
                report['evidence'][eid]=dict(frame_id=report['frame_id'],list_generation=list_generation,
                    row_id=row['row_id'],field='servant_id',value=205400,box=box,score=hit['score'],
                    method='manually_calibrated_full_JP_name_Atlas205400',assets_sha256=self.assets_sha256)
                row['values']['servant_id']=205400;row['field_evidence_ids']['servant_id']=eid
                cid=digest(dict(parent=eid,field='class_name',box=archer['box']))
                report['evidence'][cid]=dict(frame_id=report['frame_id'],list_generation=list_generation,
                    row_id=row['row_id'],field='class_name',value='archer',box=archer['box'],score=archer['score'],
                    method='same_row_Archer_glyph',assets_sha256=self.assets_sha256)
                report['evidence'][eid]['required_class_evidence_id']=cid
                row['values']['class_name']='archer';row['field_evidence_ids']['class_name']=cid
            # This is a physical screen occurrence, not a stable friend identity.
            row['candidate_id']=digest(dict(frame=report['frame_sha256'],generation=list_generation,row=row['row_id'])) if list_generation else None
            row['selectable']=True if identity and refresh['present'] and list_generation else None
            row['selection_rect']=[250,y+70,500,60] if row['selectable'] else None
        return report

def project_owned_support(runtime,frame,*,expected_code_sha256,expected_assets_sha256):
    """Only servant-only supervised trial. Does not accept caller visual fields.

    Pinning is a bounded 01 navigation observation, not global model acceptance.
    Caller must pin both hashes in its runtime integration, not derive them from
    an untrusted packet. No archived frame or diagnostic generation is accepted.
    """
    from execution_entry import vision_generation
    from execution_trial import check
    from support_debug_scope import effective
    from native_observation import binding_from_state
    with runtime.session.mutex:
        runtime.validate_frame(frame);state=runtime._check();check(runtime)
        if runtime.mode!='production' or frame['source'] not in ('mumu_adb_original','mumu_adb_raw_lossless_png'):
            raise ValueError('current_real_owned_navigation_required')
        if expected_code_sha256!=sha(__file__):raise ValueError('navigation_code_pin_mismatch')
        reader=SupportNavigation03()
        if expected_assets_sha256!=reader.assets_sha256:raise ValueError('navigation_asset_pin_mismatch')
        if not state.get('temporary_support_policy'):raise ValueError('explicit_temporary_support_declaration_required')
        policy=effective(runtime)
        if any(v['mode']!='any' for k,v in policy['conditions'].items() if k!='servant_id') or policy['conditions']['servant_id']!={'mode':'eq','value':205400}:
            raise ValueError('only_servant_205400_trial_supported')
        declaration=state.get('player_entry_declaration',{}).get('declaration',{})
        if declaration.get('entry_mode')!='player_selected_initial':raise ValueError('player_selected_entry_declaration_required')
        generation=vision_generation(runtime)
        report=reader.analyze(frame['original_path'],state['handoff']['plan'],list_generation=generation,support_snapshot=policy)
        if report['frame_sha256']!=frame['sha256']:raise ValueError('navigation_original_frame_hash_mismatch')
        report['source_representation']={k:deepcopy(frame.get(k)) for k in ('source','png_hash_domain','capture_encoding','capture_provenance')}
        runtime.validate_frame(frame)
        if generation!=vision_generation(runtime):raise ValueError('entry_generation_changed')
        if report['scene']!='support_list' or not report['navigation03']['refresh']['present']:raise ValueError('support_navigation_page_or_overlay_unknown')
        # Frozen route alias follows execution_entry.navigation_frame. It is
        # a player-selected route declaration, never OCR quest-name truth.
        quest=state['handoff']['plan']['quest_reentry']['quest_identity'];fid=frame['frame_id'];scale=frame['resolution'][0]/1280
        def rect(box):
            x,y,w,h=box
            return [round(x*scale),round(y*scale),round((x+w)*scale),round((y+h)*scale)]
        rows=deepcopy(report['support_rows']);controls=[]
        for r in rows:
            if r['selectable'] is True:
                controls.append(dict(role='select_support',binding=dict(quest_identity=quest,list_generation=generation,
                    row_id=r['row_id'],candidate_id=r['candidate_id']),frame_id=fid,
                    evidence_id=r['field_evidence_ids']['servant_id'],enabled=True,rect=rect(r['selection_rect'])))
        if generation:
            controls.append(dict(role='refresh_support',binding=dict(quest_identity=quest,list_generation=generation),
                frame_id=fid,evidence_id=digest(report['navigation03']['refresh']),enabled=True,rect=rect(report['navigation03']['refresh']['box'])))
            gesture=report['navigation03']['scroll']['gesture']
            if gesture:
                controls.append(dict(role='support_scroll',binding=dict(quest_identity=quest,list_generation=generation),
                    frame_id=fid,evidence_id=digest(report['navigation03']['scroll']),enabled=True,
                    rect=rect([980,580,40,40]),gesture=dict(start=[round(v*scale) for v in gesture['start']],
                        end=[round(v*scale) for v in gesture['end']],duration_ms=gesture['duration_ms'])))
        clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
        value=dict(schema_version='automata-native-observation-2',frame_id=fid,owned_frame=deepcopy(frame),
            binding=binding_from_state(state),clock=clock,scene='support_list',region='JP',resolution=deepcopy(frame['resolution']),
            quest_identity=quest,quest_identity_visually_verified=False,list_generation=generation,
            quest_identity_source=dict(kind='player_selected_initial_entry',visual_verified=False,
                declaration_sha256=state['player_entry_declaration'].get('sha256')),
            support_rows=rows if generation else [],controls=controls,
            support_scroll_available=bool(generation and report['navigation03']['scroll']['gesture']),
            field_evidence=dict(scene=fid,support_rows=fid),source='supervised_navigation03',
            production_accepted=False,algorithm_report=report)
        value['support_search']=dict(status='bounded_navigation_proposal' if generation and not any(r['selectable'] is True for r in rows) else 'not_needed_or_no_generation',
            proposed_role=('support_scroll' if value['support_scroll_available'] else 'refresh_support') if generation and not any(r['selectable'] is True for r in rows) else None,
            reliable_target_absence=None,requires_original_trial_budget=True,
            reason='no_confirmed_target_in_current_supported_rows_not_complete_list_absence',
            refresh_enabled_pixel_candidate=True,refresh_confirmation='unsupported_no_current_frame',
            refresh_complete=None,scroll=deepcopy(report['navigation03']['scroll']))
        runtime.validate_frame(frame);runtime._pin_native(value)
        return value

if __name__=='__main__':
    import argparse,time
    parser=argparse.ArgumentParser(description='Offline support-name replay; no device IO')
    parser.add_argument('--image',required=True);parser.add_argument('--plan',required=True)
    parser.add_argument('--output',required=True);parser.add_argument('--servant-only',action='store_true')
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    plan=json.loads(Path(args.plan).read_text(encoding='utf-8'))
    from support_debug_scope import snapshot
    reader=SupportNavigation03();start=time.perf_counter()
    result=reader.analyze(args.image,plan,list_generation='offline-replay-no-runtime',
        support_snapshot=snapshot(plan) if args.servant_only else None)
    result['offline_pipeline_ms']=(time.perf_counter()-start)*1000
    result['current_execution_evidence']=False
    result['device_capture_to_consume_ms']=None
    (out/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(scene=result['scene'],rows=len(result['support_rows']),
        target_candidates=sum(r['values'].get('servant_id')==205400 for r in result['support_rows']),
        algorithm_ms=result['offline_pipeline_ms'])))
