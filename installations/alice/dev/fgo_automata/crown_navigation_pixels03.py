"""Read-only Maa JP crown navigation template candidates; no game actions."""
from pathlib import Path
import hashlib,json
import cv2,numpy as np
from t1_pixel_evidence03 import crop,sha

ASSETS=Path(__file__).resolve().parent/'recognition/crown_navigation03_candidate'


class CrownNavigationPixels03:
    def __init__(self):
        self.assets_path=ASSETS/'manifest.json';self.assets_sha256=sha(self.assets_path)
        self.meta=json.loads(self.assets_path.read_bytes());self.refs={}
        for key,item in self.meta['entries'].items():
            self.refs[key]=cv2.imdecode(np.frombuffer((ASSETS/item['file']).read_bytes(),np.uint8),cv2.IMREAD_COLOR)

    def analyze(self,path,frame_id=None):
        raw=Path(path).read_bytes();hashed=hashlib.sha256(raw).hexdigest()
        im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if im is None:raise ValueError('crown_image_unreadable')
        height,width=im.shape[:2]
        if abs(width/height-16/9)>.012:raise ValueError('crown_full_16x9_frame_required')
        image=cv2.resize(im,(1280,720),interpolation=cv2.INTER_AREA)
        frame_id=frame_id or hashed;matches={};controls=[]
        for key,item in self.meta['entries'].items():
            ref=self.refs[key];region=crop(image,item['roi'])
            gray=cv2.cvtColor(region,cv2.COLOR_BGR2GRAY);template=cv2.cvtColor(ref,cv2.COLOR_BGR2GRAY)
            mask=(np.any(ref!=[0,255,0],axis=2)*255).astype('uint8') if item['green_mask'] else None
            scores=cv2.matchTemplate(gray,template,cv2.TM_CCOEFF_NORMED,mask=mask)
            scores=np.nan_to_num(scores,nan=-1.,posinf=-1.,neginf=-1.)
            _,score,_,(x,y)=cv2.minMaxLoc(scores);h,w=template.shape
            x+=item['roi'][0];y+=item['roi'][1]
            rect=[round(x*width/1280),round(y*height/720),round((x+w)*width/1280),round((y+h)*height/720)]
            present=score>=item['minimum']
            hit=dict(value=True if present else None,score=float(score),minimum=item['minimum'],
                rect=rect if present else None,best_rect=rect,frame_id=frame_id,frame_sha256=hashed,
                method='Maa_template_candidate',reference_asset=item['file'],accepted=False)
            matches[key]=hit
            if present and item['role']:
                controls.append(dict(role=item['role'],rect=rect,enabled=None,candidate=True,
                    evidence=hit,accepted=False))
        has=lambda key:matches[key]['value'] is True
        scenes=[]
        if has('grand001'):scenes.append('crown_entry_list')
        if has('grand_rider') and has('grand_enter'):scenes.append('crown_rider_detail')
        if has('grand_7') and has('grand_cancel') and has('dungeon_enter'):
            scenes.append('crown_difficulty_confirmation')
        return dict(frame_id=frame_id,frame_sha256=hashed,resolution=[width,height],
            scene=scenes[0] if len(scenes)==1 else None,scene_candidates=scenes,matches=matches,controls=controls,
            class_marker='rider' if has('grand_rider') else None,
            difficulty_marker='VII' if has('grand_7') else None,
            difficulty_option_mapping='100★★★' if has('grand_7') else None,
            assets_sha256=self.assets_sha256,native_validated=False,accepted=False,device_dispatch=False)
