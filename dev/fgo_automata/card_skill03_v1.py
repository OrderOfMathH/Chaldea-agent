"""Versioned saved-pixel candidates. No device, Store, model or input API.

04 normal-hand and 06 skill experiments are loaded from pinned local files.
Historical geometry is never resized to the native domain. Similarity is not
confidence calibration, a control, an entity, or an accepted observation.
"""
from pathlib import Path
from copy import deepcopy
import hashlib, importlib.util, json, time
import cv2
import numpy as np

APP = Path(__file__).resolve().parent
ROOT = APP.parents[1]
ASSETS = APP / 'recognition/card_skill03_v1/manifest.json'
VERSION = 'card-skill03-1'
PROFILE = 'alice-reference-2880x2160'

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def _dependencies():
    meta = json.loads(ASSETS.read_text(encoding='utf8'))
    for entry in meta['dependencies']:
        path = ROOT / entry['path']
        if sha(path) != entry['sha256']:
            raise ValueError('card_skill03_dependency_changed:' + entry['path'])
    return meta

def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

META = _dependencies()
hand04 = _load('_reviewed_hand04', META['hand_module'])
skill06 = _load('_reviewed_skill06', META['skill_module'])

def glyph_evidence(reference, patch, *, mode, radius, threshold, bands=1):
    """Positive complete-word shape, bidirectional coverage incl. extra ink.

    RGB only proposes location. Local binarization separates changing glow or
    background from the entire glyph; fixed per-band checks reject missing words.
    This is a new development rule, not a relaxation of the old RGB threshold.
    """
    masks = []
    for image in (reference, patch):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        if mode == 'bright':
            mask = (gray > 210).astype(np.uint8)
        else:
            mask = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        masks.append(mask)
    a, b = masks
    kernel = np.ones((2 * radius + 1, 2 * radius + 1), np.uint8)
    def cover(x, y):
        if min(x.sum(), y.sum()) < 5:
            return 0.0
        return float(min(((x > 0) & (cv2.dilate(y, kernel) > 0)).sum() / x.sum(),
                         ((y > 0) & (cv2.dilate(x, kernel) > 0)).sum() / y.sum()))
    score = cover(a, b)
    parts = [cover(x, y) for x, y in zip(np.array_split(a, bands, axis=1), np.array_split(b, bands, axis=1))]
    density = float(min(a.sum(), b.sum()) / max(1, a.sum(), b.sum()))
    return dict(present=True if score >= threshold and min(parts) >= .90 and density >= .80 else None,
                coverage=score, band_coverages=parts, density_ratio=density,
                threshold=threshold, band_threshold=.90, radius_px=radius, mode=mode)

def word_features(reference, region, expected_scale, expected_origin):
    """Complete word's distributed local descriptors; no background RGB gate.

    Deduplicate orientation copies, require both ends and all three horizontal
    bands under one near-axis affine fit. Development rule, not calibrated OCR.
    """
    sift=cv2.SIFT_create(contrastThreshold=.02)
    ka,da=sift.detectAndCompute(cv2.cvtColor(reference,cv2.COLOR_BGR2GRAY),None)
    kb,db=sift.detectAndCompute(cv2.cvtColor(region,cv2.COLOR_BGR2GRAY),None)
    result=dict(present=None,method='SIFT_complete_word_affine',unique_inliers=0)
    if da is None or db is None or len(db)<2:return result
    pairs=cv2.BFMatcher().knnMatch(da,db,k=2)
    good=[a for a,b in pairs if a.distance<.75*b.distance]
    if len(good)<10:return result
    a=np.float32([ka[m.queryIdx].pt for m in good]);b=np.float32([kb[m.trainIdx].pt for m in good])
    matrix,inliers=cv2.estimateAffinePartial2D(a,b,method=cv2.RANSAC,ransacReprojThreshold=2)
    if matrix is None:return result
    points=np.unique(np.round(a[inliers.ravel()>0],1),axis=0)
    h,w=reference.shape[:2]
    bands=[int(((points[:,0]>=i*w/3)&(points[:,0]<(i+1)*w/3)).sum()) for i in range(3)]
    span=(np.ptp(points,axis=0)/[w,h]).tolist()
    scale=float(np.hypot(matrix[0,0],matrix[1,0]));angle=float(np.degrees(np.arctan2(matrix[1,0],matrix[0,0])))
    offset=float(np.linalg.norm(matrix[:,2]-expected_origin))
    positive=len(points)>=10 and min(bands)>=2 and span[0]>=.80 and span[1]>=.45 and abs(scale/expected_scale-1)<=.05 and abs(angle)<=3 and offset<=6
    result.update(present=True if positive else None,unique_inliers=len(points),band_inliers=bands,
        span_fraction=span,scale=scale,rotation_degrees=angle,origin_error_px=offset,affine=matrix.tolist(),
        reference_inlier_points=points.tolist(),ratio_test=.75,reprojection_px=2)
    return result

class CardState03(hand04.NormalHandCandidate04):
    """analyze(path, *, previous_path=None, profile=PROFILE, frame_id=None).

    A frame-local physical token is NOT entity_id and is never persisted between
    calls. No caller can promote availability or attach a runtime owner here.
    """
    def __init__(self):
        _dependencies()
        super().__init__()

    def order_scale(self, im, item):
        scale, ref, attack = item
        area = im[1000:1700, 100:2780]
        h, w = ref.shape[:2]
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(area, ref, cv2.TM_CCOEFF_NORMED))
        if score < .80:
            return None  # localization proposal only; never grants presence
        first = glyph_evidence(ref, area[y:y+h, x:x+w], mode='bright', radius=1, threshold=.95)
        if first['present'] is not True:
            return None
        e1 = self.order.meta['entries']['first']['source_roi_original_xywh']
        e2 = self.order.meta['entries']['attack']['source_roi_original_xywh']
        ax = 100+x+round((e2[0]-e1[0])*scale)
        ay = 1000+y+round((e2[1]-e1[1])*scale)
        ah, aw = attack.shape[:2]
        region = im[ay-3:ay+ah+3, ax-3:ax+aw+3]
        if region.shape[0] < ah or region.shape[1] < aw:
            return None
        _, asc, _, (dx, dy) = cv2.minMaxLoc(cv2.matchTemplate(region, attack, cv2.TM_CCOEFF_NORMED))
        ag = glyph_evidence(attack, region[dy:dy+ah, dx:dx+aw], mode='otsu', radius=1, threshold=.95, bands=3)
        # Independent full-word feature route for changing colored glow.
        # Fixed original word template, not the known failing f6765 image.
        px,py=ax-3+dx,ay-3+dy
        features=word_features(self.order.refs['attack'],im[py-8:py+ah+10,px-8:px+aw+10],scale,[8,8])
        if not (ag['present'] is True or features['present'] is True) or asc < .80:
            return None
        return dict(scale=scale, first_proposal_ncc=score, attack_proposal_ncc=asc,
                    first_glyph=first, attack_glyph=ag, attack_word_features=features,
                    first_roi_original_xywh=[100+x, 1000+y, w, h],
                    attack_roi_original_xywh=[ax-3+dx, ay-3+dy, aw, ah])

    def analyze(self, current_path, *, previous_path=None, profile=PROFILE, frame_id=None):
        start = time.perf_counter()
        # Exact unsupported return; do not normalize 4:3 to native 16:9.
        r = super().analyze(current_path, previous_path=previous_path,
                            profile=hand04.PROFILE if profile == PROFILE else profile)
        r.update(version=VERSION, resource_manifest_sha256=sha(ASSETS), frame_id=frame_id or r['source_sha256'],
                 source_domain=PROFILE if profile == PROFILE else profile, current_clock=None,
                 inspect_operation_id=None, generations=None, accepted=False, production_accepted=False,
                 entity_binding='original_01_06_only', independent_tests=0, controls=[])
        r['schema'] = 'card-state03-1'
        r['profile'] = profile
        if r['status'] == 'unsupported':
            r['reason'] = 'native_card_state_layout_not_calibrated' if profile != PROFILE else 'exact_reference_dimensions_required'
            return r
        marker = r['order_marker']
        marker['version'] = 'card-order-marker03-glyph-2'
        selected = []
        # Badge-slot association is weaker than complete page/hand admission.
        # Positive Back + complete two-word badge in one reviewed physical ROI;
        # full scene anchors remain separately required for normal hand status.
        scene_ok = r['scene_anchors']['scene_back']['matched']
        for hit in marker['hits']:
            boxes = [hit['first_roi_original_xywh'], hit['attack_roi_original_xywh']]
            slots = []
            for c in r['cards']:
                x, y, w, h = c['roi_original_xywh']
                if all(x <= a and y <= b and a+u <= x+w and b+v <= y+h for a,b,u,v in boxes):
                    slots.append(c['screen_slot'])
            hit['physical_slot_candidates'] = slots
            if scene_ok and len(slots) == 1:
                selected.append(slots[0])
        unique = sorted(set(selected))
        selected_slot = unique[0] if len(unique) == 1 else None
        r['selected_order_candidates'] = ([dict(selected_order=1, screen_slot=selected_slot,
            source_frame_id=r['frame_id'], source_sha256=r['source_sha256'], input_receipt=None)] if selected_slot else [])
        r['selection_slot_basis']='positive_Back_and_complete_two_word_badge_within_one_reference_ROI_not_full_hand_or_entity'
        r['five_slots_complete_candidate'] = True if r['single_frame_normal_hand_appearance_candidate'] else None
        for c in r['cards']:
            slot = c['screen_slot']
            is_selected = selected_slot == slot
            normal = c['normal_full_card_appearance_candidate']
            state = 'selected' if is_selected else ('unselected_appearance_candidate' if r['normal_unselected_visual_combination'] else
                    'animation_or_occlusion_unknown' if not normal else 'unknown')
            c.update(slot=slot, owner=None, appearance_owner=None, entity_id=None,
                     observation_instance=f"{r['source_sha256']}:{slot}",
                     color=META['reference_card_colors'][str(slot)] if c['features']['ribbon']['matched'] else None,
                     color_evidence=c['features']['ribbon'], appearance_evidence=c['features']['panel'],
                     selection_state=state, selected_order=1 if is_selected else None,
                     disabled=c['unable_state']['present'], selectable=None,
                     source_frame_id=r['frame_id'], source_sha256=r['source_sha256'],
                     unknown_reasons=['owner_requires_original_identity_join', 'entity_requires_01_06_binding',
                         'no_validated_preinput_selectable_positive', 'disabled_no_match_is_not_false'] +
                         ([] if is_selected else ['no_reliable_unselected_or_selected_absence']))
        r['algorithm_ms'] = (time.perf_counter()-start)*1000
        return r

class FirstSkill03(skill06.Reader):
    """Pure first-skill evidence; no inferred ready, target selection or effect."""
    def __init__(self):
        _dependencies()
        super().__init__()

    def analyze(self, path, *, profile=PROFILE, frame_id=None):
        start=time.perf_counter();rgb,source=self.image(path)
        result=dict(version=VERSION, resource_manifest_sha256=sha(ASSETS), source=source,
            frame_id=frame_id or source['sha256'], profile=profile, source_domain=profile,
            status='unsupported', actor=None, observed_actor_slot=None, observed_skill_number=None,
            requested_scope={'kind':'static_task_scope_not_observation','actor_atlas_id':605200,'skill_number':3,'target_atlas_id':505500},
            ready=None, selected_target=None, previous_step_effect=None, target_effects=None,
            input_profile=None, current_clock=None, controls=[], accepted=False, production_accepted=False)
        if profile!=PROFILE or source['size']!=[2880,2160]:
            result['reason']='native_first_skill_layout_and_positive_ready_uncalibrated'
            return result
        panel=[580,640,2320,1510]
        portraits=[[720,900,1120,1300],[1200,900,1690,1310],[1730,900,2200,1310]]
        # Reuse 06 exact complete close + portrait checks; improve only title.
        close=self.match(rgb,'target_close',panel,threshold=.96)
        faces=[self.match(rgb,'alice_face',b,threshold=.96) for b in portraits]
        bgr=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
        ref=cv2.cvtColor(self.refs['target_header'],cv2.COLOR_RGB2BGR)
        region=bgr[730:850,1120:1800]
        _,proposal,_,(x,y)=cv2.minMaxLoc(cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED))
        h,w=ref.shape[:2]
        header=glyph_evidence(ref,region[y:y+h,x:x+w],mode='otsu',radius=2,threshold=.97,bands=11)
        header.update(proposal_ncc=proposal,roi_original_xywh=[1120+x,730+y,w,h])
        header_ok=header['present'] is True and proposal>=.80
        dialog=header_ok and close['present'] is True
        matches=[i+1 for i,f in enumerate(faces) if f['present'] is True]
        target=matches[0] if dialog and len(matches)==1 else None
        cooldown=[]
        # Historical CASE geometry ONLY. Never interpreted as plan actor slot1.
        for n,x0 in enumerate((1300,1450,1600),1):
            box=[x0,1410,x0+145,1490]
            full=self.match(rgb,'cooldown6',box,binary=True,threshold=.94)
            digit=self.digit6(rgb,box)
            value=6 if full['present'] is True and digit['value']==6 and not dialog else None
            cooldown.append(dict(case_physical_front_slot=3,skill_number=n,roi_original_xyxy=box,
                digit_candidate=digit,full_marker=full,cooldown=value,available=False if value else None,
                owner=None,reason='full_marker_and_digit_required; not_current_actor_or_effect'))
        result.update(status='candidate' if dialog else 'unknown',target_dialog_candidate=True if dialog else None,
            target_appearance=dict(atlas_id=505500 if target else None,screen_slot=target,member=None,selected=None),
            diagnostics=dict(header=header,close=close,portraits=faces),cooldown_candidates=cooldown,
            unknown_reasons=['positive_ready_source_missing','actor_requires_current_front_identity',
                'portrait_is_not_selected_target','original_skill_and_target_receipts_missing',
                'cooldown_or_NP_alone_is_not_target_effect'],
            algorithm_ms=(time.perf_counter()-start)*1000)
        if sha(path)!=source['sha256']:raise ValueError('skill_source_changed')
        return result
