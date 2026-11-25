"""Alice T1 pixel candidates; consumes files / the ORIGINAL owner's publication.

No capture, input, network, clock creation, manual-label replay or acceptance.
This profile has its own assets and does not read BBC installation paths.
Native v2 and 06 envelopes are projections, NEVER verified observations.
"""
from copy import deepcopy
from io import BytesIO
import hashlib
import json
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image
from vision03_candidates import CandidateFrame, damage_candidates
from vision03_skill import SkillPageReader, white_mask, trim
from support_vision import SupportVision, score_template, crop, read_image
from support_policy import freeze_support, match_support_requirements
from fast_cards import FastCardDetector
from damage_trial import AttackBanner
from break_detector import BreakTemplateDetector

APP = Path(__file__).resolve().parent
VERSION = 'alice-t1-vision03-2'
PROFILE = 'alice-t1-jp-16x9-v1'
SCOPE = ('session_id','quest_attempt_id','identity_generation','party_generation',
         'card_generation','collector_generation','event_id','operation_id')
REQUIRED_SUPPORT = dict(servant_id=205400, class_name='archer', np_level=5,
    skill1=10, skill2=10, skill3=10, craft_essence_id=9402100, mlb=True)


def sha(data): return hashlib.sha256(data).hexdigest()


def leaf(value=None, reason='not_observed', *, support='supported', roi=None, raw_score=None):
    return dict(status='candidate' if value is not None else 'unknown', value=value,
        support=support, reason=reason, roi=roi, raw_score=raw_score, confidence=None,
        accepted=False)


class Assets:
    def __init__(self, folder=None):
        self.folder=Path(folder or APP/'recognition/alice_t1_v3').resolve()
        raw=(self.folder/'manifest.json').read_bytes();self.sha256=sha(raw)
        self.manifest=json.loads(raw); self.refs={}
        if self.manifest['schema_version']!='alice-t1-visual-assets-1':raise ValueError('wrong_asset_schema')
        for e in self.manifest['entries']:
            p=(self.folder/e['file']).resolve()
            if self.folder not in p.parents or sha(p.read_bytes())!=e['sha256']:raise ValueError('asset_hash_or_path_changed')
            if p.suffix.lower()=='.png':self.refs.setdefault(e['role'],[]).append((e,np.array(Image.open(p).convert('RGB'))))

    def one(self,key):
        refs=self.refs.get(key,[])
        if len(refs)!=1:raise ValueError('unique_reference_required:'+key)
        return refs[0][1]

    def match(self, rgb, role, box, minimum=.90, scales=(1.,)):
        region=crop(cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR),box)
        hits=[]
        for e,ref in self.refs.get(role,[]):
            h=score_template(region,cv2.cvtColor(ref,cv2.COLOR_RGB2BGR),scales)
            if h['box']:
                x,y,w,z=h['box'];h['box']=[x+box[0],y+box[1],w,z]
            hits.append(dict(h,ref=e))
        hits.sort(key=lambda x:x['score'],reverse=True)
        best=hits[0] if hits else dict(score=None,box=None,ref=None)
        return dict(best,present=True if best['score'] is not None and best['score']>=minimum else None,
            support='supported' if hits else 'unsupported',threshold=minimum)


class IndependentSkillReader(SkillPageReader):
    """Reuses the old predictor unchanged, injecting ONLY sealed T1 assets."""
    def __init__(self,assets):
        self.templates={k:assets.one(k) for k in ('attack','back','cooldown','menu','battle_label','turn_label','turn_unit')}
        self.assets=deepcopy(assets.manifest['entries']);self.template_sha256=assets.sha256
        self.digits={}
        for e in assets.manifest['entries']:
            k=e['role']
            if k.startswith('glyph'):
                rgb=assets.one(k);binary=white_mask(rgb)
                _,labels,stats,_=cv2.connectedComponentsWithStats(binary,8)
                candidates=[(int(s[4]),i) for i,s in enumerate(stats[1:],1) if s[3]>=12]
                if candidates:
                    _,idx=max(candidates);self.digits[int(k[5:])]=trim((labels==idx).astype('uint8'))
        self.manifest=dict(supported_glyphs=sorted(self.digits),unsupported_glyphs=sorted(set(range(10))-set(self.digits)))


def support_fields(report,support_snapshot=None):
    """One frame + one row only. Never merges append/main or previous pages."""
    if support_snapshot is not None:
        from support_policy import validate_snapshot
        validate_snapshot(support_snapshot)
        if report.get('policy_sha256')!=support_snapshot['sha256']:
            raise ValueError('support_report_effective_policy_mismatch')
    rules=(support_snapshot['conditions'] if support_snapshot is not None else
        {k:dict(mode='eq',value=v) for k,v in REQUIRED_SUPPORT.items()})
    required={k:v for k,v in rules.items() if v['mode']!='any'}
    rows=[]
    for r in report.get('support_rows',[]):
        fields={}
        for key in rules:
            eid=r.get('field_evidence_ids',{}).get(key);ev=report.get('evidence',{}).get(eid,{})
            box=ev.get('box');rb=r.get('box',[])
            inside=(box and len(rb)==4 and box[0]>=rb[0] and box[1]>=rb[1] and
                    box[0]+box[2]<=rb[0]+rb[2] and box[1]+box[3]<=rb[1]+rb[3])
            complete=(len(rb)==4 and rb[0]>=0 and rb[1]>=0 and rb[2]>0 and rb[3]>0 and rb[0]+rb[2]<=1280 and rb[1]+rb[3]<=720)
            bound=bool(complete and inside and ev.get('row_id')==r['row_id'] and ev.get('field')==key and
                ev.get('frame_id')==report.get('frame_id') and ev.get('list_generation')==report.get('list_generation') and
                ev.get('value')==r.get('values',{}).get(key) and not r.get('diagnostics',{}).get(key,{}).get('conflict'))
            if key.startswith('skill') and r.get('skill_panel')!='owned':bound=False
            value=ev.get('value') if bound else None
            reason='same_frame_same_row_pixel_candidate' if value is not None else 'hidden_unbound_or_conflicting_field'
            support='supported'
            if key in ('servant_id','class_name','craft_essence_id') and value is None:
                support='unsupported';reason='T1_rendered_identity_class_or_CE_reference_missing'
            fields[key]=leaf(value,reason,support=support,roi=box,raw_score=ev.get('score'))
            fields[key]['evidence_id']=eid if value is not None else None
        mismatches=[k for k,rule in required.items() if fields[k]['value'] is not None and
            ((rule['mode']=='eq' and (type(fields[k]['value']) is not type(rule['value']) or
                fields[k]['value']!=rule['value'])) or
             (rule['mode']=='min' and fields[k]['value']<rule['value']))]
        unknown=[k for k in required if fields[k]['value'] is None]
        if support_snapshot is not None and support_snapshot.get('ce_slot'):
            from support_policy import match_support_requirements
            # The original same-row/frame/field/ROI checks above apply to each
            # actual slot first. The matcher then pairs ID and MLB in one slot.
            matched=match_support_requirements(support_snapshot,dict(row_id=r['row_id'],
                values={k:f['value'] for k,f in fields.items() if f['value'] is not None},
                field_evidence_ids={k:f['evidence_id'] for k,f in fields.items() if f['value'] is not None},
                id_namespaces=r.get('id_namespaces',{})))
            mismatches=matched['mismatched_fields'];unknown=matched['unknown_fields']
        rows.append(dict(row_id=r['row_id'],candidate_id=None,list_generation=report['list_generation'],
            frame_sha256=report['frame_sha256'],panel=r.get('skill_panel'),fields=fields,
            requirement_result='fail' if mismatches else 'unknown' if unknown else 'pass',
            mismatches=mismatches,unknown=unknown,selectable=None,accepted=False))
    return rows


class AliceT1Vision:
    def __init__(self,assets=None,damage=False):
        self.assets=Assets(assets);self.skill=IndependentSkillReader(self.assets)
        self.support=SupportVision();self.banner=AttackBanner(self.assets.folder/'banner')
        self.breaker=BreakTemplateDetector();self.detector=None
        # Face names here are APPEARANCE IDs, not plan/member/runtime identities.
        self.cards=FastCardDetector(assets=self.assets.folder,
            bindings=[dict(party_member_id='appearance-'+str(x),asset_id=str(x)) for x in (505500,1001800,1102200)],workers=1)
        if damage:
            from yolo_detector import LocalYoloDetector
            model=APP/'vision_models/damage-trial-20261021-v4/weights/best.pt'
            meta=json.loads(model.with_suffix('.manifest.json').read_text(encoding='utf-8'))
            self.detector=LocalYoloDetector(model,meta,confidence=.80,device='cpu')

    def warm_damage_detector(self):
        if self.detector is None:
            raise ValueError('strict_damage_reader_not_enabled')
        # Prepare the original local inference backend before any live frame.
        self.detector.predict(Image.new('RGB',(1280,720)))

    def close(self):self.cards.close()

    def analyze(self,path,context=None,*,profile=PROFILE,viewport=None,list_generation=None,source=None,frame_id=None,support_snapshot=None):
        context=deepcopy(context or {});p=CandidateFrame(path,context,frame_id=frame_id)
        packet=p.packet;data=Path(path).read_bytes()
        source=deepcopy(source or dict(kind='archived_image',time_source='unavailable',family=None))
        packet['profile']=dict(id=profile,region='JP',semantic_validation='pending_T1_current_layout',
            template_manifest_sha256=self.assets.sha256,live_calibration=None)
        packet['source']=source;packet['models'][VERSION]=dict(version=VERSION,code_sha256=sha(Path(__file__).read_bytes()),
            assets_sha256=self.assets.sha256)
        packet['diagnostics']['t1']=d=dict(schema_version=VERSION,fields={},identity_scope=deepcopy(context),
            source_annotations_read_as_predictions=False,clock=None,device_dispatch=False,accepted=False)
        if profile!=PROFILE:
            d.update(support='unsupported',reason='unsupported_T1_profile');return packet
        with Image.open(BytesIO(data)) as im:
            packet['source']['file_format']=im.format
            packet['source']['hash_domain']='original_file_bytes_sha256'
            w,h=im.size;viewport=list(viewport or [0,0,w,h])
            if (len(viewport)!=4 or any(type(v)is not int for v in viewport) or
                not 0<=viewport[0]<viewport[2]<=w or not 0<=viewport[1]<viewport[3]<=h):raise ValueError('invalid_viewport')
            view=im.convert('RGB').crop(viewport)
            if abs(view.width/view.height-16/9)>.012 or view.width<640:
                d.update(support='unsupported',reason='full_16x9_viewport_required');return packet
            rgb=np.array(view.resize((1280,720),Image.Resampling.LANCZOS))
        d['geometry']=dict(viewport_xyxy=viewport,canonical_size=[1280,720],original_size=[w,h])
        start=time.perf_counter()
        sr=self.skill.predict_path(path,viewport=viewport,frame_id=packet['frame']['frame_id'])
        d['skill_page']=sr
        def observed(key,value,known,method):
            ev=p.evidence(key,method,self.assets.sha256)
            packet['fields'][key]=dict(status='candidate' if known else 'unknown',value=value if known else None,
                evidence=[ev] if known else [],verified_by=None)
        observed('scene',{'battle_skill_page':'battle_attack_marker','command_cards':'battle_cards'}.get(sr['scene']),sr['scene'] is not None,'T1_scene_markers')
        observed('battle_context',dict(wave=sr['wave'],turn=sr['turn']),sr['wave'] is not None or sr['turn'] is not None,'T1_native_HUD_glyphs')
        d['fields']['scene']=leaf(sr['scene'],'pixel_marker_competition',roi=[0,0,1280,720])
        d['fields']['wave']=leaf(sr['wave'],sr['diagnostics']['wave']['reason'],roi=[875,0,71,46])
        d['fields']['turn']=leaf(sr['turn'],sr['diagnostics']['turn']['reason'],roi=[875,75,160,40])
        # Positive name candidates only; no expected party is passed to this API.
        fronts=[]
        for slot in range(1,4):
            box=[(slot-1)*318,675,318,45];hit=self.assets.match(rgb,'ally_name',box,.92,(.95,1.,1.05))
            fronts.append(dict(front_slot=slot,appearance_atlas_id=(hit['ref'] or {}).get('atlas_id') if hit['present'] else None,
                runtime_member_id=None,hit=hit,identity_generation=context.get('identity_generation')))
        duplicates={r['appearance_atlas_id'] for r in fronts if r['appearance_atlas_id'] and
                    sum(v['appearance_atlas_id']==r['appearance_atlas_id'] for v in fronts)>1}
        for r in fronts:
            if r['appearance_atlas_id'] in duplicates:r.update(appearance_atlas_id=None,reason='same_name_ambiguous')
        d['front_appearances']=fronts
        for key in ('party_slots','skill_targets','target_dialog','swap_1_6_identity','unique_boss','boss_hp','bar_phase'):
            d['fields'][key]=leaf(reason='current_T1_identity_layout_or_boundary_calibration_missing',support='unsupported')
        d['physical_skills']=deepcopy(sr['skills'])
        # Count is complete HUD text candidate; one panel/miss NEVER defaults count=1 or left1.
        count=self.assets.match(rgb,'enemy_count',[850,35,210,35],.92,(.95,1.,1.05))
        d['enemy_count_text']=count
        d['fields']['enemy_count']=leaf(1 if count['present'] else None,'complete_count_text_template_candidate',roi=count['box'],raw_score=count['score'])
        d['fields']['boss_binding']=leaf(reason='count_candidate_is_not_complete_entity_and_Boss_binding',support='unsupported')
        card=self.cards.predict(view);card['frame_sha256']=packet['frame']['sha256'];d['five_cards']=card
        instances=[]
        for c in card['cards']:
            # Screen occurrences are unique, but are NOT persistent physical cards after SL.
            token=sha(json.dumps([packet['frame']['sha256'],context.get('card_generation'),c['slot']]).encode())
            instances.append(dict(slot=c['slot'],screen_instance_id=token,entity_id=None,
                appearance_owner=c['owner'],color=c['color'],selectable=None,
                original_xyxy=map_box(c['xyxy'],view.size,viewport),card_generation=context.get('card_generation'),
                owner_scores=c['owner_scores'],color_scores=c['color_scores']))
        d['screen_card_instances']=instances
        if len(instances)==5:
            observed('cards',[dict(slot=c['slot'],owner=None,color=c['color'],selectable=None) for c in instances],True,'T1_five_card_color_and_appearance')
            if sr['scene'] in (None,'command_cards'):
                observed('scene','battle_cards',True,'T1_fast_card_page_marker')
                d['fields']['scene']=leaf('command_cards','fast_card_page_marker',roi=[1090,645,190,75],raw_score=card.get('page_score'))
            else:
                observed('scene',None,False,'conflicting_scene_markers')
                d['fields']['scene']=leaf(reason='conflicting_skill_and_card_scene_markers',roi=[0,0,1280,720])
        d['support_route']=dict(status='unknown',reason='support_full_frame_required',
            list_generation=list_generation,execution_eligible=False)
        if viewport==[0,0,w,h]:
            # Explicit zero suppresses the historical API's wall clock fallback;
            # remove it before output. An archived frame NEVER receives now().
            plan=json.loads((APP/'plans/alice-max-t1-independent-test-20261029.json').read_text(encoding='utf-8'))
            report=self.support.analyze(path,plan,context=context,list_generation=list_generation,captured_ms=0,
                support_snapshot=support_snapshot)
            report['captured_ms']=None;d['support']=report;d['support_fields']=support_fields(report,support_snapshot)
            d['support_route'].update(status='candidate',reason='entry_list_generation_missing' if list_generation is None else 'list_generation_supplied_candidate_only')
            if report['scene']=='support_list':
                if list_generation is not None:
                    p.support(report,list_generation,sha((self.support.assets/'manifest.json').read_bytes()))
                observed('scene','support_list',True,'T1_support_page_marker')
                d['fields']['scene']=leaf('support_list','support_page_marker',roi=[0,75,90,110],raw_score=report['scene_score'])
        banner=self.banner.predict(rgb);d['attack_banner']=banner
        br=self.breaker.predict(Image.fromarray(rgb));d['break']=br
        word_start=time.perf_counter()
        word=self.assets.match(rgb,'critical_word',[100,140,1050,410],.87,(.75,.85,1.,1.15,1.3))
        word_ms=(time.perf_counter()-word_start)*1000
        damage=dict(actual_critical_candidate=None,reason='v4_inference_not_requested',positive=[],negative=[],rejected=[])
        raw=None;v4_ms=None
        if self.detector:
            model_start=time.perf_counter()
            raw=self.detector.predict(Image.fromarray(rgb));damage=damage_candidates(rgb,raw,banner)
            v4_ms=(time.perf_counter()-model_start)*1000
        # CRITICAL glyph SHAPE plus v4 popup box, with spatial association.
        text_proof=critical_text_box_candidate(damage,banner,word)
        associated=text_proof['text_box_associated']
        d['damage']=dict(raw=raw,legacy=damage,critical_word=word,text_box_associated=associated,
            actual_critical_candidate=text_proof['value'],
            blue_noncritical_candidate=bool(damage.get('negative')),
            actual_critical=None,actor_identity=None,hit_complete=None,
            reason='text_shape_and_v4_spatial_candidate' if associated else 'not_enough_associated_text_damage_and_event_evidence')
        d['fields']['attack_finished']=leaf(reason='independent_complete_attack_boundary_missing',support='unsupported')
        d['fields']['extra_finished']=leaf(reason='independent_complete_Extra_boundary_missing',support='unsupported')
        d['algorithm_ms']=(time.perf_counter()-start)*1000
        d['timing']=dict(component_pipeline_ms=d['algorithm_ms'],
            includes_legacy_skill_support_file_reread_decode=True,initial_source_decode_excluded=True,
            skill_pixel_ms=sr.get('inference_ms'),card_pixel_ms=card.get('recognition_ms'),
            break_pixel_ms=br.get('inference_ms'),critical_word_pixel_ms=word_ms,v4_and_local_fusion_ms=v4_ms,
            device_capture_to_consume_ms=None,pure_total_pixel_ms=None)
        d['original_rois']=original_rois(d,viewport)
        if sha(Path(path).read_bytes())!=packet['frame']['sha256']:raise ValueError('frame_mutated_during_recognition')
        return packet


def critical_text_box_candidate(damage,banner,word):
    """Letter SHAPE + spatially associated detector. No gold-only fallback."""
    associated=False
    if word.get('present') is True and word.get('box'):
        x,y,w,h=word['box']
        for box in damage.get('positive',[]):
            a,b,c,z=box['xyxy']
            if min(c,x+w)>max(a,x) and b-50<=y<=z+50:associated=True
    value=True if associated and banner.get('position') in (1,2,3) and not banner.get('extra') and not damage.get('conflict') else None
    return dict(value=value,text_box_associated=associated,accepted=False)


def map_box(box, size, viewport):
    x,y,x2,y2=box;w,h=size;vx,vy,v2,z2=viewport
    return [vx+x*(v2-vx)/w,vy+y*(z2-vy)/h,vx+x2*(v2-vx)/w,vy+y2*(z2-vy)/h]


def original_rois(d,viewport):
    result={}
    for k,f in d['fields'].items():
        if f.get('roi'):
            x,y,w,h=f['roi'];result[k]=map_box([x,y,x+w,y+h],(1280,720),viewport)
    for f in d.get('front_appearances',[]):
        if f['hit'].get('box'):
            x,y,w,h=f['hit']['box'];result['front_name_'+str(f['front_slot'])]=map_box([x,y,x+w,y+h],(1280,720),viewport)
    for i,skill in enumerate(d.get('physical_skills',[])):
        result['physical_skill_'+str(i)]=map_box(skill['roi'],(1280,720),viewport)
    for row in d.get('support_fields',[]):
        for key,f in row['fields'].items():
            if f.get('roi'):
                x,y,w,h=f['roi'];result[row['row_id']+':'+key]=map_box([x,y,x+w,y+h],(1280,720),viewport)
    word=d.get('damage',{}).get('critical_word',{})
    if word.get('box'):
        x,y,w,h=word['box'];result['critical_word_search_peak']=map_box([x,y,x+w,y+h],(1280,720),viewport)
    for i,b in enumerate(d.get('break',{}).get('candidates',[])):
        result['break_search_'+str(i)]=map_box(b['search_roi'],(1280,720),viewport)
    return result


def validate_support_generation(packet, expected):
    if expected is None:return []
    rows=packet['diagnostics']['t1'].get('support_fields',[])
    return [deepcopy(r) for r in rows if r['list_generation']==expected and
            r['frame_sha256']==packet['frame']['sha256']]


def swap_identity_candidate(before,after):
    """Observed front appearance delta only. A plan's 1<->6 never fills it."""
    a=before['diagnostics']['t1'].get('front_appearances',[])
    b=after['diagnostics']['t1'].get('front_appearances',[])
    keys=('session_id','quest_attempt_id','collector_generation')
    same=all(before['context'].get(k) is not None and before['context'].get(k)==after['context'].get(k) for k in keys)
    old=[x['appearance_atlas_id'] for x in a];new=[x['appearance_atlas_id'] for x in b]
    complete=len(old)==len(new)==3 and None not in old+new and len(set(old))==len(set(new))==3
    return dict(before_frame=before['frame'],after_frame=after['frame'],same_attempt_and_collector=same,
        before_appearance=old,after_appearance=new,complete_visual_front_candidate=complete and same,
        front_change_candidate=True if same and complete and old!=new else None,
        swap_1_6_confirmed=None,actual_back_slot_6=None,accepted=False,
        reason='back_slot_identity_and_swap_dialog_effect_need_separate_evidence')


def card_options(packet):
    """All screen-distinct permutations, preserving QAB > BAA. No auto click.

    Appearance is not an accepted runtime owner. Binding remains an 01 gate.
    """
    from itertools import permutations
    cards=packet['diagnostics']['t1'].get('screen_card_instances',[]);out=[]
    for pattern in ('QAB','BAA'):
        for combo in permutations(cards,3):
            if ''.join(c.get('color') or '?' for c in combo)!=pattern:continue
            if any(c.get('appearance_owner')!='appearance-505500' for c in combo):continue
            if len({c['screen_instance_id'] for c in combo})!=3:continue
            out.append(dict(pattern=pattern,slots=[c['slot'] for c in combo],
                screen_instance_ids=[c['screen_instance_id'] for c in combo],runtime_owner=None,
                selectable=None,actual_critical=[None]*3,accepted=False))
    return out


def envelope_v2(packet,capture):
    """Existing owner/06 capture receipt required unchanged; no new clock."""
    from codex_bridge.observation_contract import validate_shape
    from codex_bridge.contract_v2 import ENVELOPE_V2,NATIVE_VALUES
    for k in ('frame_id','sha256','width','height'):
        if capture['frame'][k]!=packet['frame'][k]:raise ValueError('capture_frame_mismatch:'+k)
    if capture['binding']!=packet['context']:raise ValueError('capture_binding_mismatch')
    fields=deepcopy(packet['fields'])
    if fields['cards']['value']:
        for c in fields['cards']['value']:c['entity_id']=None
    if fields['support_list']['value']:
        for r in fields['support_list']['value']['rows']:r['candidate_id']=None
    for k in NATIVE_VALUES:fields[k]=dict(status='unknown',value=None,evidence=[],verified_by=None)
    out=dict(deepcopy(capture),schema_version='automata-observation-envelope-2',
        producer=dict(module='03',producer_id=VERSION,adapter_sha256=sha(Path(__file__).read_bytes())),fields=fields)
    if any(f['status']=='verified' or f['verified_by'] is not None for f in fields.values()):raise ValueError('candidate_cannot_accept')
    validate_shape(out,ENVELOPE_V2);return out


def validate_owner_projection(frame,capture):
    """Cross-check 06 header with the existing 01 receipt; never stamp it."""
    if capture['frame']['frame_id']!=frame['frame_id'] or capture['frame']['sha256']!=frame['sha256']:
        raise ValueError('owner_projection_frame_mismatch')
    if [capture['frame']['width'],capture['frame']['height']]!=list(frame['resolution']):raise ValueError('owner_projection_geometry_mismatch')
    expected_kind='synthetic_test_double' if frame['source']=='synthetic_test_double' else 'real_capture'
    if capture['frame']['evidence_kind']!=expected_kind:raise ValueError('owner_projection_evidence_kind_mismatch')
    for key in ('host_id','boot_id','domain_id','source','unit'):
        if capture['clock'][key]!=frame['capture_started'][key] or capture['clock'][key]!=frame['consumer_readable'][key]:
            raise ValueError('owner_projection_clock_domain_mismatch')
    if capture['clock']['captured_ms']!=frame['capture_started']['now_ms'] or capture['clock']['published_ms']!=frame['consumer_readable']['now_ms']:
        raise ValueError('owner_projection_time_mismatch')
    if capture['lifecycle']['device_session_id']!=frame['device_session_id'] or capture['lifecycle']['generation']!=frame['collector_generation']:
        raise ValueError('owner_projection_collector_mismatch')
    expected=dict(frame['task_binding'],identity_generation=frame['runtime_event']['identity_generation'],
        card_generation=frame['runtime_event']['card_generation'])
    if any(capture['binding'].get(k)!=v for k,v in expected.items()):raise ValueError('owner_projection_binding_mismatch')


def consume_owned(runtime,frame,reader,*,list_generation=None,observation_capture=None):
    """Production-consumable read path using the existing 01 handle twice.

    Does not create/attach/connect/capture. The caller must already possess a
    valid owner publication. Returned candidates cannot dispatch or progress.
    """
    with runtime.session.mutex:
        runtime.validate_frame(frame)
        from execution_entry import vision_generation
        entry_generation=vision_generation(runtime)
        if list_generation is not None and list_generation!=entry_generation:
            raise ValueError('entry_list_generation_mismatch')
        list_generation=entry_generation
        ev=frame['runtime_event']
        if ev['layout_id']!=PROFILE:raise ValueError('T1_profile_binding_required')
        context=deepcopy(frame['task_binding']);context.update({k:ev[k] for k in SCOPE if k in ev})
        if observation_capture is not None:
            validate_owner_projection(frame,observation_capture)
            context=deepcopy(observation_capture['binding'])
        kwargs={}
        state=runtime._state() if callable(getattr(runtime,'_state',None)) else {}
        support_navigation=(ev.get('kind')=='entry_navigation' and
            ev.get('scene') in ('support_list','support_details','team_confirmation') and
            state.get('phase') not in ('succeeded','completed','failed','stopped','uncertain'))
        # A support-only relaxation is not a battle/read-only T2 permission.
        # The original owner still validates frame/STOP/deadline on both sides.
        if support_navigation and state.get('temporary_support_policy'):
            from support_debug_scope import effective
            kwargs['support_snapshot']=effective(runtime)
        packet=reader.analyze(frame['original_path'],context,frame_id=frame['frame_id'],
            list_generation=list_generation,source=dict(kind=frame['source'],time_source='owner_host_receipt',
                capture_started=deepcopy(frame['capture_started']),consumer_readable=deepcopy(frame['consumer_readable'])),**kwargs)
        runtime.validate_frame(frame) # freshness/STOP/generation again AFTER inference
        if vision_generation(runtime)!=entry_generation:raise ValueError('entry_list_generation_changed_during_recognition')
        report=packet['diagnostics']['t1'].get('support',{})
        if report.get('scene')=='support_list':
            from execution_entry import note_vision_panels
            note_vision_panels(runtime,entry_generation,[r.get('skill_panel') for r in report.get('support_rows',[])])
        packet['diagnostics']['t1']['owner_event_scope']=deepcopy(ev)
        return dict(status='candidate',packet=packet,owned_frame=deepcopy(frame),
            envelope=envelope_v2(packet,observation_capture) if observation_capture is not None else None,
            execution_eligible=False,accepted=False,native_effect_commit=False)


class T1HitWindows:
    """Ordinal-bound evidence trace, not FSR BNB predicates or a result judge."""
    def __init__(self,scope,pattern,slots):
        if pattern not in ('QAB','BAA') or len(slots)!=3 or len(set(slots))!=3 or any(type(s)is not int or not 1<=s<=5 for s in slots):raise ValueError('three_distinct_T1_screen_slots_required')
        if any(scope.get(k) is None for k in SCOPE):raise ValueError('complete_event_generation_required')
        self.scope=deepcopy(scope);self.pattern=pattern;self.slots=list(slots);self.last=None
        self.rows=[];self.windows={n:[] for n in (1,2,3)};self.invalid=False
        self.seen=set();self.source=None;self.ordinal=None

    def feed(self,packet,sequence,*,attack_kind='unknown'):
        d=packet['diagnostics']['t1'];reason=None
        if any(packet['context'].get(k)!=self.scope[k] for k in SCOPE):reason='event_or_generation_changed'
        if type(sequence)is not int or (self.last is not None and sequence!=self.last+1):reason='nonconsecutive_frame_coverage'
        self.last=sequence
        banner=d.get('attack_banner',{});n=banner.get('position');damage=d.get('damage',{})
        provenance={k:packet['source'].get(k) for k in ('kind','source_sha256','family','time_source')}
        if self.source is not None and provenance!=self.source:reason='source_or_time_domain_changed'
        self.source=provenance
        fid=packet['frame']['frame_id']
        if fid in self.seen:reason='duplicate_frame'
        self.seen.add(fid)
        if n in (1,2,3) and self.ordinal is not None and (n<self.ordinal or n>self.ordinal+1):reason='ordinal_order_conflict'
        if n in (1,2,3):self.ordinal=n
        if reason:self.invalid=True
        if attack_kind!='ordinary':reason=reason or 'NP_Extra_or_unknown_event_not_ordinary'
        if banner.get('extra'):reason=reason or 'Extra_is_separate'
        if n not in (1,2,3):reason=reason or 'ordinal_unknown'
        if self.invalid:reason=reason or 'track_invalidated_rebind_required'
        row=dict(frame_id=packet['frame']['frame_id'],frame_sha256=packet['frame']['sha256'],sequence=sequence,
            time_source=deepcopy(packet['source']),ordinal=n,pattern=self.pattern,attack_kind=attack_kind,
            screen_slot=self.slots[n-1] if n in (1,2,3) else None,
            critical_popup_candidate=damage.get('actual_critical_candidate') if not reason else None,
            blue_normal_candidate=damage.get('blue_noncritical_candidate') if not reason else None,
            reason=reason or 'ordinal_bound_local_evidence_not_actor_or_complete_hit_proof',
            actual_critical=None,accepted=False)
        self.rows.append(row)
        if not reason:self.windows[n].append(row)
        return row

    def result(self):
        return dict(pattern=self.pattern,slots=self.slots,required_critical=[True]*3,
            windows=deepcopy(self.windows),actual_critical=[None]*3,break_observed=None,
            attack_finished=None,extra_finished=None,actor_binding=None,
            complete=False,invalidated=self.invalid,accepted=False,
            reason='candidate_windows_need_current_actor_and_complete_independent_boundaries')
