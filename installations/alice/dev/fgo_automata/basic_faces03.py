"""Atlas references for the existing Team/Support feature matcher, candidates only."""
from pathlib import Path
import json,hashlib
import cv2,numpy as np
from support_vision import read_image
ASSETS=Path(__file__).parent/'recognition/basic_faces03'
VERSION='basic-faces03-1'

def references(sift):
    result=[]
    for entry in json.loads((ASSETS/'manifest.json').read_bytes())['entries']:
        if entry['variant']=='equipFace':continue
        p=ASSETS/entry['file']
        if hashlib.sha256(p.read_bytes()).hexdigest()!=entry['sha256']:raise ValueError('basic_face_asset_changed')
        im=read_image(p);kp,des=sift.detectAndCompute(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY),None)
        if des is not None:result.append((dict(entry,file=str(p)),kp,des))
    return result

def match_face(region,sift,matcher,refs):
    if region is None:return dict(value=None,reason='incomplete_face_ROI',scores=[])
    kp,des=sift.detectAndCompute(cv2.cvtColor(region,cv2.COLOR_BGR2GRAY),None);scores={}
    if des is not None:
        for entry,rkp,rd in refs:
            pairs=matcher.knnMatch(rd,des,k=2)
            good=[p[0] for p in pairs if len(p)==2 and p[0].distance<.7*p[1].distance];count=0
            if len(good)>=4:
                _,mask=cv2.findHomography(np.float32([rkp[x.queryIdx].pt for x in good]),np.float32([kp[x.trainIdx].pt for x in good]),cv2.RANSAC,3)
                count=int(mask.sum()) if mask is not None else 0
            identity=entry['atlas_id']
            if count>scores.get(identity,{}).get('inliers',-1):scores[identity]=dict(atlas_id=identity,inliers=count,reference=entry['file'])
    ranked=sorted(scores.values(),key=lambda x:x['inliers'],reverse=True)
    value=ranked[0]['atlas_id'] if len(ranked)>1 and ranked[0]['inliers']>=12 and ranked[0]['inliers']-ranked[1]['inliers']>=8 else None
    return dict(value=value,scores=ranked,reason='Atlas_face_SIFT_RANSAC_candidate' if value else 'features_missing_or_ambiguous',accepted=False)
