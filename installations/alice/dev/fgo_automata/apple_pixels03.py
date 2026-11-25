"""JP AP-list pixel candidates from existing MIT Mash assets and row CV.

The list and blue row use existing Mash image evidence. AP and same-row stock
use the bundled Japanese PP-OCR model on explicit complete-text ROIs. Quantity
and confirmation remain unknown. No input, resource policy, or success inference.
"""
from copy import deepcopy
from pathlib import Path
import hashlib,json
import cv2,numpy as np
from ap_recovery_vision import read_ap_recovery_row
from ap_number_ocr03 import ApNumberOcr03
from t1_pixel_evidence03 import crop

ASSETS=Path(__file__).resolve().parent/'recognition/apple_pixels03'


class ApplePixels03:
    def __init__(self,assets=ASSETS):
        self.assets=Path(assets);self.meta=json.loads((self.assets/'manifest.json').read_text(encoding='utf8'))
        names=[self.meta[k]['file'] for k in ('title','list_label')]+[self.meta['items']['104']]
        numbers=self.meta['numeric_ocr']
        self.ocr=ApNumberOcr03(self.assets/numbers['model'],self.assets/numbers['dictionary'])
        self.refs={}
        for name in names:
            im=cv2.imdecode(np.frombuffer((self.assets/name).read_bytes(),np.uint8),cv2.IMREAD_GRAYSCALE)
            if im is None:raise ValueError('apple_template_decode_failed:'+name)
            self.refs[name]=im

    def match(self,bgr,name,roi):
        h,w=bgr.shape[:2];x,y,rw,rh=[round(v*s) for v,s in zip(roi,(w,h,w,h))]
        if not 0<=x<x+rw<=w or not 0<=y<y+rh<=h:raise ValueError('apple_search_ROI_invalid')
        region=cv2.cvtColor(bgr[y:y+rh,x:x+rw],cv2.COLOR_BGR2GRAY);ref=self.refs[name]
        # Mash static assets are authored at 2560px. This reader accepts the
        # original native size, so no template or frame rescaling is needed.
        th,tw=ref.shape
        if th>rh or tw>rw:raise ValueError('apple_template_larger_than_ROI:'+name)
        scores=cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED)
        if not np.isfinite(scores).all():raise ValueError('apple_nonfinite_template_score:'+name)
        _,score,_,(dx,dy)=cv2.minMaxLoc(scores)
        return dict(score=float(score),roi_original_xyxy=[x+dx,y+dy,x+dx+tw,y+dy+th],reference=name)

    def read(self,path,*,frame_id,context):
        raw=Path(path).read_bytes();image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if image is None:raise ValueError('apple_frame_decode_failed')
        if image.shape!=(1440,2560,3):raise ValueError('apple_original_2560x1440_required')
        hashed=hashlib.sha256(raw).hexdigest();values={};evidence={}
        matches={key:self.match(image,self.meta[key]['file'],self.meta[key]['roi']) for key in ('title','list_label')}
        page=all(matches[k]['score']>=self.meta[k]['minimum'] for k in matches)
        result=dict(frame_id=frame_id,frame_sha256=hashed,size=[2560,1440],context=deepcopy(context),
            domain='native',calibration_domain='archived_Mash_JP_images',values=values,evidence=evidence,
            matches=matches,controls=[],accepted=False,native_source_acceptance=False,
            reason='AP_list_anchors_unknown',unresolved=deepcopy(self.meta['unresolved']))
        if not page:return result
        def put(key,value,roi,method,**extra):
            values[key]=value;evidence[key]=dict(value=deepcopy(value),frame_id=frame_id,frame_sha256=hashed,
                roi_original_xyxy=roi,method=method,**extra)
        put('scene','ap_refill',matches['title']['roi_original_xyxy'],'Mash_JP_AP_title_and_current_Item_label')
        numeric=self.meta['numeric_ocr'];rgb=cv2.cvtColor(image,cv2.COLOR_BGR2RGB)
        ap=self.ocr.ap_pair(crop(rgb,numeric['ap_roi']),minimum=numeric['minimum'])
        result['numeric_diagnostics']={'ap_pair':ap}
        for key,value in (('ap_current',ap['current']),('ap_max',ap['maximum'])):
            put(key,value,numeric['ap_roi'],'PP_OCRv4_complete_JP_AP_pair',ocr=ap)
        icon=self.match(image,self.meta['items']['104'],self.meta['items_roi'])
        result['matches']['blue_icon']=icon
        rows=[]
        if icon['score']>=self.meta['item_minimum']:
            x,y,x2,y2=icon['roi_original_xyxy'];row=read_ap_recovery_row(image,[x,y,x2-x,y2-y])
            dx,dy,dx2,dy2=numeric['blue_stock_offset']
            stock_roi=[x+dx,y+dy,x+dx2,y+dy2]
            stock=self.ocr.read(crop(rgb,stock_roi),minimum=numeric['minimum'],pattern=r'(0|[1-9][0-9]*)個所持')
            result['numeric_diagnostics']['blue_stock']=stock
            rows=[dict(row_id=f'blue104:{x}:{y}',item_id=104,enabled=row['enabled'],inventory=stock['value'])]
            result['blue_row']=dict(icon=icon,availability=row,inventory=stock,inventory_roi=stock_roi)
            put('apple_rows',rows,icon['roi_original_xyxy'],'independent_Mash_blue_icon_and_same_row_brightness',
                item_id_basis='Chaldea_Item.blueAppleId_104_and_Mash_bronzed_cobalt_mapping',availability=row,
                inventory=stock,inventory_roi=stock_roi)
            if (row['enabled'] is True and type(stock['value']) is int and stock['value']>0 and
                type(ap['current']) is int):
                put('apple.select.control',True,icon['roi_original_xyxy'],
                    'Mash_matched_blue_icon_same_enabled_row_and_current_positive_stock',
                    row_id=rows[0]['row_id'],inventory=stock,inventory_roi=stock_roi)
        else:
            put('apple_rows',None,[625,204,869,1154],'blue_row_not_positively_identified')
        for key in ('apple_confirmation','ap_scroll_available'):
            put(key,None,matches['title']['roi_original_xyxy'],'uncalibrated_current_numeric_or_control_evidence')
        result['reason']='AP_list_blue_row_and_complete_text_number_candidates'
        return result
