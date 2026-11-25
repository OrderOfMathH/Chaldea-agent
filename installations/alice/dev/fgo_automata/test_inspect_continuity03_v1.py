"""Explicit synthetic journal/source stubs. No native layout acceptance."""
from copy import deepcopy
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import json,tempfile,threading,unittest
import inspect_continuity03_v1 as m

class InspectContinuityTests(unittest.TestCase):
    def fixture(self,root,committed=True):
        clock=dict(host_id='synthetic',boot_id='synthetic',domain_id='synthetic',source='synthetic',unit='ms')
        context=dict(session_id='synthetic-task',plan_sha256='synthetic-plan',quest_attempt_id='synthetic-attempt',wave=1,turn=1,party_generation=2,card_generation=3)
        device={k:'synthetic' for k in m.DEVICE};owner='synthetic-owner'
        def frame(name,now):
            p=root/(name+'.png');p.write_bytes(b'explicit source stub; not real PNG')
            f=dict(frame_id=name,original_path=str(p),sha256=m.marker.sha(p),device_session_id=owner,binding=deepcopy(device),
                capture_started=dict(clock,now_ms=now),consumer_readable=dict(clock,now_ms=now+1),resolution=[1280,720])
            (root/(name+'.json')).write_text(json.dumps(f),encoding='utf-8');return f
        pre=frame('preinspect',10);effect=frame('effect',30);current=frame('current',40)
        party={f'm{i}':i for i in range(1,7)};front={k:v for k,v in party.items() if v<=3}
        initial=dict(party_slots=party,front=front,source_team_report={'scene':'team_confirmation'})
        preobs=dict(frame_id=pre['frame_id'],owned_frame=pre,party_slots=party,front=front)
        step=dict(step_id='op:v2:1',role='inspect_cards',binding={'purpose':'card_gate'},status='returned',frame_id=pre['frame_id'],
            dispatched_ms=20,returned_ms=24,point=[1100,600],receipt=dict(actual_device_dispatch=True,command_kind='tap'))
        scope={'synthetic':True};lease={'synthetic_owner':True}
        op=dict(operation_id='op',action={'kind':'inspect_cards'},context=context,owned_binding=lease,owned_scope=scope,
            status='effect_confirmed' if committed else 'returned',native_route=['inspect_cards'],native_steps=[step],pre_observation=preobs)
        observed=dict(frame_id=effect['frame_id'],owned_frame=effect,binding=deepcopy(context),scene='battle_cards',party_slots=party,front=front,
            card_evidence_frame=effect['frame_id'],selected_entities=[],cards=[dict(slot=i,owner='m1',color='B',selectable=True,entity_id=f'synthetic-{i}') for i in range(1,6)])
        receipt=dict(status='effect_committed',operation_id='op',frame_id=effect['frame_id'],effect_confirmed=True,semantic_effect_verified=True)
        state=dict(context,cursor=0,used_actions=[],native_v2_snapshot=dict(frame=observed,used_actions_sha256=m.digest([]),
            party_generation=2,card_generation=3,quest_attempt_id='synthetic-attempt'))
        journal=[dict(seq=1,body=dict(event='native_v2_dispatched',operation_id='op',step=dict(step,status='dispatched'))),
            dict(seq=2,body=dict(event='native_v2_returned',operation_id='op',step=deepcopy(step)))]
        if committed:
            op['native_v2_commit']=dict(frame_sha=m.digest(observed),receipt=receipt)
            journal.append(dict(seq=3,body=dict(event='native_v2_effect_committed',receipt=receipt)))
        logs=[dict(event='input_dispatch',session_id=owner,clock=dict(clock,now_ms=21),actual_device_dispatch=True,point=[1100,600],gesture=None),
            dict(event='input_return',session_id=owner,clock=dict(clock,now_ms=23))]
        def write_logs():(root/'events.jsonl').write_text('\n'.join(json.dumps(e) for e in logs)+'\n',encoding='utf-8')
        write_logs()
        rt=SimpleNamespace(mode='production',session=SimpleNamespace(mutex=threading.RLock(),directory=root,session_id=owner,lease=SimpleNamespace(owner=lease)),
            scope=scope,event={'kind':'battle','id':'synthetic-event'},validate_frame=Mock(),_check=lambda:deepcopy(state),_pin_native=Mock())
        reader=object.__new__(m.marker.BattleMarker03);reader.assets_sha256=m.ASSETS_PIN
        def analyze(path,*,frame_id):
            return dict(frame_id=frame_id,frame_sha256=m.marker.sha(path),scene='battle_attack_marker' if frame_id=='preinspect' else 'battle_cards',
                controls=[dict(role='inspect_cards' if frame_id=='preinspect' else 'back_from_cards',enabled=True,rect=[1000,550,1200,700])])
        return dict(rt=rt,frame=current,reader=reader,state=state,op=op,journal=journal,initial=initial,analyze=analyze,
            logs=logs,write_logs=write_logs,observed=observed)
    def run_case(self,f,stage='back',**extra):
        with ExitStack() as stack:
            stack.enter_context(patch.object(m,'_journal',side_effect=lambda *a:(deepcopy(f['op']),deepcopy(f['journal']))))
            stack.enter_context(patch.object(m.marker,'native_source_evidence',return_value={'explicit_synthetic_source_mock':True}))
            stack.enter_context(patch.object(m.marker,'original_team_continuity',return_value=deepcopy(f['initial'])))
            stack.enter_context(patch.object(m.marker.BattleMarker03,'analyze',side_effect=f['analyze']))
            return m.inspect_card_continuity(f['rt'],f['frame'],f['reader'],inspect_operation_id='op',
                expected_code_sha256=extra.get('pin',m.marker.sha(m.__file__)),stage=stage)
    def test_returned_stage_can_provide_party_before_effect_no_cards_or_pin(self):
        with tempfile.TemporaryDirectory() as d:
            f=self.fixture(Path(d),False);r=self.run_case(f,'inspect_effect')
            self.assertEqual(r['party_slots'],f['initial']['party_slots']);self.assertIsNone(r['current_cards'])
            self.assertIsNone(r['inspect_effect']);self.assertEqual(r['candidate_controls'],[]);f['rt']._pin_native.assert_not_called()
    def test_original_commit_enables_back_continuity_only(self):
        with tempfile.TemporaryDirectory() as d:
            f=self.fixture(Path(d));r=self.run_case(f)
            self.assertEqual(r['inspect_effect']['event_seq'],3);self.assertEqual(r['candidate_controls'][0]['role'],'back_from_cards')
            self.assertIsNone(r['current_cards']);self.assertFalse(r['pinned']);self.assertFalse(r['current_front_pixels_claimed']);f['rt']._pin_native.assert_not_called()
    def test_no_commit_back_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'not_committed'):self.run_case(self.fixture(Path(d),False))
    def test_generation_skill_swap_scope_and_party_changes_reject(self):
        for variant in ('card_gen','attempt','used_skill','cursor','scope','party','entry_event'):
            with tempfile.TemporaryDirectory() as d:
                f=self.fixture(Path(d))
                if variant=='card_gen':f['state']['card_generation']+=1
                if variant=='attempt':f['state']['quest_attempt_id']='changed'
                if variant=='used_skill':f['state']['used_actions']=['skill']
                if variant=='cursor':f['state']['cursor']=1
                if variant=='scope':f['rt'].scope={'changed':True}
                if variant=='party':f['op']['pre_observation']['party_slots']=dict(f['initial']['party_slots'],m1=6)
                if variant=='entry_event':f['rt'].event={'kind':'entry_navigation'}
                with self.assertRaises(ValueError):self.run_case(f)
    def test_extra_input_uncertain_wrong_point_clock_reject(self):
        for variant in ('input','uncertain','point','clock','session'):
            with tempfile.TemporaryDirectory() as d:
                f=self.fixture(Path(d))
                if variant=='input':f['logs'].append(dict(f['logs'][0],clock=dict(f['logs'][0]['clock'],now_ms=35)))
                if variant=='uncertain':f['logs'].append(dict(f['logs'][0],event='input_uncertain'))
                if variant=='point':f['logs'][0]['point']=[1,1]
                if variant=='clock':f['logs'][0]['clock']['domain_id']='wrong'
                if variant=='session':f['logs'][0]['session_id']='foreign'
                f['write_logs']()
                with self.assertRaises(ValueError):self.run_case(f)
    def test_incomplete_or_unknown_committed_cards_reject(self):
        for variant in ('owner','selectable','entity','generation','digest','missing_journal'):
            with tempfile.TemporaryDirectory() as d:
                f=self.fixture(Path(d))
                if variant in ('owner','selectable'):f['observed']['cards'][0][variant]=None
                if variant=='entity':f['observed']['cards'][0]['entity_id']='synthetic-2'
                if variant=='generation':f['state']['native_v2_snapshot']['card_generation']+=1
                if variant=='missing_journal':f['journal'].pop()
                if variant=='digest':f['op']['native_v2_commit']['frame_sha']='bad'
                else:f['op']['native_v2_commit']['frame_sha']=m.digest(f['observed'])
                with self.assertRaises(ValueError):self.run_case(f)
    def test_source_sidecar_stale_and_stop_reject(self):
        for variant in ('sidecar','expired','pin','device'):
            with tempfile.TemporaryDirectory() as d:
                f=self.fixture(Path(d))
                if variant=='sidecar':(Path(d)/'current.json').write_text('{}',encoding='utf-8')
                if variant=='expired':f['rt'].validate_frame.side_effect=ValueError('STOP_or_expired')
                if variant=='device':f['frame']['binding']['android_boot_id']='changed'
                with self.assertRaises(ValueError):self.run_case(f,pin='bad' if variant=='pin' else m.marker.sha(m.__file__))

    def test_existing_sqlite_read_api_and_append_only_rows(self):
        import sqlite3
        from contextlib import contextmanager,closing
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'explicit-synthetic.sqlite3'
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE events(seq INTEGER PRIMARY KEY, body TEXT)')
                db.execute('CREATE TABLE operations(id TEXT PRIMARY KEY, body TEXT)')
                db.execute('INSERT INTO operations VALUES(?,?)',('op',json.dumps({'operation_id':'op'})))
                db.execute('INSERT INTO events VALUES(?,?)',(1,json.dumps({'event':'synthetic'})))
                db.commit()
            @contextmanager
            def connect():
                with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:yield db
            def operation(db,operation_id):return json.loads(db.execute('SELECT body FROM operations WHERE id=?',(operation_id,)).fetchone()[0])
            rt=SimpleNamespace(bridge=SimpleNamespace(store=SimpleNamespace(connect=connect,operation=operation)))
            before=path.read_bytes();op,rows=m._journal(rt,'op')
            self.assertEqual(op,{'operation_id':'op'});self.assertEqual(rows[0]['seq'],1);self.assertEqual(path.read_bytes(),before)

if __name__=='__main__':unittest.main()
