"""Native NP candidate: parse visible digit ink outside the gauge glow strip.

No capture, actions, registration or expected-value substitution. The calibrated
strip is excluded from both observation and reference. Every remaining
ink column competes against all ten digits with the original .90/.05 thresholds.
"""
from pathlib import Path
import hashlib
import json
import re
import cv2
import numpy as np
from t1_pixel_evidence03 import classify, crop

APP = Path(__file__).resolve().parent
CONFIG = APP/'recognition/battle_skills_np03_20261110_candidate/np-candidate.json'


def rgb_file(path):
    raw = Path(path).read_bytes()
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('unreadable_original_frame')
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def remove_gauge_edge(region, *, roi, band, threshold=140):
    mask = (cv2.cvtColor(region, cv2.COLOR_RGB2GRAY) >= threshold).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    removed = []
    for component in range(1, count):
        x, y, w, h, area = map(int, stats[component])
        top = y + roi[1]
        if h <= 4 and band[0] <= top and top + h <= band[1]:
            mask[labels == component] = 0
            removed.append(dict(roi_original_xyxy=[x+roi[0], top, x+w+roi[0], top+h], pixels=area))
    return np.repeat((mask*255)[:, :, None], 3, axis=2), removed


def trim(mask):
    y,x=np.where(mask)
    return mask[y.min():y.max()+1,x.min():x.max()+1] if len(x) else None


def visible_number(region, references, *, threshold, roi, ignored_y=None):
    mask=cv2.cvtColor(region,cv2.COLOR_RGB2GRAY)>=threshold
    if ignored_y:mask[max(0,ignored_y[0]-roi[1]):max(0,ignored_y[1]-roi[1])]=False
    answer=dict(value=None,reason='numeric_ink_missing',glyphs=[])
    if not mask.any():return answer
    if mask[0].any() or mask[-1].any() or mask[:,0].any() or mask[:,-1].any():
        return dict(answer,reason='numeric_ink_clipped')
    columns=np.flatnonzero(mask.any(axis=0))
    groups=np.split(columns,np.flatnonzero(np.diff(columns)>1)+1)
    token=[]
    for columns in groups:
        x,x2=int(columns[0]),int(columns[-1]+1)
        component=trim(mask[:,x:x2]);h,w=component.shape;scores={}
        for label,ref in references:
            if ref is None or abs(w/h-ref.shape[1]/ref.shape[0])>.22:continue
            resized=cv2.resize(ref.astype('uint8'),(w,h),interpolation=cv2.INTER_NEAREST)>0
            score=float(np.logical_and(component,resized).sum()/max(1,np.logical_or(component,resized).sum()))
            scores[label]=max(score,scores.get(label,0))
        scores=sorted(((score,label) for label,score in scores.items()),reverse=True)
        known=scores and scores[0][0]>=.90 and (len(scores)==1 or scores[0][0]-scores[1][0]>=.05)
        answer['glyphs'].append(dict(roi=[x,0,x2,len(mask)],scores=scores,value=scores[0][1] if known else None))
        if not known:return dict(answer,reason='unknown_or_ambiguous_numeric_glyph')
        token.append(str(scores[0][1]))
    token=''.join(token)
    if not re.fullmatch(r'(?:0|[1-9][0-9]*)',token) or len(token)>3:
        return dict(answer,reason='incomplete_or_invalid_number',token=token)
    return dict(answer,value=int(token),reason='visible_numeric_ink_candidate',token=token)


class NpDigitsPixels03:
    def __init__(self, config=CONFIG):
        self.path = Path(config)
        self.meta = json.loads(self.path.read_text(encoding='utf8'))
        self.glyphs = [(int(label), rgb_file(self.path.parent/item['file']))
                       for label, item in self.meta['digits'].items()]
        variants=self.meta.get('digit_variants',[])
        glyphs=self.glyphs+[(item['label'],rgb_file(self.path.parent/item['file'])) for item in variants]
        entries=[dict(item,label=int(label)) for label,item in self.meta['digits'].items()]+variants
        self.visible_glyphs={}
        for scene,profile in self.meta['scene_profiles'].items():
            bank=[];ignored=profile.get('ignored_y')
            for item,(_,rgb) in zip(entries,glyphs):
                mask=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)>=140
                top=(item.get('source_roi') or [0,1351-mask.shape[0]])[1]
                if ignored:mask[max(0,ignored[0]-top):max(0,ignored[1]-top)]=False
                bank.append((item['label'],trim(mask)))
            self.visible_glyphs[scene]=bank
        self.units = {scene: {key: rgb_file(self.path.parent/file)
                             for key, file in profile['unit_files'].items()}
                      for scene, profile in self.meta['scene_profiles'].items()}

    def analyze(self, path, frame_id=None, *, battle_visible, scene='battle_attack_marker'):
        rgb = rgb_file(path)
        if list(rgb.shape[1::-1]) != self.meta['size']:
            raise ValueError('np_native_size_mismatch')
        frame_sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        profile=self.meta['scene_profiles'][scene]
        threshold = profile['segmentation_threshold']
        result = dict(frame_id=frame_id, frame_sha256=frame_sha, values={}, evidence={}, accepted=False)
        for key, rule in self.meta['fields'].items():
            ignored=profile.get('ignored_y')
            if ignored:
                region=crop(rgb,rule['unit_roi']);reference=self.units[scene][key]
                keep=np.ones(region.shape[:2],bool)
                keep[max(0,ignored[0]-rule['unit_roi'][1]):max(0,ignored[1]-rule['unit_roi'][1])]=False
                a=region[keep].astype(float).ravel();b=reference[keep].astype(float).ravel()
                score=float(np.corrcoef(a,b)[0,1]) if a.std()>0 and b.std()>0 else 0.
                mae=float(np.abs(a-b).mean())
                unit=dict(value=True if score>=.97 and mae<=15 else None,
                    reason='percent_unit_visible_strip',hits=[dict(label=True,score=score,mae=mae)],ignored_y=ignored)
                cleaned,removed=crop(rgb,rule['roi']),[]
            else:
                unit = classify(crop(rgb, rule['unit_roi']), [(True, self.units[scene][key])])
                cleaned, removed = remove_gauge_edge(crop(rgb, rule['roi']), roi=rule['roi'],
                                                    band=rule['gauge_edge_y'], threshold=threshold)
            number = visible_number(cleaned,
                self.visible_glyphs[scene],threshold=threshold if ignored else 140,roi=rule['roi'],ignored_y=ignored)
            if battle_visible is not True or unit['value'] is not True:
                number = dict(number, value=None, reason='battle_or_percent_unit_not_visible')
            evidence = dict(number, roi_original_xyxy=rule['roi'], unit=unit,
                            scene_profile=scene, segmentation_threshold=threshold, glyph_threshold=140,
                            removed_gauge_components=removed,
                            removed_pixel_count=sum(item['pixels'] for item in removed),
                            ignored_y=ignored,method='fixed_gauge_band_visible_ink_column_groups',
                            frame_id=frame_id, frame_sha256=frame_sha)
            result['values'][key] = evidence['value']
            result['evidence'][key] = evidence
        return result
