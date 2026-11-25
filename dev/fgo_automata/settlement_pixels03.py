"""Offline JP result candidates; MIT Mash template+normalized-region method.

Source: mash_cv/cv.py::_match_template, jp/cv.json. See assets/Mash-LICENSE.txt.
A known result page admits its configured semantic tap target. No input or next-page effect is produced here.
"""
from pathlib import Path
import json,hashlib
import cv2,numpy as np

HERE=Path(__file__).resolve().parent/'recognition/settlement03'


class SettlementPixels03:
    def __init__(self,assets=HERE):
        assets=Path(assets)
        self.rules=json.loads((assets/'templates.json').read_text(encoding='utf8'));self.templates={}
        for r in self.rules:
            path=assets/r['asset'];raw=path.read_bytes()
            template=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_GRAYSCALE)
            if template is None:raise ValueError('settlement_template_decode_failed:'+str(path))
            self.templates[r['name']]=template


    def read(self,path,*,frame_id,context,reference_viewport=None):
        raw=Path(path).read_bytes();image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if image is None:raise ValueError('settlement_frame_decode_failed')
        size=list(image.shape[1::-1]);domain='native'
        if reference_viewport is not None:
            x,y,w,h=reference_viewport
            if not(0<=x<x+w<=size[0] and 0<=y<y+h<=size[1]):raise ValueError('settlement_reference_viewport_invalid')
            image=image[y:y+h,x:x+w];domain='historical_scaled_video'
        elif size!=[2560,1440]:raise ValueError('native_original_geometry_required')
        fh,fw=image.shape[:2];frame_sha=hashlib.sha256(raw).hexdigest();matches=[]
        for rule in self.rules:
            spec=rule['detect'];region=spec['region'];tmpl=self.templates[rule['name']]
            factor=fw/spec.get('templateReferenceWidth',2560)*spec.get('templateScale',1)
            th,tw=tmpl.shape;tw,th=round(tw*factor),round(th*factor)
            if min(tw,th)<=0:raise ValueError('settlement_template_scale_empty')
            tmpl=cv2.resize(tmpl,(tw,th),interpolation=cv2.INTER_AREA if factor<1 else cv2.INTER_CUBIC)
            rx,ry,rw,rh=[round(region[k]*v) for k,v in (('x',fw),('y',fh),('w',fw),('h',fh))]
            if not(0<=rx<rx+rw<=fw and 0<=ry<ry+rh<=fh):raise ValueError('settlement_search_region_invalid')
            roi=cv2.cvtColor(image[ry:ry+rh,rx:rx+rw],cv2.COLOR_BGR2GRAY)
            if tw>rw or th>rh:raise ValueError('settlement_template_larger_than_region:'+rule['name'])
            response=cv2.matchTemplate(roi,tmpl,cv2.TM_CCOEFF_NORMED)
            if not np.isfinite(response).all():raise ValueError('settlement_match_not_finite:'+rule['name'])
            _,score,_,point=cv2.minMaxLoc(response)
            matches.append(dict(label=rule['name'],score=float(score),threshold=spec['threshold'],positive=score>=spec['threshold'],
                roi_xyxy=[rx+point[0],ry+point[1],rx+point[0]+tw,ry+point[1]+th],reference_asset=rule['asset']))
        positives=[m for m in matches if m['positive']];values={};evidence={}
        if positives:
            # These are result-page labels, not current Finish or attack effect.
            best=max(positives,key=lambda m:m['score'])
            for key,value in (('settlement.visible',True),('scene','battle_result')):
                values[key]=value;evidence[key]=dict(best,value=value,frame_id=frame_id,frame_sha256=frame_sha,
                    evidence_id=hashlib.sha256((frame_sha+key+best['label']).encode()).hexdigest(),
                    method='Mash_JP_same_frame_terminal_label_candidate')
            rule=next(r for r in self.rules if r['name']==best['label'])
            values['settlement.page']=rule['page']
            evidence['settlement.page']=dict(evidence['settlement.visible'],value=rule['page'])
            if domain=='native' and 'advance' in rule:
                spec=rule['advance'];px,py=spec['point_normalized'];x,y=round(px*fw),round(py*fh)
                key='settlement.repeat.control' if rule['page']=='continue' else 'settlement.touch.control';values[key]=True
                evidence[key]=dict(value=True,frame_id=frame_id,frame_sha256=frame_sha,
                    roi_original_xyxy=[x-1,y-1,x+1,y+1],
                    evidence_id=hashlib.sha256((frame_sha+key+best['label']).encode()).hexdigest(),
                    method='current_Mash_result_header_with_known_result_page_tap_semantics',
                    basis='recognized_result_page_semantics',current_prompt_observed=False,
                    target_basis=spec,required_header=best)
        return dict(frame_id=frame_id,frame_sha256=frame_sha,size=size,domain=domain,context=context,
            values=values,evidence=evidence,matches=matches,accepted=False,native_source_acceptance=False)
