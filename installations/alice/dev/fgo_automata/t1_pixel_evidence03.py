"""CPU pixel primitives with sealed calibration; never infers missing negatives.

All callers receive candidates. The production caller fixes CONFIG through its
resource manifest; alternate configs are an OFFLINE calibration interface only.
"""
from pathlib import Path
from copy import deepcopy
import hashlib,json,math,re
import cv2,numpy as np

APP=Path(__file__).resolve().parent
CONFIG=APP/'recognition/t1_gap03/calibration.json'
VERSION='t1-pixel-evidence03-1'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def crop(im,roi):
    if (not isinstance(roi,list) or len(roi)!=4 or any(type(x)is not int for x in roi) or
        not 0<=roi[0]<roi[2]<=im.shape[1] or not 0<=roi[1]<roi[3]<=im.shape[0]):
        raise ValueError('complete_in_bounds_xyxy_required')
    return im[roi[1]:roi[3],roi[0]:roi[2]]

def template_score(region,ref):
    """Complete template at fixed calibrated scale, NCC and absolute color."""
    if min(ref.shape[:2])<2 or ref.shape[0]>region.shape[0] or ref.shape[1]>region.shape[1] or ref.std()<1:
        return dict(score=0.,mae=None,rect=None)
    scores=np.nan_to_num(cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED),nan=-1)
    _,score,_,(x,y)=cv2.minMaxLoc(scores);h,w=ref.shape[:2]
    return dict(score=float(score),mae=float(np.abs(region[y:y+h,x:x+w].astype(float)-ref).mean()),rect=[x,y,x+w,y+h])

def classify(region,references,*,minimum=.97,margin=.03,max_mae=15):
    hits=[dict(template_score(region,im),label=label) for label,im in references]
    hits.sort(key=lambda x:x['score'],reverse=True)
    if not hits:return dict(value=None,reason='template_missing',hits=[])
    top=hits[0];competitors=[h for h in hits[1:] if h['label']!=top['label']]
    known=top['score']>=minimum and top['mae'] is not None and top['mae']<=max_mae
    if competitors and top['score']-competitors[0]['score']<margin:known=False
    return dict(value=deepcopy(top['label']) if known else None,
        reason='positive_template_candidate' if known else 'no_match_or_conflicting_labels',hits=hits)

def _mask(im,threshold):
    return (cv2.cvtColor(im,cv2.COLOR_RGB2GRAY)>=threshold).astype(np.uint8)
def _trim(mask):
    y,x=np.where(mask>0)
    return mask[min(y):max(y)+1,min(x):max(x)+1] if len(x) else None

def read_number(region,glyphs,*,threshold=200,max_digits=7,allow_commas=False):
    """Full bright-ink segmentation; every component must be explained.

    Prefix/unit are separate required anchors in the calibration rule. This
    deliberately rejects touching/clipped/unknown characters and leading zeroes.
    It does not OCR arbitrary Japanese text or resize whole screenshots.
    """
    mask=_mask(region,threshold);answer=dict(value=None,reason='numeric_ink_missing',glyphs=[])
    if not mask.any():return answer
    if mask[0].any() or mask[-1].any() or mask[:,0].any() or mask[:,-1].any():
        return dict(answer,reason='numeric_ink_clipped')
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
    boxes=sorted([list(map(int,s[:4])) for s in stats[1:] if s[4]>=2])
    # Even tiny unexplained foreground is not silently discarded as a digit.
    if sum(int(s[4]) for s in stats[1:] if s[4]<2):return dict(answer,reason='unexplained_numeric_ink')
    banks=[]
    for value,ref in glyphs:
        trimmed=_trim(_mask(ref,threshold))
        if trimmed is not None:banks.append((str(value),trimmed))
    chars=[]
    for x,y,w,h in boxes:
        component=mask[y:y+h,x:x+w];scores=[]
        for value,ref in banks:
            if abs(w/h-ref.shape[1]/ref.shape[0])>.22:continue
            resized=cv2.resize(ref,(w,h),interpolation=cv2.INTER_NEAREST)
            overlap=float(np.logical_and(component,resized).sum()/max(1,np.logical_or(component,resized).sum()))
            scores.append((overlap,value))
        scores.sort(reverse=True);known=scores and scores[0][0]>=.90 and (len(scores)==1 or scores[0][0]-scores[1][0]>=.05)
        answer['glyphs'].append(dict(roi=[x,y,x+w,y+h],scores=scores,value=scores[0][1] if known else None))
        if not known:return dict(answer,reason='unknown_or_ambiguous_numeric_glyph')
        chars.append(scores[0][1])
    token=''.join(chars)
    regex=r'(?:0|[1-9][0-9]*|[1-9][0-9]{0,2}(?:,[0-9]{3})+)' if allow_commas else r'(?:0|[1-9][0-9]*)'
    if not re.fullmatch(regex,token) or len(token.replace(',',''))>max_digits:
        return dict(answer,reason='incomplete_or_invalid_number',token=token)
    return dict(answer,value=int(token.replace(',','')),reason='complete_numeric_candidate',token=token)

def bar_fraction(region,*,hsv_lower,hsv_upper):
    """Only a fill fraction, never numerical HP or enemy identity."""
    hsv=cv2.cvtColor(region,cv2.COLOR_RGB2HSV);m=cv2.inRange(hsv,np.array(hsv_lower),np.array(hsv_upper))>0
    rows=[]
    for row in m:
        ids=np.flatnonzero(row)
        if not len(ids) or ids[0]>1 or np.any(np.diff(ids)>1):return dict(value=None,reason='fill_missing_or_discontinuous')
        rows.append(int(ids[-1])+1)
    if max(rows)-min(rows)>2:return dict(value=None,reason='bar_effect_or_occlusion')
    return dict(value=float(np.median(rows)/region.shape[1]),reason='continuous_fill_candidate',row_ends=rows)

def icon_strip(region,references,cells):
    """Calibrated complete cells including POSITIVE empty-cell references.

    Shared icons remain ambiguous lists. Unknown/overflow/no icon match never
    becomes an empty Buff list or zero stacks.
    """
    leaves=[classify(crop(region,box),references) for box in cells]
    complete=bool(leaves) and all(l['value'] is not None and not isinstance(l['value'],list) for l in leaves)
    return dict(value=[l['value'] for l in leaves if l['value']!='empty'] if complete else None,
        cells=leaves,reason='complete_visual_strip_candidate' if complete else 'hidden_ambiguous_or_unmatched_Buff_cell')

class PixelEvidence03:
    def __init__(self,config=CONFIG):
        self.path=Path(config);self.meta=json.loads(self.path.read_text(encoding='utf8'));self.hash=sha(self.path)
        self.refs={};root=self.path.parent.resolve()
        for key,e in self.meta['assets'].items():
            p=(root/e['file']).resolve()
            if not p.is_relative_to(root) or sha(p)!=e['sha256']:raise ValueError('calibration_asset_hash_or_path:'+key)
            if e['use']=='equipface' and ('/EquipFaces/' not in e.get('url','') or e.get('size')!=[150,68]):
                raise ValueError('display_art_is_not_EquipFaces')
            im=cv2.imdecode(np.frombuffer(p.read_bytes(),np.uint8),cv2.IMREAD_COLOR)
            if im is None:raise ValueError('unreadable_calibration_asset')
            if list(im.shape[1::-1])!=e['size']:raise ValueError('calibration_size_changed')
            self.refs[key]=cv2.cvtColor(im,cv2.COLOR_BGR2RGB)
        for profile in self.meta['profiles']:
            if profile['domain'] not in ('native','historical','synthetic'):raise ValueError('explicit_calibration_domain_required')
            if profile['domain']=='native' and profile['size']!=[2560,1440]:raise ValueError('native_profile_size_mismatch')
            if len(profile['anchors'])<2:raise ValueError('two_independent_page_anchors_required')
            if len({tuple(a['roi']) for a in profile['anchors']})<2:raise ValueError('duplicate_page_anchor')
            # Dependency chains must resolve to positive pattern observations;
            # cyclic/missing label guards must not become numeric evidence.
            def dependencies(key,stack=()):
                if key in stack or key not in profile['fields']:raise ValueError('invalid_field_dependency')
                for dep in profile['fields'][key].get('requires',[]):
                    if dep not in profile['fields'] or profile['fields'][dep]['kind']!='pattern':raise ValueError('positive_pattern_dependency_required')
                    dependencies(dep,stack+(key,))
            for key in profile['fields']:dependencies(key)
            for rule in profile['anchors']+list(profile['fields'].values()):
                roi=rule['roi'];crop(np.empty((profile['size'][1],profile['size'][0],3),np.uint8),roi)
                if rule['kind'] not in ('pattern','number','bar','icons'):raise ValueError('unknown_pixel_algorithm')
                for item in rule.get('templates',[]):
                    if item['asset'] not in self.refs:raise ValueError('unsealed_template')
                if rule['kind'] in ('pattern','number','icons') and not rule.get('templates'):raise ValueError('empty_template_bank')
                if rule['kind']=='pattern' and (rule.get('minimum',.97)<.97 or rule.get('margin',.03)<.03):
                    raise ValueError('calibration_cannot_lower_matching_floor')
                if rule['kind']=='number' and not rule.get('requires'):raise ValueError('numeric_label_or_context_anchor_required')
                if rule['kind']=='icons' and (not rule.get('requires') or not rule.get('cells')):raise ValueError('complete_Buff_grid_and_coverage_anchor_required')
            for anchor in profile['anchors']:
                if anchor['kind']!='pattern' or any(t['label'] is not True for t in anchor['templates']):
                    raise ValueError('page_anchor_must_be_positive_pattern')
            for sample in profile['samples']:
                p=(root/sample['file']).resolve()
                if not p.is_relative_to(root) or sha(p)!=sample['sha256']:raise ValueError('calibration_source_changed')
                im=cv2.imdecode(np.frombuffer(p.read_bytes(),np.uint8),cv2.IMREAD_COLOR)
                if im is None or list(im.shape[1::-1])!=profile['size']:raise ValueError('calibration_requires_original_full_size_samples')
            if profile['domain']=='native' and not {'positive','negative'}<={s['label'] for s in profile['samples']}:
                raise ValueError('native_positive_negative_calibration_required')
            if profile['domain']=='native' and len({s['sha256'] for s in profile['samples']})<2:
                raise ValueError('same_pixels_not_positive_and_negative_calibration')

    def _read(self,rgb,rule):
        region=crop(rgb,rule['roi']);refs=[(t['label'],self.refs[t['asset']]) for t in rule.get('templates',[])]
        if rule['kind']=='pattern':r=classify(region,refs,minimum=rule.get('minimum',.97),margin=rule.get('margin',.03))
        elif rule['kind']=='number':r=read_number(region,refs,threshold=rule.get('threshold',200),
            max_digits=rule.get('max_digits',7),allow_commas=rule.get('allow_commas',False))
        elif rule['kind']=='bar':r=bar_fraction(region,hsv_lower=rule['hsv_lower'],hsv_upper=rule['hsv_upper'])
        else:r=icon_strip(region,refs,rule['cells'])
        return dict(r,roi_original_xyxy=rule['roi'])

    def read(self,path,*,stage,frame_id,context,domain='native'):
        raw=Path(path).read_bytes();rgb=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if rgb is None:raise ValueError('unreadable_original_frame')
        rgb=cv2.cvtColor(rgb,cv2.COLOR_BGR2RGB);hsh=hashlib.sha256(raw).hexdigest()
        result=dict(version=VERSION,frame_id=frame_id,frame_sha256=hsh,size=list(rgb.shape[1::-1]),domain=domain,
            context=deepcopy(context),calibration_sha256=self.hash,values={},evidence={},profiles=[],
            accepted=False,reason='native_calibration_missing',code_implemented=True)
        profiles=[p for p in self.meta['profiles'] if p['domain']==domain and p['stage']==stage and p['size']==result['size']]
        for p in profiles:
            anchors=[self._read(rgb,a) for a in p['anchors']];qualified=all(a['value'] is not None for a in anchors)
            result['profiles'].append(dict(id=p['id'],anchors=anchors,qualified=qualified))
            if not qualified:continue
            read={key:self._read(rgb,rule) for key,rule in p['fields'].items()}
            def qualified_field(key):
                return read[key]['value'] is True and all(qualified_field(dep) for dep in p['fields'][key].get('requires',[]))
            for key,rule in p['fields'].items():
                evidence=read[key]
                if any(not qualified_field(k) for k in rule.get('requires',[])):
                    evidence=dict(evidence,value=None,reason='field_label_or_context_not_visible')
                evidence.update(frame_id=frame_id,frame_sha256=hsh,profile=p['id'],
                    evidence_id=hashlib.sha256(json.dumps([hsh,frame_id,p['id'],key,rule['roi']],
                        ensure_ascii=False,separators=(',',':')).encode('utf8')).hexdigest())
                old=result['values'].get(key)
                if key in result['values'] and old!=evidence['value']:
                    result['values'][key]=None;result['evidence'][key]=dict(reason='conflicting_profiles',value=None)
                else:result['values'][key]=evidence['value'];result['evidence'][key]=evidence
        if profiles:result['reason']='pixel_candidates' if result['values'] else 'page_anchors_unknown'
        if sha(path)!=hsh or sha(self.path)!=self.hash:raise ValueError('original_or_calibration_changed_during_read')
        return result
