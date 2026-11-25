from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from bbc_support_runtime import FrozenGeometry, invoke, serial, SCHEMA, EXE_SHA256
from support_bbc_bridge import observed, review, make_request, ready
from support_policy import KEYS, freeze_support, match_support
from turn_plan import new_plan


def plan():
    p=new_plan(1);p['party'][0]['is_support']=True
    p['support_conditions']={k:dict(mode='any',value=None) for k in KEYS}
    p['support_conditions']['np_level']=dict(mode='min',value=5)
    return p


class SerializationTests(unittest.TestCase):
    def test_invalid_confidence_can_be_written_without_stalling_worker(self):
        import numpy as np
        result=serial({'confidence':np.float32(float('nan')),'score':float('inf')})
        self.assertEqual(result,dict(confidence=None,score=None))
        json.dumps(result,allow_nan=False)


def checks(level=5,score=.95):
    res=[level-1,[score,[1,2]]]
    return {'np_level':dict(raw_return=level>=5,events=[dict(function='checkGrandNPlevel',
        locals=dict(res=res,best_res=res,best_confidence=score))])}


def response(p, level=5):
    snapshot=freeze_support(p)
    request=dict(schema_version=SCHEMA,job_id='test',frame_sha256='frame',policy_sha256=snapshot['sha256'],
                 rows=[dict(row_id='row',box=[24,176,1185,184])])
    raw=dict(request,bbc_exe_sha256=EXE_SHA256,device_dispatch=False,execution_ready=False,blocked=[],
             rows=[dict(row_id='row',box=[24,176,1185,184],checks=checks(level))])
    return raw,request


class BBCSupportTests(unittest.TestCase):
    def test_np5_rejects_lower_and_never_selects(self):
        p=plan()
        for level in range(1,6):
            raw,req=response(p,level);r=review(raw,req,p)['rows'][0]
            self.assertEqual(r['evaluation']['status'],'match' if level==5 else 'mismatch')
            self.assertEqual(match_support(freeze_support(p),r)['status'],'unknown')

    def test_exact_np_requirement_is_not_minimum(self):
        p=plan();p['support_conditions']['np_level']=dict(mode='eq',value=4)
        raw,req=response(p,5)
        self.assertEqual(review(raw,req,p)['rows'][0]['evaluation']['status'],'mismatch')

    def test_raw_true_without_observation_does_not_pass(self):
        self.assertEqual(observed({'np_level':dict(raw_return=True)}),{})

    def test_low_or_inconsistent_np_score_stays_unknown(self):
        for score in (.79,float('nan'),float('inf'),True):self.assertEqual(observed(checks(5,score)),{})
        c=checks();c['np_level']['events'][0]['locals']['best_res']=[3,[.99,[1,2]]]
        self.assertEqual(observed(c),{})

    def test_errors_never_become_evidence(self):
        c=checks();c['np_level']['error']='blocked';self.assertEqual(observed(c),{})

    def test_skills_are_independent_and_zero_not_ten(self):
        c={'skills':dict(events=[dict(function='checkSkillLevel',locals=dict(
            skillLevel=[10,0,9],levelConfidence=[.95,1.,.9]))])}
        self.assertEqual(observed(c),dict(skill1=10,skill3=9))

    def test_unvalidated_friend_and_mlb_stay_unknown(self):
        c=checks();c.update(relation=dict(raw_return=True),mlb=dict(raw_return=False))
        self.assertEqual(observed(c),{'np_level':5})
        p=plan();p['support_conditions']['mlb']=dict(mode='eq',value=True)
        raw,req=response(p);raw['rows'][0]['checks']=c
        self.assertEqual(review(raw,req,p)['rows'][0]['evaluation']['status'],'unknown')

    def test_response_binding_and_readonly_guards(self):
        p=plan();raw,req=response(p)
        for key,value in [('job_id','other'),('frame_sha256','other'),('policy_sha256','other'),
                          ('device_dispatch',True),('bbc_exe_sha256','other'),('blocked',['touch'])]:
            bad=deepcopy(raw);bad[key]=value
            with self.assertRaises(ValueError):review(bad,req,p)
        bad=deepcopy(raw);bad['rows'][0]['row_id']='other'
        with self.assertRaises(ValueError):review(bad,req,p)

    def test_stale_plan_and_image_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);image=root/'frame.png';image.write_bytes(b'fixture')
            p=plan();report=dict(profile='jp-support-2560-anchors-v1',region='JP',
                frame_sha256=hashlib.sha256(b'fixture').hexdigest(),policy_sha256=freeze_support(p)['sha256'],
                support_rows=[dict(row_id='row',box=[24,176,1185,184],skill_panel='owned',layout='grand')])
            job,request=make_request(root,image,report,p)
            self.assertEqual(request['check_thresholds']['np_level'],5)
            self.assertEqual(json.loads((job/'plan.json').read_text(encoding='utf-8')),p)
            self.assertFalse(ready(root))
            image.write_bytes(b'changed')
            with self.assertRaises(ValueError):make_request(root,image,report,p)
            image.write_bytes(b'fixture');p['support_conditions']['np_level']['value']=4
            with self.assertRaises(ValueError):make_request(root,image,report,p)

    def test_frozen_device_has_no_input_or_capture(self):
        frozen=FrozenGeometry()
        for name in ('touch','swipe','updateScreen','startGame','stopGame','connect'):
            with self.assertRaises(RuntimeError):getattr(frozen,name)

    def test_invoke_preserves_original_globals_and_restores_profiler(self):
        def original(context):
            print('original');raise RuntimeError('failure')
        before=sys.getprofile();out=invoke(original,None)
        self.assertEqual(out['log'],['original']);self.assertIn('failure',out['error'])
        self.assertIs(sys.getprofile(),before)
        self.assertNotIn('print',original.__globals__)


if __name__=='__main__':unittest.main()
