"""Main Interlude motion; reuses frozen HOME ORB thresholds; never dispatches or commits effects."""
import time
from pathlib import Path
import cv2
import numpy as np
from main_interlude_list03_v1 import MainInterludeList03,sha,APP
from support_vision import read_image

VERSION='main-interlude-scroll03-1'
READER_PIN='2fe017f572d25f41604d6fdc5a6ebffe3a7699ec2f3004be46373df0fda547a1'
ASSETS_PIN='7ceb44aa0bcf6f4798ad2dc9d17c6c06e87e2d3b6be6a2012f70b1b649408d61'

def main_interlude_scroll_candidate(before_path,after_path,*,before_frame_id=None,after_frame_id=None):
    started=time.perf_counter()
    if sha(APP/'main_interlude_list03_v1.py')!=READER_PIN:raise ValueError('frozen_main_interlude_reader_changed')
    reader=MainInterludeList03()
    if reader.assets_sha256!=ASSETS_PIN:raise ValueError('frozen_main_interlude_assets_changed')
    before=reader.analyze(before_path,frame_id=before_frame_id)
    after=reader.analyze(after_path,frame_id=after_frame_id)
    result=dict(version=VERSION,status='unknown',scroll_effect_candidate=None,
        before=before,after=after,thumb_delta_y=None,content_motion=None,
        reason='both_main_interlude_anchors_and_positive_thumb_and_content_motion_required',
        parent_confirm_verified=False,quest_restored=None,accepted=False,device_dispatch=False)
    if before['scene']==after['scene']=='main_interlude_list' and before['resolution']==after['resolution']:
        b=before['scrollbar']['box'];a=after['scrollbar']['box'];delta=a[1]-b[1]
        result['thumb_delta_y']=delta
        images=[cv2.resize(read_image(p),(1280,720),interpolation=cv2.INTER_AREA) for p in (before_path,after_path)]
        orb=cv2.ORB_create(nfeatures=1400);mask=np.zeros((720,1280),np.uint8)
        # Reuse the bounded list-content ROI; excludes left character/MENU/scrollbar.
        # After ROI may receive those same list features higher after scrolling.
        mask[280:600,650:1218]=255;k1,d1=orb.detectAndCompute(images[0],mask)
        mask[:]=0;mask[95:600,650:1218]=255;k2,d2=orb.detectAndCompute(images[1],mask)
        motion=dict(status='unknown',before_roi_xywh=[650,280,568,320],after_search_roi_xywh=[650,95,568,505],coordinate_space='1280x720',matches=0)
        if d1 is not None and d2 is not None and len(d2)>=2:
            pairs=cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d1,d2,k=2)
            matches=[pair[0] for pair in pairs if len(pair)==2 and pair[0].distance<.7*pair[1].distance]
            motion['matches']=len(matches)
            if len(matches)>=20:
                s=np.float32([k1[m.queryIdx].pt for m in matches]);t=np.float32([k2[m.trainIdx].pt for m in matches])
                cv2.setRNGSeed(3)
                matrix,ins=cv2.estimateAffinePartial2D(s,t,method=cv2.RANSAC,ransacReprojThreshold=2)
                if matrix is not None and ins is not None:
                    selected=ins[:,0].astype(bool);count=int(selected.sum());span=np.ptp(s[selected],axis=0).tolist()
                    displacement=np.median(t[selected]-s[selected],axis=0).tolist()
                    ok=(count>=20 and count/len(matches)>=.6 and span[0]>=160 and span[1]>=40
                        and abs(matrix[0,0]-1)<=.01 and abs(matrix[0,1])<=.01
                        and abs(displacement[0])<=5 and -450<=displacement[1]<=-20)
                    motion.update(status='candidate' if ok else 'unknown',matrix=matrix.tolist(),inliers=count,
                        inlier_ratio=count/len(matches),source_span_xy=span,median_displacement_xy=displacement,
                        # Matched keypoints are image-feature evidence, not enemy/entity labels.
                        inlier_points_before_xy=s[selected].tolist(),inlier_points_after_xy=t[selected].tolist())
        result['content_motion']=motion
        if (delta>=10 and abs(a[0]-b[0])<=3 and abs(a[3]-b[3])<=5
                and motion['status']=='candidate' and before['frame_sha256']!=after['frame_sha256']):
            result.update(status='candidate',scroll_effect_candidate=True,
                reason='same_main_interlude_anchors_thumb_moves_down_and_list_content_moves_up_requires_original_swipe_receipt')
    for p,r in ((before_path,before),(after_path,after)):
        if sha(p)!=r['frame_sha256']:raise ValueError('main_interlude_scroll_original_mutated')
    result['algorithm_ms']=(time.perf_counter()-started)*1000
    return result
