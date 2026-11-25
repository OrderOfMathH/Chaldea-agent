"""Increment tests. Synthetic contracts are never native visual acceptance."""
from copy import deepcopy
from pathlib import Path
import hashlib,json,unittest
import cv2,numpy as np
from PIL import Image
from t1_pixel_evidence03 import PixelEvidence03,read_number,classify,bar_fraction,icon_strip,sha
from t1_event_evidence03 import master_equipment,skill_effect,swap_effect,segment_card_windows,attack_window,boss_change,recovery_compare
from current_t1_native03 import calibrated_projection,ce_resource_audit

APP=Path(__file__).resolve().parent;OUT=None
PLAN=json.loads((APP/'plans/alice-max-t1-independent-test-20261029.json').read_text(encoding='utf8'))
def save(name,v):(OUT/(name+'.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
def frame(name,t,values=None):
    context=dict(session_id='synthetic-session',plan_sha256='4'*64,quest_attempt_id='fixture-attempt',wave=1,turn=1,identity_generation=2,card_generation=3)
    h=hashlib.sha256(name.encode()).hexdigest()
    f=dict(frame_id=name,frame_sha256=h,domain='native',size=[2560,1440],evidence_kind='synthetic_contract',context=context,
        clock=dict(host_id='1'*64,boot_id='2'*64,domain_id='3'*64,source='windows.GetTickCount64',unit='ms',captured_ms=t),
        lifecycle=dict(collector_id='fixture-collector',capture_session_id='fixture-capture',generation=1,device_session_id='fixture-device',status='running',ended_ms=None),
        values=values or {},evidence={},accepted=False)
    for k in f['values']:f['evidence'][k]=dict(frame_id=name,frame_sha256=h,method='synthetic_contract_only',model_sha256='9'*64)
    return f
def op(before,roles,times,frames,action=None):
    ctx=deepcopy(before['context']);ctx['party_generation']=ctx.pop('identity_generation')
    return dict(operation_id='fixture-op',context=ctx,native_route=roles,action=action or {},native_steps=[
        dict(role=role,step_id='step-'+str(i),frame_id=fid,status='returned',dispatched_ms=t,returned_ms=t+3,
             receipt={'actual_device_dispatch':True,'evidence_kind':'synthetic_test_double'}) for i,(role,t,fid) in enumerate(zip(roles,times,frames))])
def font():
    refs=[]
    for c in '0123456789,':
        im=np.zeros((48,40,3),np.uint8);cv2.putText(im,c,(5,35),cv2.FONT_HERSHEY_SIMPLEX,1,(255,255,255),2,cv2.LINE_8)
        refs.append((c,im))
    return refs
def number_image(text,refs):return np.concatenate([dict(refs)[c] for c in text],axis=1)

class PixelTests(unittest.TestCase):
    def test_complete_number_multi_digit_zero_comma(self):
        refs=font();results={}
        for s in ('0','6','10','123','22,021','707,526'):
            r=read_number(number_image(s,refs),refs,allow_commas=True);results[s]=r
            self.assertEqual(r['value'],int(s.replace(',','')))
        save('synthetic-numbers',results)
    def test_number_clipped_unknown_leading_zero_and_missing_digit(self):
        refs=font()
        for s in ('01','1,23'):
            self.assertIsNone(read_number(number_image(s,refs),refs,allow_commas=True)['value'])
        im=number_image('6',refs);self.assertIsNone(read_number(im[12:30],refs)['value'])
        self.assertIsNone(read_number(im,[(k,v) for k,v in refs if k!='6'])['value'])
    def test_template_competition_and_buff_ambiguity(self):
        ref=font()[3][1];self.assertIsNone(classify(ref,[(True,ref),(False,ref)])['value'])
        self.assertIsNone(icon_strip(ref,[([3500,3501],ref)],[[0,0,40,48]])['value'])
        self.assertIsNone(icon_strip(np.zeros_like(ref),[('buff',ref)],[[0,0,40,48]])['value'])
        self.assertEqual(icon_strip(ref,[('buff',ref)],[[0,0,40,48]])['value'],['buff'])
    def test_bar_fill_not_HP_or_absence(self):
        im=np.zeros((6,100,3),np.uint8);im[:,:40]=[0,255,0]
        self.assertEqual(bar_fraction(im,hsv_lower=[50,200,200],hsv_upper=[70,255,255])['value'],.4)
        im[:,20:25]=0
        self.assertIsNone(bar_fraction(im,hsv_lower=[50,200,200],hsv_upper=[70,255,255])['value'])
    def test_real_historical_window_and_wrong_page(self):
        reader=PixelEvidence03();folder=APP/'evidence/alice_case03_20261029/details-01/skills'
        results=[]
        for index in (5340,5640):
            r=reader.read(folder/f'full-f{index:06d}.png',stage='target',frame_id=f'historical-{index}',context={},domain='historical');results.append(r)
        self.assertIs(results[0]['values'].get('target.window'),True)
        self.assertNotIn('target.window',results[1]['values'])
        self.assertEqual(calibrated_projection(results[0],{},PLAN['party'],[])[0],{})
        save('historical-target-and-negative',results)
    def test_real_complete_CD_and_digit_alone_not_full_CD(self):
        from t1_pixel_evidence03 import crop
        im=cv2.imdecode(np.frombuffer((APP/'evidence/alice_case03_20261029/details-01/skills/full-f005640.png').read_bytes(),np.uint8),cv2.IMREAD_COLOR)
        im=cv2.cvtColor(im,cv2.COLOR_BGR2RGB);ref=PixelEvidence03().refs['cooldown6'];digit=PixelEvidence03().refs['digit6']
        full=classify(crop(im,[1300,1420,1445,1488]),[(6,ref)])
        alone=classify(digit,[(6,ref)])
        self.assertEqual(full['value'],6);self.assertIsNone(alone['value'])
        save('historical-full-CD-versus-digit',dict(full=full,digit_only=alone,independent=False))
    def test_real_HP_font_is_unknown_not_forced_synthetic_font(self):
        im=cv2.imdecode(np.frombuffer((APP/'evidence/alice_case03_20261029/details-01/skills/full-f005640.png').read_bytes(),np.uint8),cv2.IMREAD_COLOR)
        r=read_number(cv2.cvtColor(im[1480:1522,530:675],cv2.COLOR_BGR2RGB),font())
        self.assertIsNone(r['value']);save('historical-HP-abstention',r)
    def test_native_missing_profile_and_display_assets_rejected(self):
        folder=OUT/'native';folder.mkdir();p=folder/'blank.png';Image.new('RGB',(2560,1440)).save(p)
        r=PixelEvidence03().read(p,stage='master_detail',frame_id='fixture',context={})
        self.assertEqual(r['reason'],'native_calibration_missing');self.assertEqual(r['values'],{})
        metas=[]
        for n in ('017de63771b659e6539baf223ec016c79fcd4853ea0f5829a1e24030f4701a77','59404809ff2eb5b32b1f3e685fc3d4d23e8c2e9f47fe3aaf39d6fb372b88c8cd'):
            metas.append(json.loads((APP/f'catalog/display-cache/atlas/{n}.json').read_text(encoding='utf8')))
        audit=ce_resource_audit(metas);self.assertEqual(audit['usable_local_candidates'],[]);save('real-CE-resource-audit',audit)
    def test_configuration_cannot_inject_weak_anchor_or_fake_native(self):
        base=PixelEvidence03().meta
        for mode in ('weak','one-anchor','fake-native','display-equip'):
            folder=OUT/mode;folder.mkdir();(folder/'assets').mkdir();config=deepcopy(base)
            for e in config['assets'].values():(folder/e['file']).write_bytes((APP/'recognition/t1_gap03'/e['file']).read_bytes())
            if mode=='weak':config['profiles'][0]['anchors'][0]['minimum']=.5
            elif mode=='one-anchor':config['profiles'][0]['anchors']=config['profiles'][0]['anchors'][:1]
            elif mode=='fake-native':config['profiles'][0]['domain']='native'
            else:config['assets']['alice_face'].update(use='equipface',url='https://static.atlasacademy.io/JP/Faces/f_94021000.png')
            p=folder/'calibration.json';p.write_text(json.dumps(config),encoding='utf8')
            with self.assertRaises(ValueError):PixelEvidence03(p)

class JoinTests(unittest.TestCase):
    def test_controls_require_positive_buttons_identity_and_current_position(self):
        from current_t1_native03 import calibrated_controls
        a=PLAN['turns'][0]['regular_actions'][0];stem='skill.1.3'
        values={'scene':'battle_attack_marker','ally.1.atlas_id':605200,stem+'.ready':True,stem+'.enabled':True,stem+'.control':True}
        f=frame('button',100,values);f['evidence'][stem+'.control']['roi_original_xyxy']=[100,1100,190,1200]
        controls=calibrated_controls(f,{'member1':1},PLAN['party'],[a])
        self.assertEqual(controls[0]['binding'],{'actor':'member1','skill':3,'slot':1})
        for key in (stem+'.control',stem+'.ready','ally.1.atlas_id'):
            bad=deepcopy(f);bad['values'][key]=None
            self.assertEqual(calibrated_controls(bad,{'member1':1},PLAN['party'],[a]),[])
        self.assertEqual(calibrated_controls(f,{'member1':2},PLAN['party'],[a]),[])
        save('synthetic-original-skill-control',controls)
    def test_swap_grid_controls_need_all_six_not_initial_formation(self):
        from current_t1_native03 import calibrated_controls
        party={f'member{i}':i for i in range(1,7)};values={'scene':'swap_selection','swap.window':True,'swap.complete':True,'swap.selected_slots':[1,6],'swap.confirm.control':True}
        for i,r in enumerate(PLAN['party'],1):values.update({f'swap.{i}.atlas_id':r['data_ref']['svt_id'],f'swap.{i}.enabled':True,f'swap.{i}.control':True})
        f=frame('swap-controls',100,values)
        for k,e in f['evidence'].items():
            if k.endswith('.control'):e['roi_original_xyxy']=[100,800,200,1000]
        controls=calibrated_controls(f,party,PLAN['party'],[]);self.assertEqual(len(controls),7)
        self.assertEqual(controls[-1]['binding'],{'members':['member1','member6']})
        f['values']['swap.6.atlas_id']=None;self.assertEqual(calibrated_controls(f,party,PLAN['party'],[]),[])
        f['values']['scene']='team_formation_configuration';self.assertEqual(calibrated_controls(f,party,PLAN['party'],[]),[])
    def test_all_twelve_original_action_keys_and_W1T1_pixels(self):
        from current_t1_fields03 import plan_actions
        actions=plan_actions(PLAN);party={f'member{i}':i for i in range(1,7)};party.update(member1=6,member6=1)
        values={'battle.wave':1,'battle.turn':1,'master.menu':True,'master.id':210,'master.skill.3.ready':True,'master.skill.3.enabled':True}
        byid={r['party_member_id']:r['data_ref']['svt_id'] for r in PLAN['party']}
        seen=set()
        for phase in ('before','after'):
            current={f'member{i}':i for i in range(1,7)} if phase=='before' else party
            for m,s in current.items():
                if s not in (1,2,3):continue
                values[f'ally.{s}.atlas_id']=byid[m]
                for k in (1,2,3):values.update({f'skill.{s}.{k}.ready':True,f'skill.{s}.{k}.enabled':True})
            out,_=calibrated_projection(frame(phase,100,values),current,PLAN['party'],actions)
            seen.update(out['skills']);self.assertEqual(out['battle_context'],{'wave':1,'turn':1})
        self.assertEqual(seen,{a['action_id'] for a in actions});self.assertEqual(len(seen),12)
        save('synthetic-twelve-action-algorithm',dict(ids=sorted(seen),evidence_kind='synthetic_contract_not_native_calibration'))
    def test_positive_ready_needs_enabled_and_identity_no_CD_fallback(self):
        action=PLAN['turns'][0]['regular_actions'][0];stem='skill.1.3'
        f=frame('ready',100,{'ally.1.atlas_id':605200,stem+'.ready':True,stem+'.enabled':True})
        out,_=calibrated_projection(f,{'member1':1},PLAN['party'],[action]);self.assertIs(out['skills'][action['action_id']]['available'],True)
        for key in (stem+'.ready',stem+'.enabled','ally.1.atlas_id'):
            bad=deepcopy(f);bad['values'][key]=None
            self.assertNotIn('skills',calibrated_projection(bad,{'member1':1},PLAN['party'],[action])[0])
        bad=frame('CD-conflict',100,dict(f['values'],**{stem+'.cooldown':6}))
        self.assertIsNone(calibrated_projection(bad,{'member1':1},PLAN['party'],[action])[0]['skills'][action['action_id']]['available'])
    def test_cards_positive_state_and_conflicting_order_not_entity(self):
        values={'cards.complete':True}
        for i in range(1,6):values.update({f'card.{i}.atlas_id':505500,f'card.{i}.color':'A',f'card.{i}.enabled':True,f'card.{i}.disabled':False,f'card.{i}.order':0})
        out,d=calibrated_projection(frame('cards',100,values),{},PLAN['party'],[])
        self.assertTrue(all(c['selectable'] is True and c['entity_id'] is None for c in out['cards']))
        values['card.2.disabled']=None;values['card.3.order']=1
        out,d=calibrated_projection(frame('cards2',110,values),{},PLAN['party'],[])
        self.assertIsNone(out['cards'][1]['selectable']);self.assertIsNone(out['cards'][2]['selectable'])
        values['card.4.order']=1;out,d=calibrated_projection(frame('conflict',120,values),{},PLAN['party'],[])
        self.assertEqual(d['selected_order'],[]);self.assertTrue(all(c['selectable'] is None for c in out['cards']))
    def test_HP_NP_current_identity_and_unknown_rear(self):
        f=frame('hp',100,{'ally.2.atlas_id':505500,'ally.2.hp':22021,'ally.2.np':30})
        out,_=calibrated_projection(f,{'member2':2,'member1':1},PLAN['party'],[])
        self.assertEqual(out['hp']['member2'],22021);self.assertIsNone(out['hp']['member1'])
        self.assertEqual(calibrated_projection(f,{'member1':2},PLAN['party'],[])[0],{})
    def test_target_identity_not_requested_plan_slot(self):
        f=frame('target',100,{'target.window':True,'target.selected_slot':1,'target.1.atlas_id':505500})
        out,_=calibrated_projection(f,{'member2':2},PLAN['party'],[])
        self.assertEqual(out['selected_members'],['member2'])
        f['values']['target.selected_slot']=None
        self.assertNotIn('selected_members',calibrated_projection(f,{},PLAN['party'],[])[0])

class EventTests(unittest.TestCase):
    def skill_fixture(self,target=True):
        party={'member'+str(i):i for i in range(1,7)};a=deepcopy(PLAN['turns'][0]['regular_actions'][0]);a['target_ref']='member2' if target else None
        before=frame('before',100,{'party_slots':party});window=frame('window',200,{'target.window':True,'selected_member':'member2'})
        after=frame('after',400,{'party_slots':party,'skill.1.3.cooldown':6,'effect.target_member':'member2'})
        operation=op(before,['skill','target'] if target else ['skill'],[140,240] if target else [140],
            ['before','window'] if target else ['before'],dict(source_action_id=a['action_id'],semantic=a))
        if target:
            binding=dict(member='member2',slot=2);operation['native_steps'][-1]['binding']=binding
            window['values']['target.complete']=True
            window['evidence']['target.complete']=deepcopy(window['evidence']['target.window'])
            control=dict(role='target',binding=deepcopy(binding),frame_id=window['frame_id'],enabled=True,
                evidence_id='synthetic-observed-target-control',rect=[100,100,200,200])
            window['semantic_facts']={'controls':dict(basis='current_observed_controls',value=[control],
                evidence=[dict(frame_id=window['frame_id'],frame_sha256=window['frame_sha256'])])}
        return before,window,after,operation,a
    def test_skill_target_effect_normal_and_wrong_member_frame(self):
        b,w,a,o,action=self.skill_fixture();r=skill_effect(b,w,a,o,action)
        self.assertEqual(r['reasons'],[]);self.assertEqual(r['fields']['target_effects'][action['action_id']]['member'],'member2')
        w['values']['selected_member']='member1';self.assertEqual(skill_effect(b,w,a,o,action)['fields'],{})
        w['values']['selected_member']='member2';o['native_steps'][-1]['frame_id']='other'
        self.assertEqual(skill_effect(b,w,a,o,action)['fields'],{})
        save('synthetic-skill-effect',r)
    def test_targetless_and_unknown_cd_no_fake_target(self):
        b,w,a,o,action=self.skill_fixture(False);r=skill_effect(b,None,a,o,action)
        self.assertEqual(r['reasons'],[]);self.assertNotIn('target_effects',r['fields'])
        a['values']['skill.1.3.cooldown']=None;self.assertEqual(skill_effect(b,None,a,o,action)['fields'],{})
    def test_master_detail_return_joint_and_changed_equipment(self):
        b=frame('detail',100,{'master.id':210,'master.level':10,'master.equipped':True});a=frame('returned',300,{'master.id':210,'scene':'team_confirmation'})
        o=op(b,['fixture-original-return'],[150],['detail']);r=master_equipment(b,a,o);self.assertEqual(r['value']['id'],210)
        a['values']['master.id']=100;self.assertIsNone(master_equipment(b,a,o)['value'])
    def test_actual_battle_swap_not_initial_formation(self):
        party={'member'+str(i):i for i in range(1,7)};after=deepcopy(party);after.update(member1=6,member6=1)
        b=frame('swap-before',100,{'party_slots':party,'scene':'battle_attack_marker'})
        w=frame('swap-window',300,{'party_slots':party,'scene':'swap_selection','swap.window':True,'swap.selected_members':['member1','member6']})
        a=frame('swap-after',400,{'party_slots':after,'scene':'battle_attack_marker'})
        o=op(b,['master_menu','swap_skill','swap_out','swap_in','swap_confirm'],[110,130,160,230,330],['swap-before','menu','out','in','swap-window'])
        action=dict(action_id='t1-order-change',out_ref='member1',in_ref='member6');o['action']=dict(source_action_id=action['action_id'],semantic=deepcopy(action));r=swap_effect(b,w,a,o,action)
        self.assertEqual(r['reasons'],[]);self.assertEqual(r['party_slots'],after)
        premature=deepcopy(a);premature['context'].update(identity_generation=3,card_generation=4)
        self.assertIn('swap_precommit_generation_changed',swap_effect(b,w,premature,o,action)['reasons'])
        w['values']['scene']='team_formation_configuration';self.assertIsNone(swap_effect(b,w,a,o,action)['party_slots'])
        save('synthetic-swap',r)
    def attack_fixture(self):
        cards=[dict(entity_id='fixture-card-'+str(i),owner='member2',color=c,slot=i) for i,c in enumerate('BAA',1)]
        frames=[]
        for i in range(1,4):
            f=frame('hit'+str(i),100+i*20,{'attack.ordinal':i,'attack.actor':'member2','attack.kind':'normal','attack.critical_text':True,'attack.damage_class':'critical'})
            f['operation_id']='fixture-op';frames.append(f)
        frames+=[frame('extra',180,{'attack.kind':'extra'}),frame('home1',200,{'scene':'battle_attack_marker'}),
                 frame('home2',220,{'scene':'battle_attack_marker','attack.complete':True,'extra.complete':True})]
        o=op(frames[0],['attack_open','card_1','card_2','card_3'],[20,40,60,80],['open','select1','select2','select3'],dict(kind='attack',slots=[1,2,3],semantic=[dict(card_kind='normal',owner_ref='member2',color=c['color']) for c in cards]))
        for step,card in zip(o['native_steps'][1:],cards):step['binding']=dict(card,kind='normal')
        return frames,o,cards
    def test_three_critical_separate_entities_and_Extra(self):
        from event_fixture_sources08 import attack_inputs
        old=self.attack_fixture()
        refused=attack_window(*old,max_gap_ms=30,damage_model_sha256='9'*64)
        self.assertIn('original_attack_start_page_missing',refused['reasons'])
        self.assertEqual(refused['actual_critical'],[None]*3)
        f,o,c=attack_inputs(self);r=attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)
        self.assertEqual(r['actual_critical'],[True]*3);self.assertIs(r['extra_finished'],True);save('synthetic-attack',r)
        f[1]['values'].update({'attack.critical_text':False,'attack.damage_class':'normal'})
        self.assertEqual(attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)['actual_critical'],[True,False,True])
    def test_positive_card_windows_do_not_read_manual_ordinals_or_count_hits(self):
        f,o,c=self.attack_fixture();expanded=[]
        for i,color in enumerate('BAA',1):
            for j in range(2):
                x=frame(f'cut-{i}-{j}',100+i*60+j*20,{'attack.ordinal':99,'attack.kind':'normal','attack.actor':'member2',
                    'attack.color':color,'attack.card_start':j==0,'attack.card_end':j==1})
                expanded.append(x)
        r=segment_card_windows(expanded,o,c,max_gap_ms=40)
        self.assertTrue(r['segmentation_complete']);self.assertEqual([x['values']['attack.ordinal'] for x in r['frames']],[1,1,2,2,3,3])
        expanded[3]['values']['attack.card_end']=None
        r=segment_card_windows(expanded,o,c,max_gap_ms=40)
        self.assertFalse(r['segmentation_complete']);self.assertTrue(all('attack.ordinal' not in x['values'] for x in r['frames']))
        save('synthetic-card-window-abstention',r)
    def test_hit_NP_actor_model_color_gap_and_early_end_abstain(self):
        from event_fixture_sources08 import attack_inputs
        original=attack_inputs(self)
        for mode in ('NP','actor','model','glyph','gap','early'):
            f,o,c=deepcopy(original)
            if mode=='NP':f[0]['values']['attack.kind']='np'
            elif mode=='actor':f[0]['values']['attack.actor']='member1'
            elif mode=='model':f[0]['evidence']['attack.damage_class']['model_sha256']='0'*64
            elif mode=='glyph':f[0]['values']['attack.critical_text']=None
            elif mode=='gap':f[0]['clock']['captured_ms']=1
            else:f=f[:3]
            r=attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)
            if mode!='early':self.assertIsNone(r['actual_critical'][0])
            if mode in ('NP','gap','early'):self.assertIsNone(r['extra_finished'])
            else:self.assertIs(r['extra_finished'],True) # End evidence is independent of critical/actor coverage.
    def test_Boss_complete_binding_and_no_popup_not_false(self):
        b=frame('boss-before',100,{'enemy.count':1,'enemy.binding_id':'fixture-boss','enemy.hp':100,'enemy.bar_index':0})
        a=frame('boss-after',200,{'enemy.count':1,'enemy.binding_id':'fixture-boss','enemy.hp':90,'enemy.bar_index':1,'enemy.break_popup':True})
        self.assertIs(boss_change(b,a)['break_observed'],True)
        a['values']['enemy.break_popup']=None;self.assertIsNone(boss_change(b,a)['break_observed'])
        a['values']['enemy.binding_id']=None;self.assertIn('unique_complete_Boss_evidence_missing',boss_change(b,a)['reasons'])
    def test_attack_original_leaves_entity_epoch_and_independent_boundaries(self):
        from event_fixture_sources08 import attack_inputs
        original=attack_inputs(self)
        for mode in ('leaves','entity','epoch','owner','origin','clock','receipt'):
            f,o,c=deepcopy(original)
            if mode=='leaves':o['native_steps']=[]
            elif mode=='entity':o['native_steps'][2]['binding']['entity_id']=c[0]['entity_id']
            elif mode=='epoch':f[1]['context']['card_generation']+=1
            elif mode=='owner':f[1]['lifecycle']['device_session_id']='changed'
            elif mode=='origin':o.pop('attack_origin_observation')
            elif mode=='clock':o['native_timing'].pop('clock')
            else:o['native_steps'][1]['receipt']['actual_device_dispatch']=False
            r=attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)
            self.assertEqual(r['actual_critical'],[None]*3);self.assertIsNone(r['attack_finished'])
        f,o,c=deepcopy(original);f[-1]['values']['extra.complete']=None
        r=attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)
        self.assertIs(r['attack_finished'],True);self.assertIsNone(r['extra_finished'])
        f[-1]['values']['extra.complete']=True;f[-1]['values']['attack.complete']=None
        r=attack_window(f,o,c,max_gap_ms=30,damage_model_sha256='9'*64)
        self.assertIsNone(r['attack_finished']);self.assertIs(r['extra_finished'],True)
    def test_recovery_all_fields_keep_progress_external(self):
        values=dict(quest_identity='fixture-quest',party=['member1','member2','member3'],party_slots={'member1':1,'member2':2,'member3':3},
            hp={f'member{i}':10 for i in range(1,4)},np={f'member{i}':0 for i in range(1,4)},cooldowns={'original-action':6},cards=['m:A','m:A','m:B','m:Q','m:B'],
            effects=[],enemy={'binding_id':'boss','bar_index':1,'hp':100},battle_context={'wave':1,'turn':1})
        b=frame('restore-before',100,values);a=frame('restore-after',500,deepcopy(values));a['context'].update(identity_generation=3,card_generation=4)
        from event_fixture_sources08 import restore_inputs
        unproven=recovery_compare(b,a,max_gap_ms=1000)
        self.assertIsNone(unproven['visual_fields_equal'])
        self.assertIn('observed_used_skills',unproven['unknown'])
        self.assertIn('enemy_identity_HP_bars',unproven['unknown'])
        self.assertIn('original_close_launch_rebind_receipts_required',unproven['unknown'])
        b,a,transition=restore_inputs(self)
        def compare(before,after):
            return recovery_compare(before,after,max_gap_ms=60000,lifecycle_transition=transition)
        r=compare(b,a);self.assertIs(r['visual_fields_equal'],True);self.assertFalse(r['resume_allowed']);self.assertIsNone(r['used_actions'])
        for key in (*values,'observed_used_skills'):
            bad=deepcopy(a);bad['values'][key]=None;self.assertIsNone(compare(b,bad)['visual_fields_equal'])
        bad=deepcopy(a);bad['clock']['boot_id']='other';self.assertIsNone(compare(b,bad)['visual_fields_equal'])
        bad=deepcopy(a);bad['values']['hp']={'member1':10};self.assertIn('complete_hp',compare(b,bad)['unknown'])
        bad=deepcopy(a);bad['lifecycle']['device_session_id']='other';self.assertIsNone(compare(b,bad)['visual_fields_equal'])
        save('synthetic-recovery',r)
