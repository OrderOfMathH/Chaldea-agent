"""Observed team equipment surface only; never infer MC ID/Lv from the plan."""
from pathlib import Path
import json,time
import cv2,numpy as np
from PIL import Image
from team_preparation03_v1 import TeamPreparation03,sha
from support_vision import read_image

APP=Path(__file__).resolve().parent;ASSETS=APP/'recognition/team_master_surface03_v1'
VERSION='team-master-surface03-1'
PREP_PIN='895b1d219fd88e56e89b3ce7dbb3649cde86e988419f263e8bac0c560a9f3ece'

class TeamMasterSurface03:
    def __init__(self):
        if sha(APP/'team_preparation03_v1.py')!=PREP_PIN:raise ValueError('frozen_team_preparation_changed')
        self.prep=TeamPreparation03();self.assets_sha256=sha(ASSETS/'manifest.json')
        self.meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        for n,h in self.meta['entries'].items():
            if sha(ASSETS/n)!=h:raise ValueError('master_surface_asset_changed')
        self.ref=read_image(ASSETS/'team-master-art.png')
        with Image.open(ASSETS/'atlas210-item.png') as im:self.atlas=np.array(im.convert('RGBA'))

    def analyze(self,path,*,frame_id=None):
        started=time.perf_counter();hsh=sha(path);im=read_image(path);h,w=im.shape[:2]
        r=dict(version=VERSION,frame_id=frame_id or hsh,frame_sha256=hsh,source_path=str(Path(path).resolve()),
            resolution=[w,h],assets_sha256=self.assets_sha256,status='unsupported',scene=None,controls=[],
            outfit_id=None,outfit_level=None,equipped=None,detail_name=None,observed_skill3_id=None,
            anonymous_artwork=None,atlas_art_diagnostic=None,production_accepted=False,device_dispatch=False,
            independent_tests=0,current_clock=None,missing=['MC_detail_name_level_equipped_marker_and_return_context'])
        if (w,h)!=(2560,1440):r['reason']='native_team_2560x1440_only';return r
        page=self.prep.analyze(path,frame_id=r['frame_id']);r.update(scene=page['scene'],preparation_report=page,status='unknown')
        controls=[c for c in page['controls'] if c['role']=='team_open_master_equipment']
        if page['scene']=='team_confirmation' and len(controls)==1:
            r['controls']=controls;x,y,rw,rh=self.meta['art_roi_original_xywh'];patch=im[y:y+rh,x:x+rw]
            score=float(cv2.matchTemplate(patch,self.ref,cv2.TM_CCOEFF_NORMED)[0,0]);err=float(np.abs(patch.astype(float)-self.ref).mean())
            r['anonymous_artwork']=dict(status='candidate' if score>=.985 and err<=10 else 'unknown',
                reference_token=sha(ASSETS/'team-master-art.png'),roi_original_xywh=[x,y,rw,rh],score=score,color_error=err,
                reference_has_no_identity_label=True)
            # A display asset may supply a diagnostic similarity, not equipped
            # semantics. No identity is assigned, even to an injected perfect copy.
            area=cv2.cvtColor(im[1285:1430,25:200],cv2.COLOR_BGR2GRAY);best=None
            for scale in (.65,.7,.75,.8,.85,.9):
                ref=cv2.resize(self.atlas,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
                gray=cv2.cvtColor(ref[:,:,:3],cv2.COLOR_RGB2GRAY)
                scores=cv2.matchTemplate(area,gray,cv2.TM_CCOEFF_NORMED,mask=ref[:,:,3]);scores[~np.isfinite(scores)]=-1
                _,value,_,(xx,yy)=cv2.minMaxLoc(scores)
                row=dict(reference_id=210,score=value,scale=scale,roi_original_xywh=[25+xx,1285+yy,ref.shape[1],ref.shape[0]],
                    meaning='display_art_similarity_only_no_equipment_identity_or_level')
                if best is None or value>best['score']:best=row
            r.update(status='candidate',atlas_art_diagnostic=best,reason='team_entry_and_anonymous_surface_only')
        else:r['reason']='normal_team_or_equipment_caption_not_proven'
        if sha(path)!=hsh:raise ValueError('master_surface_source_changed')
        r['algorithm_ms']=(time.perf_counter()-started)*1000;return r

    def compare(self,before_path,after_path):
        before=self.analyze(before_path);after=self.analyze(after_path)
        ok=(before['scene']==after['scene']=='team_confirmation' and
            all((r.get('anonymous_artwork') or {}).get('status')=='candidate' for r in (before,after)) and
            before['frame_sha256']!=after['frame_sha256'])
        return dict(version=VERSION,before=before,after=after,same_master_artwork_candidate=True if ok else None,
            current_outfit_id=None,current_level=None,equipment_return_confirmed=None,
            reason='pixel_surface_pair_not_MC_detail_or_original_action_journal',accepted=False,device_dispatch=False)
