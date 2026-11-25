"""Continuous-source offline critical replay, with explicit manual card windows.

Actor/windows and damage ROIs are annotations, not automatically inferred.
YOLO detects the damage-side CRITICAL popup. Colour is a candidate feature;
neither absence nor red/blue/white can emit confirmed noncritical here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time


def colour_candidates(bgr, box):
    import cv2
    import numpy as np
    x1,y1,x2,y2 = box
    roi = bgr[y1:y2,x1:x2]
    if not roi.size: return dict(available=False)
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    h,s,v = [hsv[:,:,i] for i in range(3)]
    # Proportions include background/effects/WEAK; this is NOT digit segmentation.
    masks = dict(gold=(h>=15)&(h<=40)&(s>=70)&(v>=150),
                 red_or_orange=((h<=18)|(h>=170))&(s>=90)&(v>=130),
                 blue=(h>=90)&(h<=135)&(s>=65)&(v>=110),
                 white=(s<=55)&(v>=205))
    return dict(available=True, method='unsegmented_manual_damage_roi_hsv_candidate_only',
                ratios={k:float(np.mean(mask)) for k,mask in masks.items()})


def replay(annotation_path, weights, model_manifest, directory, device='0'):
    import cv2
    import av
    import numpy as np
    from PIL import Image, ImageDraw
    from yolo_detector import LocalYoloDetector
    annotation_path, directory = Path(annotation_path), Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    annotation = json.loads(annotation_path.read_text(encoding='utf-8'))
    video = Path(annotation['source_video'])
    digest = hashlib.sha256(video.read_bytes()).hexdigest()
    if digest != annotation['source_sha256']: raise ValueError('Original source hash mismatch')
    metadata = json.loads(Path(model_manifest).read_text(encoding='utf-8'))
    detector = LocalYoloDetector(weights, metadata, confidence=.60, device=device)
    detector.predict(Image.new('RGB',(1280,720)))  # Warm-up is excluded, recorded separately.
    capture = av.open(str(video))
    records, cards, costs, times = [], {}, [], []
    frame_id = 0
    try:
        for decoded in capture.decode(video=0):
            start = time.perf_counter()
            original = decoded.to_ndarray(format='bgr24')
            if decoded.pts is None: raise ValueError('Source presentation timestamp missing')
            stamp = float(decoded.pts * decoded.time_base * 1000)
            if times and stamp < times[-1]: raise ValueError('Source presentation timestamp reversed')
            times.append(stamp)
            image = cv2.resize(original,(1280,720))
            prediction = detector.predict(Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)))
            detections = prediction['detections']
            window = next((w for w in annotation['cards'] if w['start_ms'] <= stamp <= w['end_ms']),None)
            popups = []
            if window:
                # Reject permanent bottom CRITICAL and probability labels. The
                # broad damage area below is a manually reviewed video geometry.
                for d in detections:
                    x1,y1,x2,y2 = d['xyxy']
                    if d['label']=='critical_damage_popup' and 100<=x1<x2<=1150 and 120<=y1<y2<=540:
                        popups.append(d)
                position = window['position']
                card = cards.setdefault(position, dict(position=position,actor_id=window['actor_id'],
                    kind=window['kind'],human_actual=window['actual_critical'],
                    candidate_actual=None,confirmed_actual=None,frames=0,popup_frames=0,
                    first_popup_ms=None,first_candidate_ms=None,colour_features=[],
                    binding_source='manual_video_annotation'))
                card['frames'] += 1
                if popups:
                    card['popup_frames'] += 1
                    if card['first_popup_ms'] is None: card['first_popup_ms']=stamp
                    # Require two distinct popup frames, still only experimental.
                    if card['popup_frames'] >= 2 and stamp > card['first_popup_ms']:
                        card['candidate_actual']=True
                        if card['first_candidate_ms'] is None: card['first_candidate_ms']=stamp
                damage = window['damage_window_ms']
                features = colour_candidates(image,window['damage_roi']) if damage[0]<=stamp<=damage[1] else None
                if features: card['colour_features'].append(features['ratios'])
            else: features = None
            elapsed=(time.perf_counter()-start)*1000
            costs.append(elapsed)
            records.append(dict(frame_id=frame_id,source_ms=stamp,source_pts=decoded.pts,
                source_time_base=str(decoded.time_base),
                position=window['position'] if window else None,
                actor_id=window['actor_id'] if window else None,
                binding_source='manual_video_annotation' if window else None,
                detections=detections,damage_popup_candidates=popups,colour_candidates=features,
                processing_ms=elapsed,source='experimental_vision',actual_critical=None,
                sl_allowed=False,game_actions=0))
            if popups and cards[window['position']]['popup_frames'] in (1,2):
                preview=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB));draw=ImageDraw.Draw(preview)
                for popup in popups:draw.rectangle(popup['xyxy'],outline='lime',width=2)
                preview.save(directory/('popup-%d-%d.png'%(window['position'],frame_id)))
            frame_id += 1
    finally: capture.close()
    for card in cards.values():
        rows=card.pop('colour_features')
        card['colour_roi_mean_ratios']={k:float(np.mean([r[k] for r in rows])) for k in rows[0]} if rows else {}
        card['outcome']='candidate_matches' if card['candidate_actual'] is card['human_actual'] else 'unknown_abstention'
        card['reason']='experimental_popup_positive' if card['candidate_actual'] is True else 'no_validated_negative_classifier'
    summary=dict(schema_version='critical-video-replay-1',source_video=str(video),source_sha256=digest,
        frame_count=frame_id,first_source_ms=times[0],last_source_ms=times[-1],
        max_source_gap_ms=max(b-a for a,b in zip(times,times[1:])),
        repeated_source_timestamps=sum(b==a for a,b in zip(times,times[1:])),
        cards=list(cards.values()),observed_card_positions=sorted(cards),third_card='not_observed',
        processing_ms=dict(mean=float(np.mean(costs)),p95=float(np.percentile(costs,95)),maximum=max(costs)),
        independent_sequences=1,training_source_overlap=True,
        limitation='Same-source experiment; manual windows/actor/ROI; no independent accuracy, no runtime binding, no negative decision.',
        close_latency_ms=None,recovery_verified=False,sl_allowed=False,game_actions=0)
    (directory/'frames.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    (directory/'annotation.json').write_text(json.dumps(annotation,ensure_ascii=False,indent=2),encoding='utf-8')
    (directory/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--annotation',required=True);parser.add_argument('--weights',required=True)
    parser.add_argument('--manifest',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--device',default='0')
    args=parser.parse_args()
    replay(args.annotation,args.weights,args.manifest,args.output,args.device)
