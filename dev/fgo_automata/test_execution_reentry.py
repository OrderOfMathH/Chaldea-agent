from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from execution_reentry import begin_reentry, adopt_new_attempt
from test_execution_native import Harness, enriched
from test_quest_reentry import FakeAdapter
from fake import stamp_observation


class NewAttemptTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.h=Harness(Path(self.tmp.name)/'bridge');self.ms=1000000
    def missing(self):
        h=self.h;s=h.state();h.clock.tick();o=enriched(stamp_observation(s,s['observation'],h.clock))
        for c in o['cards']:c['color']='A'
        h.b.ingest_fake_observation(o)
    def navigate(self,r):
        p=r.state['plan'];policy=r.state['contract']['support_snapshot']
        values={k:v['value'] for k,v in policy['conditions'].items() if v['mode']=='eq'}
        row=dict(row_id='SYNTHETIC-row',candidate_id='candidate-1',values=values,selectable=True,
            field_evidence_ids={k:'SYNTHETIC-'+k for k in values},
            id_namespaces=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id'))
        party=[dict(party_member_id=m['party_member_id'],slot=m['initial_slot'],svt_id=m['data_ref']['svt_id']) for m in p['party']]
        for scene in ('battle_cards','battle_command','battle_menu','retreat_confirmation','quest_list',
                      'support_list','team_confirmation','battle_command'):
            self.ms+=100
            f=dict(r.state['context'],source='manual_annotation',frame_id='f'+str(self.ms),captured_ms=self.ms,
                plan_sha256=r.state['contract']['plan_sha256'],quest_identity=p['quest_reentry']['quest_identity'],
                region='JP',scene=scene,wave=1,turn=1,dialog_kind='active_quest_retreat',list_generation='list'+str(self.ms),
                support_rows=[row],selected_support=row,party=party,
                cards=[dict(slot=i+1,owner='member2',color='A') for i in range(5)])
            result=r.observe(f,self.ms)
            if result['action']:r.dispatch_once(result['action']['action_id'],FakeAdapter(),self.ms+1)
        self.assertEqual(result['reason'],'reentered_waiting_for_new_attempt_cards')
    def observation(self,r):
        h=self.h;s=h.state();h.clock.tick();o=enriched(stamp_observation(s,s['observation'],h.clock,1))
        o['quest_attempt_id']=r.state['context']['quest_attempt_id']
        o['party_slots']={m['party_member_id']:m['initial_slot'] for m in r.state['plan']['party']}
        o['front']={k:v for k,v in o['party_slots'].items() if v<=3}
        return o
    def test_new_attempt_adoption_resets_only_after_fresh_entry_and_keeps_budget(self):
        self.h.step();self.missing();old=self.h.state()['quest_attempt_id']
        r=begin_reentry(self.h.b,Path(self.tmp.name)/'reentry',self.ms)
        self.navigate(r);o=self.observation(r)
        state=adopt_new_attempt(self.h.b,r,o)
        self.assertNotEqual(state['quest_attempt_id'],old);self.assertEqual(state['cursor'],0)
        self.assertEqual(state['used_actions'],[]);self.assertEqual(state['reentry_count'],1)
        with self.assertRaises(ValueError):adopt_new_attempt(self.h.b,r,o)
        self.missing()
        with self.assertRaises(ValueError):begin_reentry(self.h.b,Path(self.tmp.name)/'new',self.ms)
        reused=begin_reentry(self.h.b,r.directory,self.ms,r)
        self.assertIs(reused,r);self.assertEqual(r.state['retreat_count'],1)
    def test_available_cards_unknown_or_unfinished_entry_not_adopted(self):
        with self.assertRaises(ValueError):begin_reentry(self.h.b,Path(self.tmp.name)/'bad',self.ms)
        self.missing();r=begin_reentry(self.h.b,Path(self.tmp.name)/'reentry',self.ms)
        with self.assertRaises(ValueError):adopt_new_attempt(self.h.b,r,self.observation(r))
    def test_old_attempt_or_stale_identity_rejected_after_verified_navigation(self):
        self.missing();r=begin_reentry(self.h.b,Path(self.tmp.name)/'reentry',self.ms);self.navigate(r)
        o=self.observation(r);o['party_generation']-=1
        with self.assertRaises(ValueError):adopt_new_attempt(self.h.b,r,o)
        o=self.observation(r);o['quest_attempt_id']='old'
        with self.assertRaises(ValueError):adopt_new_attempt(self.h.b,r,o)


if __name__=='__main__':unittest.main()
