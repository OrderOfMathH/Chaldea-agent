"""Gen33 regression fix: source appearance + trimmed glyph mask, same gates."""
from copy import deepcopy
import json,time
import cv2
import numpy as np
import main_interlude_list03_v1 as old
from support_vision import read_image,crop

APP=old.APP;sha=old.sha;ASSETS=APP/'recognition/main_interlude_list03_v2'
VERSION='main-interlude-list03-2';ROLE=old.ROLE;PURPOSE=old.PURPOSE

class MainInterludeList03(old.MainInterludeList03):
    def __init__(self):
        meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        if sha(APP/'main_interlude_list03_v1.py')!=meta['base_code_sha256']:raise ValueError('frozen_list_v1_changed')
        super().__init__()
        if self.assets_sha256!=meta['base_assets_sha256']:raise ValueError('frozen_list_v1_assets_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json');self.increment=meta;self.extra={}
        for k,e in meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('list_v2_reference_changed')
            mask=None
            if e.get('mask_file'):
                mp=ASSETS/e['mask_file']
                if sha(mp)!=e['mask_sha256']:raise ValueError('list_v2_mask_changed')
                mask=cv2.cvtColor(read_image(mp),cv2.COLOR_BGR2GRAY)
            self.extra[k]=(read_image(p),mask)

    def headings(self,im):
        found=super().headings(im);region=crop(im,[650,90,568,510])
        for key,(ref,mask) in self.extra.items():
            h,w=ref.shape[:2]
            scores=cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED,mask=mask) if mask is not None else cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED)
            scores[~np.isfinite(scores)]=-1
            for _ in range(5):
                _,score,_,(x,y)=cv2.minMaxLoc(scores)
                if score<.985:break
                delta=np.abs(region[y:y+h,x:x+w].astype('float32')-ref.astype('float32'))
                error=float(delta[mask>0].mean()) if mask is not None else float(delta.mean())
                if error<=10 and not any(abs(y+90-f['box'][1])<20 for f in found):
                    found.append(dict(template=key,score=score,color_error=error,present=True,box=[x+650,y+90,w,h],
                        matching='masked_glyph_core' if mask is not None else 'full_visible_caption',
                        source_calibration_only=True))
                scores[max(0,y-h):y+h,max(0,x-w):x+w]=-1
        return sorted(found,key=lambda r:r['box'][1])

    def analyze(self,path,*,frame_id=None):
        r=super().analyze(path,frame_id=frame_id);r['version']=VERSION
        r['title_regression_fix']='background_contaminated_v1_references_kept_plus_gen33_caption_and_masked_core'
        return r

def home_to_main_interlude_candidate(before,after):
    if after.get('version')!=VERSION:raise ValueError('specific_v2_list_report_required')
    copy=deepcopy(after);copy['version']=old.VERSION
    result=old.home_to_main_interlude_candidate(before,copy);result['after_reader_version']=VERSION
    return result
