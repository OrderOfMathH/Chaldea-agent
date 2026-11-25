"""Basic scene/target/option/card candidates using existing pixel primitives.

Geometry follows the observed game viewport; mash's action helpers/selection
runtime inform separate target, option, NP and normal-card semantics. NO taps,
retries, readiness-from-gauge-glow or default cards are imported. References
are explicitly scaled desktop video, not independently accepted native samples.
"""
from pathlib import Path
import json,hashlib,cv2,numpy as np
from t1_pixel_evidence03 import template_score,sha

ASSETS=Path(__file__).resolve().parent/'recognition/basic_faces03/battle_reference'

class BasicBattlePixels03:
 def __init__(self):
  self.meta=json.loads((ASSETS/'manifest.json').read_bytes());self.refs={}
  for name,e in self.meta['assets'].items():
   p=ASSETS/name
   if sha(p)!=e['sha256']:raise ValueError('basic_battle_reference_changed:'+name)
   self.refs[name]=cv2.imdecode(np.frombuffer(p.read_bytes(),np.uint8),cv2.IMREAD_COLOR)

 def read(self,path,*,frame_id,stage,context,reference_viewport=None):
  raw=Path(path).read_bytes();im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
  original=list(im.shape[1::-1]);domain='native'
  if reference_viewport is not None:
   x,y,w,h=reference_viewport;im=im[y:y+h,x:x+w];domain='historical_scaled_video'
  elif original!=[2560,1440]:raise ValueError('basic_native_original_geometry_required')
  norm=cv2.resize(im,(681,383),interpolation=cv2.INTER_AREA)
  result=dict(version=self.meta['version'],frame_id=frame_id,frame_sha256=hashlib.sha256(raw).hexdigest(),
   size=original,domain=domain,context=context,values={},evidence={},accepted=False,
   calibration_domain=self.meta['domain'],native_source_acceptance=False,profiles=[])
  reads={}
  for rule in self.meta['rules']:
   x,y,x2,y2=rule['roi'];r=template_score(norm[y:y2,x:x2],self.refs[rule['asset']])
   if r['score']<.97 or r['mae'] is None or r['mae']>12:continue
   if any(result['values'].get(k) is not True for k in rule['requires']):continue
   key=rule['key'];value=rule['value'];prior=reads.get(key)
   if prior is not None and prior!=value:value=None
   reads[key]=value;result['values'][key]=value
   roi=[round(x*im.shape[1]/681),round(y*im.shape[0]/383),round(x2*im.shape[1]/681),round(y2*im.shape[0]/383)]
   result['evidence'][key]=dict(r,value=value,frame_id=frame_id,frame_sha256=result['frame_sha256'],
    roi_original_xyxy=roi,reference_asset=rule['asset'],calibration_domain=self.meta['domain'],
    evidence_id=hashlib.sha256((result['frame_sha256']+key+rule['asset']).encode()).hexdigest())
  v=result['values']
  for key,scene in (('target.window','target_selection'),('option.window','special_option_selection'),
                    ('cards.page','battle_cards'),('settlement.visible','battle_result'),('battle.finished','battle_animation')):
   if v.get(key) is True:
    v['scene']=scene
    result['evidence']['scene']=dict(result['evidence'][key],value=scene,derived_from=key,
      evidence_id=hashlib.sha256((result['frame_sha256']+'scene'+key).encode()).hexdigest())
    break
  # Do not convert reference candidates into readiness/seal/coverage/effects.
  # These explicit missing leaves stop the original mapper at the correct stage.
  result['unknown']=['native_positive_negative_validation','enabled_or_disabled_state','complete_selection_coverage',
      'skill_ready_and_CD','target_posteffect','master_210_level10_equipped','NP_charge_and_seal','attack_operation_continuity']
  return result
