"""Current native JP support-selection-expired page; pixel candidates only."""
from pathlib import Path
import hashlib,json
import cv2,numpy as np
from t1_pixel_evidence03 import crop,template_score,sha

ASSETS=Path(__file__).resolve().parent/'recognition/support_expired03'
SCENE='support_selection_expired'


class SupportExpiredPixels03:
    def __init__(self):
        self.assets_path=ASSETS/'manifest.json'
        self.assets_sha256=sha(self.assets_path)
        self.meta=json.loads(self.assets_path.read_bytes())
        self.refs={key:cv2.imdecode(np.frombuffer((ASSETS/item['file']).read_bytes(),np.uint8),cv2.IMREAD_COLOR)
                   for key,item in self.meta['assets'].items()}

    def analyze(self,path,frame_id=None):
        raw=Path(path).read_bytes();hashed=hashlib.sha256(raw).hexdigest()
        im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if im is None or list(im.shape[1::-1])!=[2560,1440]:
            raise ValueError('support_expired_native_2560x1440_required')
        frame_id=frame_id or hashed;evidence={}
        for key,item in self.meta['assets'].items():
            hit=template_score(crop(im,item['roi']),self.refs[key])
            known=hit['score']>=.97 and hit['mae'] is not None and hit['mae']<=15
            evidence[key]=dict(hit,value=True if known else None,frame_id=frame_id,
                frame_sha256=hashed,roi_original_xyxy=item['roi'],method='full_native_text_template',
                reference_asset=item['file'])
        expired=evidence['title']['value'] is True and evidence['rejection']['value'] is True
        evidence['scene']=dict(value=SCENE if expired else None,frame_id=frame_id,frame_sha256=hashed,
            method='complete_error_title_and_expiration_message',
            roi_original_xyxy=self.meta['assets']['rejection']['roi'],requires=['title','rejection'])
        close=None
        if expired and evidence['close_control']['value'] is True:
            close=dict(value=True,rect=self.meta['assets']['close_control']['roi'],
                frame_id=frame_id,frame_sha256=hashed,evidence=evidence['close_control'])
        return dict(scene=SCENE if expired else None,rejection_reason=SCENE if expired else None,
            frame_id=frame_id,frame_sha256=hashed,source_png_sha256=hashed,
            assets_sha256=self.assets_sha256,resolution=[2560,1440],close_control=close,
            evidence=evidence,accepted=False,device_dispatch=False)
