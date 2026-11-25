"""Synthetic pixel/Store facts only; native charge/portrait calibration remains pending."""
from copy import deepcopy
import unittest
from types import SimpleNamespace
from current_t1_fields03 import CurrentT1Fields03
from current_t1_events01 import _pixel
from entity_binding import bind_entities
from execution_native_v2 import snapshot
from execution_plan import PlanBridge
import test_current_modal_fields01 as fixtures

PLAN=fixtures.PLAN;PARTY=fixtures.PARTY;IDS=fixtures.IDS


class HiddenNPTests(unittest.TestCase):
    def fixture(self,party=None,visible=(1,3),charges=(100,60,100)):
        party=party or PARTY;extra={'cards.complete':True,'cards.selection_complete':True,'battle.wave':1,'battle.turn':1}
        byslot={slot:next(r['data_ref']['svt_id'] for r in PLAN['party'] if r['party_member_id']==name) for name,slot in party.items()}
        for slot,charge in enumerate(charges,1):extra[f'ally.{slot}.np']=charge
        for slot in visible:
            extra.update({f'np_card.{slot}.atlas_id':byslot[slot],f'np_card.{slot}.enabled':True,
                f'np_card.{slot}.sealed':False,f'np_card.{slot}.order':0,f'np_card.{slot}.control':True})
        for slot in range(1,6):
            extra.update({f'card.{slot}.atlas_id':IDS[0],f'card.{slot}.color':'Q' if slot==1 else 'A',
                f'card.{slot}.enabled':True,f'card.{slot}.disabled':False,f'card.{slot}.order':0,f'card.{slot}.control':True})
        reader,runtime,state,packet=fixtures.JoinTests().fixture('battle_cards',extra)
        packet['stage']='inspect';pixel=packet['diagnostics']['calibrated_pixel']
        clock={k:pixel['clock'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
        pre=dict(frame_id='before',scene='battle_attack_marker',party_slots=deepcopy(party),
            field_evidence={'party_slots':'before'},clock=dict(clock,captured_ms=100))
        op=dict(operation_id='op',status='returned',context={k:state[k] for k in
            ('session_id','plan_sha256','quest_attempt_id','wave','turn','party_generation','card_generation')},
            action={'kind':'inspect_cards'},pre_observation=pre,native_steps=[dict(step_id='opened',role='inspect_cards',
                frame_id='before',status='returned',returned_ms=200,clock_domain=clock['domain_id'])])
        records={'op':op};runtime.bridge.get_operation=lambda ident:deepcopy(records.get(ident))
        frame=dict(capture_started=dict(clock,now_ms=300))
        return reader,runtime,state,packet,frame,records

    def join(self,f):return f[0].join_original_continuity(f[1],f[4],f[3])

    def test_partial_NP_portraits_keep_semantic_party_without_inventing_hidden_button(self):
        f=self.fixture();packet=self.join(f);fields=packet['fields'];pixel=packet['diagnostics']['calibrated_pixel']
        self.assertEqual(fields['party_slots']['value'],PARTY)
        self.assertEqual(set(fields['np_cards']['value']),{'member1','member3'})
        self.assertEqual(fields['card_selection']['value'],[])
        self.assertEqual(fields['np']['value']['member2'],60)
        self.assertNotIn('np_card.2.atlas_id',pixel['values']);self.assertNotIn('np_card.2.sealed',pixel['values'])
        self.assertNotIn('ally.2.atlas_id',pixel['values'])
        self.assertFalse(any(c['binding'].get('kind')=='np' and c['binding'].get('slot')==2 for c in fields['controls']['value']))
        fact=_pixel(packet,None)
        self.assertNotIn('party_slots',fact['values'])
        self.assertEqual(fact['semantic_facts']['party_slots']['basis'],'original_returned_card_open')
        self.assertFalse(fact['semantic_facts']['party_slots']['source']['current_pixels'])

    def test_current_unknown_full_charge_stale_or_conflicting_hidden_slot_is_not_unavailable(self):
        for mode in ('missing','full','old-digit','selected','enabled','negative'):
            with self.subTest(mode=mode):
                f=self.fixture();p=f[3]['diagnostics']['calibrated_pixel']
                if mode=='missing':p['values'].pop('ally.2.np')
                elif mode=='full':p['values']['ally.2.np']=100
                elif mode=='negative':p['values']['ally.2.np']=-1
                elif mode=='old-digit':p['evidence']['ally.2.np']['frame_id']='old'
                else:
                    key='np_card.2.'+('order' if mode=='selected' else 'enabled')
                    p['values'][key]=1 if mode=='selected' else True
                    p['evidence'][key]=deepcopy(p['evidence']['ally.2.np'])
                packet=self.join(f)
                self.assertIsNone(packet['fields']['card_selection']['value'])
                self.assertNotIn('member2',packet['fields']['np_cards']['value'])

    def test_wrong_visible_identity_and_original_return_context_reject_party(self):
        for mode in ('identity','attempt','generation','missing-party-proof','unreturned','wrong-clock','before-return','missing-op'):
            with self.subTest(mode=mode):
                f=self.fixture();op=f[5]['op']
                if mode=='identity':f[3]['diagnostics']['calibrated_pixel']['values']['np_card.1.atlas_id']=IDS[1]
                elif mode=='attempt':op['context']['quest_attempt_id']='other'
                elif mode=='generation':op['context']['party_generation']+=1
                elif mode=='missing-party-proof':op['pre_observation']['field_evidence']={}
                elif mode=='unreturned':op['native_steps'][0]['status']='intent'
                elif mode=='wrong-clock':op['pre_observation']['clock']['domain_id']='other'
                elif mode=='before-return':op['native_steps'][0]['returned_ms']=301
                else:f[5].clear()
                result=self.join(f)
                self.assertIsNone(result['fields']['party_slots']['value'])
                self.assertIn('original_continuity_rejected',result['reasons']['party_slots'])

    def test_original_party_positions_are_not_plan_positions(self):
        actual={'member1':2,'member2':1,'member3':3}
        packet=self.join(self.fixture(party=actual))
        self.assertEqual(packet['fields']['party_slots']['value'],actual)
        self.assertEqual(packet['fields']['np_cards']['value']['member2']['slot'],1)
        self.assertNotIn('member1',packet['fields']['np_cards']['value'])

    def test_direct_attack_retains_original_committed_inspection_and_current_context(self):
        f=self.fixture();opened=f[5]['op'];opened['status']='effect_confirmed'
        active=dict(operation_id='attack',status='intent',context=deepcopy(opened['context']),
            action={'kind':'attack'},attack_origin_scene='battle_cards',attack_inspection_id='op',native_steps=[])
        f[2]['pending_operation']='attack';f[5]['attack']=active
        self.assertEqual(self.join(f)['fields']['party_slots']['value'],PARTY)
        f=self.fixture();op=f[5]['op'];op['action']['kind']='attack';op['native_steps'][0]['role']='attack_open'
        self.assertEqual(self.join(f)['fields']['party_slots']['value'],PARTY)
        for mode in ('not-committed','wrong-active-context'):
            f=self.fixture();f[5]['op']['status']='effect_confirmed';f[2]['pending_operation']='attack';f[5]['attack']=deepcopy(active)
            if mode=='not-committed':f[5]['op']['status']='returned'
            else:f[5]['attack']['context']['turn']=2
            self.assertIsNone(self.join(f)['fields']['party_slots']['value'])

    def test_actual_selection_coverage_omits_unavailable_NP_without_inventing_order(self):
        f=self.fixture();pixel=f[3]['diagnostics']['calibrated_pixel']
        pixel['values'].update({'np_card.1.order':1,'np_card.3.order':2,'card.1.order':3})
        packet=self.join(f)
        self.assertEqual(packet['fields']['card_selection']['value'],[
            dict(kind='np',slot=1,owner='member1'),dict(kind='np',slot=3,owner='member3'),dict(kind='normal',slot=1,owner='member1')])
        self.assertNotIn('np_card.2.order',pixel['values'])

    def test_existing_entity_binder_creates_only_visible_NP_entities(self):
        f=self.fixture();packet=self.join(f);pixel=packet['diagnostics']['calibrated_pixel']
        names=['cards','np_cards','party_slots'];values={name:packet['fields'][name]['value'] for name in names}
        envelope=dict(binding=packet['context'],frame=packet['frame'],clock=pixel['clock'],lifecycle=pixel['lifecycle'])
        review=dict(fresh=True,verified_fields=values,field_review={name:dict(status='verified') for name in names})
        result=bind_entities(envelope,review)
        self.assertEqual(set(result['np_cards']),{'member1','member3'})
        self.assertTrue(all(c['entity_id'] for c in result['np_cards'].values()))

    def test_all_three_low_NP_still_supports_original_initial_Q_gate(self):
        f=self.fixture(visible=(),charges=(50,60,50));packet=self.join(f);fields=packet['fields'];pixel=packet['diagnostics']['calibrated_pixel']
        self.assertEqual(fields['card_selection']['value'],[]);self.assertIsNone(fields['np_cards']['value'])
        self.assertEqual(len(fields['controls']['value']),5)
        names=['cards','party_slots'];values={name:fields[name]['value'] for name in names}
        envelope=dict(binding=packet['context'],frame=packet['frame'],clock=pixel['clock'],lifecycle=pixel['lifecycle'])
        review=dict(fresh=True,verified_fields=values,field_review={name:dict(status='verified') for name in names})
        entities=bind_entities(envelope,review)
        fid=packet['frame']['frame_id'];native=dict(scene='battle_cards',party_slots=PARTY,front=PARTY,frame_id=fid,
            cards=entities['cards'],card_evidence_frame=fid,np_evidence_frame=fid,np=fields['np']['value'],selected_entities=[],clock=pixel['clock'])
        state=dict(f[2],used_actions=[],turn_index=0,observation=native)
        self.assertEqual(snapshot(state,native)['frame']['np']['member1'],50)
        result=PlanBridge._match(object.__new__(PlanBridge),state,current_view=True)
        self.assertEqual(result['status'],'available')


if __name__=='__main__':unittest.main()
