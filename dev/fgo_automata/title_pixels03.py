"""Recognize the actual JP title and its central Touch Screen surface."""
import hashlib,json
from pathlib import Path
import cv2,numpy as np
from t1_pixel_evidence03 import template_score

ASSETS=Path(__file__).resolve().parent/'recognition/title_pixels03'


class TitlePixels03:
    def __init__(self):
        raw=(ASSETS/'manifest.json').read_bytes()
        self.meta=json.loads(raw);self.assets_sha256=hashlib.sha256(raw).hexdigest()
        self.templates={k:cv2.imdecode(np.frombuffer((ASSETS/v['file']).read_bytes(),np.uint8),cv2.IMREAD_COLOR)
            for k,v in self.meta['anchors'].items()}

    def analyze(self,path,frame_id=None):
        raw=Path(path).read_bytes();sha=hashlib.sha256(raw).hexdigest()
        image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if image is None:raise ValueError('title_image_unreadable')
        result=dict(frame_id=frame_id or sha,frame_sha256=sha,source_png_sha256=sha,
            resolution=list(image.shape[1::-1]),scene=None,touch_control=None,evidence={},
            accepted=False,device_dispatch=False)
        if result['resolution']!=[2560,1440]:return result
        for key,rule in self.meta['anchors'].items():
            x,y,r,b=rule['roi'];hit=template_score(image[y:b,x:r],self.templates[key])
            result['evidence'][key]=dict(hit,roi_original_xyxy=rule['roi'],frame_sha256=sha)
        if not all(e['score']>=.97 and e['mae'] is not None and e['mae']<=15
            for e in result['evidence'].values()):return result
        # Touch Screen blinks, while the title remains an active touch surface.
        # The reviewed central region excludes transfer and data-clear controls.
        scene=dict(roi_original_xyxy=self.meta['anchors']['logo']['roi'],frame_sha256=sha,
            method='current_complete_title_logo_and_copyright')
        result.update(scene='title_screen',touch_control=dict(value=True,rect=self.meta['touch_rect'],
            frame_id=result['frame_id'],frame_sha256=sha,evidence=scene))
        result['evidence']['scene']=scene
        return result
