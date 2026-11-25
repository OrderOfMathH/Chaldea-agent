from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import unittest

from reentry_native import ReentryNativeAdapter
from execution_native import OwnedBBCTransport
from test_execution_native import Raw, Clock
from quest_reentry import ReentrySession
from test_quest_reentry import fixture_plan, row
from card_rules import RetryCursor


class ReentryNativeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.plan=fixture_plan(True);self.plan['quest_reentry'].update(max_reentries=None,max_support_refreshes=None)
        self.s=ReentrySession.create(self.plan,dict(run_id='SYNTHETIC',quest_attempt_id='q',identity_generation=0),Path(self.tmp.name)/'run',1000)
        self.clock=Clock();self.now=1000;self.raw=Raw(self.clock);self.cancel=threading.Event()
        self.transport=OwnedBBCTransport(self.raw,lambda:True,self.cancel,[2560,1440],synthetic=True)
        self.current=None
        self.adapter=ReentryNativeAdapter(self.s,self.transport,lambda:self.current,lambda:self.now,self.cancel.is_set)
    def good(self):return dict(row(),candidate_id='SYNTHETIC-friend-unique')
    def frame(self,scene,**extra):
        self.now+=100
        f=dict(self.s.state['context'],source='manual_annotation',native_evidence_kind='synthetic_test_double',
            frame_id='f'+str(self.now),captured_ms=self.now,plan_sha256=self.s.state['contract']['plan_sha256'],
            quest_identity=self.plan['quest_reentry']['quest_identity'],region='JP',scene=scene,wave=1,turn=1,
            cards=[dict(slot=i+1,owner='member1',color=c) for i,c in enumerate('QAAAA')],resolution=[2560,1440])
        f.update(extra);self.current=f;return f
    def prepare(self,scene,**extra):
        self.current=self.frame(scene,**extra);r=self.s.observe(self.current,self.now)
        if r['action']:
            a=r['action'];kind=a['kind'];binding=dict(quest_identity=a['quest_identity'])
            if kind in ('refresh_support','select_support'):binding['list_generation']=a['target']['list_generation']
            if kind=='select_support':binding.update(row_id=a['target']['row_id'],candidate_id=self.s.state['last_support']['candidate_id'])
            if kind=='enter_quest':binding['candidate_id']=self.s.state['last_support']['candidate_id']
            self.current['controls']=[dict(role=kind,binding=binding,rect=[20,40,60,80],frame_id=self.current['frame_id'],evidence_id='SYNTHETIC-control',enabled=True)]
        return r
    def dispatch(self,r):return self.s.dispatch_once(r['action']['action_id'],self.adapter,self.now+1)
    def reach_support(self):
        for scene in ('battle_cards','battle_command','battle_menu','retreat_confirmation','quest_list'):
            r=self.prepare(scene,dialog_kind='active_quest_retreat');self.dispatch(r)
        return self.prepare('support_list',list_generation='list1',support_rows=[self.good()])
    def party(self):return [dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],svt_id=m['data_ref']['svt_id']) for m in self.plan['party']]

    def test_full_existing_flow_with_native_leaf_refresh_and_new_attempt(self):
        old=self.s.state['context']['quest_attempt_id'];policy=self.s.state['contract']['support_snapshot']['sha256']
        r=self.reach_support();self.dispatch(r)
        r=self.prepare('team_confirmation',selected_support=self.good(),party=self.party());self.dispatch(r)
        r=self.prepare('battle_command',party=self.party())
        self.assertEqual(r['reason'],'reentered_waiting_for_new_attempt_cards')
        self.assertEqual(len(self.raw.calls),7);self.assertNotEqual(r['context']['quest_attempt_id'],old)
        self.assertEqual(r['support_policy_sha256'],policy);self.assertEqual(self.s.state['game_dispatch_count'],0)
    def test_refresh_does_not_click_previous_row_same_index(self):
        r=self.reach_support();self.current['list_generation']='list2'
        result=self.dispatch(r)
        self.assertEqual(result['phase'],'paused');self.assertEqual(len(self.raw.calls),5)
        self.assertIn('support_list_changed_before_click',result['reason'])
    def test_same_row_id_but_different_candidate_is_rejected(self):
        r=self.reach_support();self.current['support_rows'][0]['candidate_id']='other'
        self.assertIn('candidate_identity',self.dispatch(r)['reason']);self.assertEqual(len(self.raw.calls),5)
    def test_team_still_matching_but_other_support_is_rejected(self):
        r=self.reach_support();self.dispatch(r)
        r=self.prepare('team_confirmation',selected_support=dict(self.good(),candidate_id='other'),party=self.party())
        self.assertIn('borrowed_support_or_team',self.dispatch(r)['reason']);self.assertEqual(len(self.raw.calls),6)
    def test_no_control_no_default_first_and_stop(self):
        r=self.prepare('battle_cards');self.current['controls']=[]
        self.assertEqual(self.dispatch(r)['phase'],'paused');self.assertEqual(self.raw.calls,[])
    def test_exhaustion_uses_original_cursor_without_fake_missing_cards(self):
        cur=RetryCursor(['BB'],[]);cur.acknowledge('attack','failed')
        f=self.frame('battle_command');f['cards']=[dict(slot=i+1,owner='member1',color=c) for i,c in enumerate('BBAAA')]
        r=self.s.observe_exhausted(f,self.now,cur)
        self.assertEqual(r['action']['kind'],'open_battle_menu')
        with self.assertRaises(ValueError):self.s.observe_exhausted(f,self.now,RetryCursor(['BB'],[]))


if __name__=='__main__':unittest.main()
