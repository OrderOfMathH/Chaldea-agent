"""Shared ready/CD pixel candidates; no capture, action or production registration.

Ready uses a positively calibrated complete button. CD uses the visible Japanese
prefix and Maa's green-masked digit bank, including coverage of the whole number.
Callers supply the current page's calibrated ROIs; hidden menus are not pages.
"""
from pathlib import Path
import cv2,numpy as np
from t1_pixel_evidence03 import classify,crop


def read_rgb(path):
    image=cv2.imdecode(np.frombuffer(Path(path).read_bytes(),np.uint8),cv2.IMREAD_COLOR)
    if image is None:raise ValueError('skill_image_unreadable')
    return cv2.cvtColor(image,cv2.COLOR_BGR2RGB)


def green_digit_bank(folder,scale=1.):
    """Maa templates are at 1280x720; scale is explicit, never guessed."""
    result=[]
    for digit in range(10):
        ref=read_rgb(Path(folder)/(str(digit)+'.png'))
        mask=(np.any(ref!=[0,255,0],axis=2)*255).astype('uint8')
        gray=cv2.cvtColor(ref,cv2.COLOR_RGB2GRAY)
        if scale!=1.:
            gray=cv2.resize(gray,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            mask=cv2.resize(mask,(gray.shape[1],gray.shape[0]),interpolation=cv2.INTER_NEAREST)
        result.append((digit,gray,mask))
    return result


def text_reference(rgb):
    """Retain the whole bright neutral glyph and its dark outline."""
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    neutral=rgb.max(axis=2).astype(int)-rgb.min(axis=2).astype(int)<55
    ink=((gray>=140)&neutral).astype('uint8')*255
    mask=cv2.dilate(ink,np.ones((3,3),np.uint8))
    return gray,mask


def masked_score(region,ref,mask):
    gray=cv2.cvtColor(region,cv2.COLOR_RGB2GRAY)
    h,w=ref.shape
    if h>gray.shape[0] or w>gray.shape[1] or not np.any(mask):
        return dict(score=-1.,rect=None)
    scores=cv2.matchTemplate(gray,ref,cv2.TM_CCOEFF_NORMED,mask=mask)
    scores=np.nan_to_num(scores,nan=-1.,posinf=-1.,neginf=-1.)
    _,score,_,(x,y)=cv2.minMaxLoc(scores)
    return dict(score=float(score),rect=[x,y,x+w,y+h])


def read_cd_number(region,bank,*,minimum=.85,margin=.12):
    """Read one/two complete digits, never accept a matched part of a number.

    The .85 masked-digit floor is calibrated on the retained Maa JP screenshot;
    it is a separate candidate algorithm, not the existing full-color .97 rule.
    """
    gray=cv2.cvtColor(region,cv2.COLOR_RGB2GRAY);hits=[]
    for digit,ref,mask in bank:
        h,w=ref.shape
        if h>gray.shape[0] or w>gray.shape[1]:continue
        scores=cv2.matchTemplate(gray,ref,cv2.TM_CCOEFF_NORMED,mask=mask)
        scores=np.nan_to_num(scores,nan=-1.,posinf=-1.,neginf=-1.)
        ys,xs=np.where(scores>=minimum)
        for y,x in zip(ys,xs):
            hits.append(dict(digit=digit,score=float(scores[y,x]),rect=[int(x),int(y),int(x+w),int(y+h)]))
    hits.sort(key=lambda h:h['score'],reverse=True);chosen=[]
    for hit in hits:
        x,y,x2,y2=hit['rect']
        if any(max(0,min(x2,c['rect'][2])-max(x,c['rect'][0]))>min(x2-x,c['rect'][2]-c['rect'][0])*.4 for c in chosen):continue
        chosen.append(hit)
    answer=dict(value=None,hits=chosen,minimum=minimum,margin=margin,reason='CD_digits_missing_or_incomplete')
    if not 1<=len(chosen)<=2:return answer
    for hit in chosen:
        x,y,x2,y2=hit['rect'];competitors=[]
        for digit,ref,mask in bank:
            if digit==hit['digit']:continue
            # Compare competing glyphs only around the same physical character.
            local=region[max(0,y-2):min(region.shape[0],y2+2),max(0,x-3):min(region.shape[1],x2+3)]
            competitors.append(masked_score(local,ref,mask)['score'])
        if competitors and hit['score']-max(competitors)<margin:
            return dict(answer,reason='CD_digit_ambiguous')
    covered=np.zeros(gray.shape,np.uint8)
    for hit in chosen:
        x,y,x2,y2=hit['rect'];covered[y:y2,x:x2]=1
    neutral=region.max(axis=2).astype(int)-region.min(axis=2).astype(int)<55
    raw_ink=((gray>=170)&neutral).astype('uint8')
    _,components,stats,_=cv2.connectedComponentsWithStats(raw_ink,8)
    ink=np.zeros(gray.shape,bool)
    # The retained JP number field intersects icon rims at its edges. Keep
    # interior character-sized components and every matched glyph's ink; rim
    # fragments are not additional digits. A native ROI still needs validation.
    for index,(x,y,w,h,area) in enumerate(stats[1:],1):
        interior=x>0 and y>0 and x+w<gray.shape[1] and y+h<gray.shape[0]
        if interior and w>=3 and h>=4:ink|=components==index
    ink|=(raw_ink>0)&(covered>0)
    coverage=float((ink&(covered>0)).sum()/max(1,ink.sum()))
    answer['ink_coverage']=coverage
    if coverage<.98:return dict(answer,reason='unexplained_CD_numeric_ink')
    ordered=sorted(chosen,key=lambda h:h['rect'][0]);token=''.join(str(h['digit']) for h in ordered)
    if token.startswith('0'):return dict(answer,reason='CD_not_positive_or_leading_zero')
    return dict(answer,value=int(token),reason='positive_complete_CD_digits')


def read_skill_state(rgb,*,page_visible,button_roi,ready_templates,
                     cd_label_roi,cd_label_reference,cd_number_roi,digit_bank):
    """Return ready/enabled/cooldown leaves for one physical skill button.

    This does not bind a servant/action, infer target effects, or accept input.
    A ready reference includes the entire icon and the cooldown overlay area.
    """
    empty=dict(ready=None,enabled=None,cooldown=None,accepted=False)
    if page_visible is not True:return dict(empty,reason='skill_page_not_visible')
    ready=classify(crop(rgb,button_roi),[(True,r) for r in ready_templates])
    label=masked_score(crop(rgb,cd_label_roi),*cd_label_reference)
    number=read_cd_number(crop(rgb,cd_number_roi),digit_bank)
    cd_positive=label['score']>=.85
    diagnostics=dict(ready=ready,cd_label=label,cd_number=number,
        roi_original_xyxy=dict(button=button_roi,cd_label=cd_label_roi,cd_number=cd_number_roi))
    if ready['value'] is True and cd_positive:
        return dict(empty,reason='conflicting_ready_and_CD_pixels',diagnostics=diagnostics)
    if cd_positive:
        return dict(empty,ready=False,enabled=False,cooldown=number['value'],
            reason='positive_CD_label',diagnostics=diagnostics)
    if ready['value'] is True:
        return dict(empty,ready=True,enabled=True,reason='positive_complete_ready_button',diagnostics=diagnostics)
    return dict(empty,reason='ready_and_CD_not_observed',diagnostics=diagnostics)
