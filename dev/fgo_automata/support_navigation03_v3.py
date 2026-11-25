"""Old support identity references at native pixel phase; original v2 routing."""
from pathlib import Path
import json,threading
import cv2
import numpy as np
import support_navigation03_v2 as old
from support_navigation03_v2 import sha,digest,APP
from support_vision import read_image

VERSION='support-navigation03-3';ASSETS=APP/'recognition/support_navigation03/releases/v3'
BASE_PIN='abe5bcd623df2ce54c2fa5df3011f61c7880249d62a50b5f8b3d0ac7bfd030b7'

class SupportNavigation03(old.SupportNavigation03):
    def __init__(self):
        if sha(old.__file__)!=BASE_PIN:raise ValueError('frozen_support_v2_changed')
        super().__init__();self.base_assets_sha256=self.assets_sha256
        self.native_meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        if self.native_meta['base_manifest_sha256']!=self.base_assets_sha256:raise ValueError('frozen_support_v2_assets_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json');self.native_refs={};self.native_masks={};self.lock=threading.RLock()
        for k,e in self.native_meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('support_native_identity_asset_changed')
            self.native_refs[k]=read_image(p)
            if 'mask_file' in e:
                mp=ASSETS/e['mask_file']
                if sha(mp)!=e['mask_sha256']:raise ValueError('support_class_mask_changed')
                self.native_masks[k]=cv2.cvtColor(read_image(mp),cv2.COLOR_BGR2GRAY)

    def hit(self,image,key,box):
        if key not in self.native_refs:return super().hit(image,key,box)
        x,y,w,h=[round(v*2) for v in box];area=self.native_image[y:y+h,x:x+w];ref=self.native_refs[key]
        mask=self.native_masks.get(key);rh,rw=ref.shape[:2]
        if mask is not None:
            ref=cv2.GaussianBlur(ref,(3,3),0);area=cv2.GaussianBlur(area,(3,3),0)
        scores=cv2.matchTemplate(area,ref,cv2.TM_CCOEFF_NORMED,mask=mask)
        scores[~np.isfinite(scores)]=-1
        _,score,_,(xx,yy)=cv2.minMaxLoc(scores);patch=area[yy:yy+rh,xx:xx+rw]
        errors=np.abs(patch.astype('float32')-ref.astype('float32'))
        error=float(errors[mask>0].mean() if mask is not None else errors.mean())
        result=dict(score=score,color_error=error,present=bool(score>=.975 and error<=12),
            box=[(x+xx)/2,(y+yy)/2,rw/2,rh/2],native_box=[x+xx,y+yy,rw,rh],
            method='original_native_name_pixels' if mask is None else 'native_inner_class_glyph_fixed_3x3_antialias',
            assets_sha256=self.assets_sha256)
        if not result['present']:
            legacy=super().hit(image,key,box)
            if legacy['present']:
                # Preserve the exact prior verifier on the SAME current row.
                # This does not lower either threshold or copy an old result.
                legacy.update(method='frozen_v2_same_frame_verifier',assets_sha256=self.base_assets_sha256,
                    native_attempt=result)
                return legacy
        return result

    def analyze(self,path,plan,*,list_generation=None,support_snapshot=None):
        with self.lock:
            self.native_image=read_image(path)
            if self.native_image.shape[:2]!=(1440,2560):raise ValueError('native_support_2560x1440_required')
            r=super().analyze(path,plan,list_generation=list_generation,support_snapshot=support_snapshot)
            r['navigation03'].update(version=VERSION,base_assets_sha256=self.base_assets_sha256,
                identity_method='native_phase_and_inner_class_glyph_no_new_current_frame_template')
            return r
