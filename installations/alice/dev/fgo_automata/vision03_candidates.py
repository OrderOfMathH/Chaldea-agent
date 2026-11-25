"""Offline visual candidates. No clock creation, device import or action dispatch.

Scores are raw correlations, never calibrated confidence. Context is routing,
not an observation. A template match cannot establish a current party binding.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

VERSION = 'vision03-candidates-1'
FIELDS = ('scene', 'battle_context', 'party_slots', 'cards', 'skills', 'hp', 'np',
          'enemy', 'attack_result', 'mystic_code', 'support_list')
CONTEXT = ('session_id', 'quest_attempt_id', 'identity_generation', 'card_generation')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def leaf(value=None, reason='unsupported', score=None, evidence_id=None):
    return dict(value=value, reason=reason, raw_score=score, confidence=None,
                evidence_id=evidence_id, status='candidate' if value is not None else 'unknown')


def numeral_candidate(patch, references, minimum=.92, margin=.06):
    """Compare COMPLETE tightly cropped white numerals, never search a substring.

    References are reviewed whole-number masks keyed by integer. This is a
    primitive for HP/support levels, NOT a ready general OCR reader. Callers
    must locate the numeric-only ROI, keep 70/90/100 etc in the competing bank,
    and validate region/font/layout independently. No bank means unknown.
    """
    import cv2
    import numpy as np
    def mask(image):
        if image.ndim == 3:
            hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
            binary = (hsv[:,:,1] < 95) & (hsv[:,:,2] > 150)
        else: binary = image > 150
        ys,xs = np.where(binary)
        if len(xs) < 8: return None, 'empty_glyph'
        if xs.min()==0 or ys.min()==0 or xs.max()==binary.shape[1]-1 or ys.max()==binary.shape[0]-1:
            return None, 'clipped_numeral'
        return binary[ys.min():ys.max()+1,xs.min():xs.max()+1].astype('uint8'), None
    glyph,reason = mask(patch)
    if glyph is None: return dict(value=None, reason=reason, scores={})
    scores = {}
    for value, image in references.items():
        if type(value) is not int or value < 0: raise ValueError('Nonnegative integer references required')
        ref,_ = mask(image)
        if ref is None: continue
        ratio = min(glyph.shape[1]/glyph.shape[0],ref.shape[1]/ref.shape[0])/max(glyph.shape[1]/glyph.shape[0],ref.shape[1]/ref.shape[0])
        if ratio < .85: scores[value] = 0.; continue
        resized = cv2.resize(ref, (glyph.shape[1],glyph.shape[0]), interpolation=cv2.INTER_NEAREST)>0
        target = glyph>0
        scores[value] = float((target & resized).sum()/max(1,(target | resized).sum()))*ratio
    ranked = sorted(scores, key=scores.get, reverse=True)
    if len(ranked) < 2: return dict(value=None, reason='insufficient_competing_numerals', scores=scores)
    first,second = ranked[:2]; accepted = scores[first]>=minimum and scores[first]-scores[second]>=margin
    return dict(value=first if accepted else None, reason='whole_numeral_candidate' if accepted else 'ambiguous_numeral',
                scores=scores, raw_score=scores[first], margin=scores[first]-scores[second], confidence=None)


class CandidateFrame:
    def __init__(self, path, context, frame_id=None):
        from PIL import Image
        path = Path(path)
        if path.stat().st_size > 32*1024*1024:
            raise ValueError('Frame too large')
        data = path.read_bytes()
        with Image.open(path) as im:
            width, height = im.size
            if width*height > 16*1024*1024:
                raise ValueError('Frame dimensions too large')
        sha = hashlib.sha256(data).hexdigest()
        self.packet = dict(schema_version=VERSION, frame=dict(frame_id=frame_id or sha,
            sha256=sha, width=width, height=height, path=str(path.resolve())),
            context=deepcopy(context), fields={k:dict(status='unknown', value=None,
            evidence=[], verified_by=None) for k in FIELDS}, diagnostics={},
            models=dict(adapter_version=VERSION,adapter_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),
            device_dispatch=False, verified_for_execution=False,
            clock=None, freshness='not_established_offline')

    def evidence(self, key, method, model_sha=None):
        frame = self.packet['frame']
        return dict(evidence_id=digest([frame['sha256'], key, method, model_sha]),
            frame_id=frame['frame_id'], frame_sha256=frame['sha256'],
            producer_id=VERSION, method=method, model_sha256=model_sha, confidence=None)

    def cards(self, result, bank_context, aliases, reviews=None):
        """reviews are explicit per-frame annotations, NOT inferred from the plan.

        No review => raw appearance is diagnostic only. Reviews do not grant
        execution verification or selectable=true. Identity generation changes
        require a new bank binding, including after recovery/death/order change.
        """
        reviews = reviews or {}
        packet = self.packet
        same = all(k in bank_context and k in packet['context'] and
                   bank_context[k] == packet['context'][k] for k in CONTEXT)
        ev = self.evidence('cards', 'fast_card_templates', result.get('assets_sha256'))
        raw = result.get('cards', [])
        frame_bound = result.get('frame_sha256') == packet['frame']['sha256']
        valid = frame_bound and result.get('card_page_candidate') and len(raw) == 5 and [c['slot'] for c in raw] == list(range(1,6))
        cards, details = [], []
        for slot in range(1,6):
            card = raw[slot-1] if valid else {}
            review = reviews.get(slot, {})
            reviewed = review.get('frame_sha256') == packet['frame']['sha256']
            clear = reviewed and review.get('visibility') == 'clear'
            owner = aliases.get(card.get('owner')) if same and clear and review.get('ascension_resolved') is True else None
            if owner not in ['member'+str(n) for n in range(1,7)]: owner = None
            if len(set(aliases.values())) != len(aliases): owner = None
            color = card.get('color') if valid else None
            if reviewed and review.get('visibility') != 'clear': color = owner = None
            owner_reason = ('template_candidate_with_frame_review' if owner else
                'binding_generation_changed' if not same else
                'current_visibility_or_ascension_unreviewed' if not clear or not review.get('ascension_resolved') else
                'ambiguous_or_unmapped_owner')
            cards.append(dict(slot=slot, owner=owner, color=color, selectable=None))
            details.append(dict(slot=slot, owner=leaf(owner, owner_reason, evidence_id=ev['evidence_id']),
                color=leaf(color, 'template_competition' if color else 'page_frame_or_color_unknown', evidence_id=ev['evidence_id']),
                selectable=leaf(reason='seal_stun_and_selectability_not_validated'),
                appearance_owner=card.get('owner'), owner_scores=card.get('owner_scores', {}),
                color_scores=card.get('color_scores', {}), portrait_path=card.get('portrait_path'),
                entity_id=None, entity_reason='physical_card_identity_requires_01_binding'))
        packet['fields']['cards'] = dict(status='candidate' if valid else 'unknown', value=cards,
            evidence=[ev], verified_by=None)
        packet['diagnostics']['cards'] = dict(model_version='fast_cards', assets_sha256=result.get('assets_sha256'),
            identity_binding_valid=same, frame_binding_valid=frame_bound, slots=details, recognition_ms=result.get('recognition_ms'))
        packet['diagnostics']['party_slots'] = {m:leaf(reason='front_position_not_observed') for m in ['member'+str(i) for i in range(1,7)]}
        if valid:
            packet['fields']['scene'] = dict(status='candidate', value='command_cards', evidence=[ev], verified_by=None)
        return packet

    def support(self, report, expected_generation, template_manifest_sha256=None):
        """Strip unbound fields; never copy requirements or promote a row match."""
        from support_policy import KEYS, OPTIONAL_KEYS
        frame = self.packet['frame']
        self.packet['models']['support']=dict(version=report.get('schema_version'),profile=report.get('profile'),
            template_manifest_sha256=template_manifest_sha256)
        valid = (report.get('frame_sha256') == frame['sha256'] and report.get('list_generation') == expected_generation
                 and report.get('scene') == 'support_list' and report.get('region') == 'JP')
        rows, diagnostics, evidence = [], {}, []
        for row in report.get('support_rows', []):
            values, ids, leaves = {}, {}, {}
            box = row.get('box', [])
            layout_ok = len(box) == 4 and box[0] >= 0 and box[1] >= 0 and box[2] > 0 and box[3] > 0 and box[0]+box[2] <= 1280 and box[1]+box[3] <= 720
            for key in set(KEYS) | set(OPTIONAL_KEYS):
                old_id = row.get('field_evidence_ids', {}).get(key)
                old = report.get('evidence', {}).get(old_id, {})
                diag = row.get('diagnostics', {}).get(key, {})
                bound = valid and layout_ok and old.get('frame_id') == report.get('frame_id') and old.get('row_id') == row.get('row_id') and old.get('field') == key and old.get('list_generation') == expected_generation and old.get('value') == row.get('values', {}).get(key) and not diag.get('conflict')
                value = row.get('values', {}).get(key) if bound else None
                reason = 'same_frame_field_candidate' if value is not None else 'missing_or_conflicting_field_evidence'
                if not valid: reason = 'stale_frame_or_list_generation'
                if not layout_ok: reason = 'clipped_or_invalid_row_layout'
                # Full level numeral / spacing validation is still missing;
                # a matching user-labelled subcrop alone cannot distinguish 70/90/106.
                if key == 'servant_level' and value is not None:
                    value = None; reason = 'full_numeral_independent_validation_missing'
                ev = self.evidence(row.get('row_id', '')+':'+key, old.get('method') or 'unsupported', template_manifest_sha256)
                leaves[key] = leaf(value, reason, diag.get('score'), ev['evidence_id'] if value is not None else None)
                leaves[key]['source_method'] = old.get('method')
                if value is not None:
                    values[key] = value; ids[key] = ev['evidence_id']; evidence.append(ev)
            rid = row['row_id']
            rows.append(dict(row_id=rid, selectable=None, values=values, field_evidence_ids=ids))
            diagnostics[rid] = dict(fields=leaves, candidate_id=None,
                candidate_reason='row_id_is_frame_scoped_not_stable_across_refresh',
                layout=row.get('layout'), execution_ready=False)
        # Schema has max 32 references per field. Never retain dangling ids.
        if len(evidence) > 32:
            raise ValueError('support_list exceeds 06 evidence capacity; do not silently truncate')
        self.packet['fields']['support_list'] = dict(status='candidate' if valid and rows else 'unknown',
            value=dict(list_generation=expected_generation, rows=rows), evidence=evidence, verified_by=None)
        self.packet['diagnostics']['support_list'] = diagnostics
        return self.packet

    def envelope(self, capture):
        """Use an existing capture receipt unchanged. Caller/06 validates freshness.

        Archived frames lack this receipt: exporting them with a new clock is
        prohibited. Synthetic receipts are allowed only with a synthetic frame.
        No current clock is read here; epoch seconds are never converted to ms.
        """
        from codex_bridge.observation_contract import ENVELOPE, validate_shape
        frame = self.packet['frame']
        for key in ('frame_id', 'sha256', 'width', 'height'):
            if capture['frame'][key] != frame[key]: raise ValueError('Capture frame mismatch: '+key)
        if capture['binding'] != self.packet['context']: raise ValueError('Capture binding mismatch')
        result = dict(schema_version='automata-observation-envelope-1', producer=dict(module='03',
            producer_id=VERSION, adapter_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),
            fields=deepcopy(self.packet['fields']), **deepcopy(capture))
        if any(f['status']=='verified' or f['verified_by'] is not None for f in result['fields'].values()):
            raise ValueError('03 candidate adapter cannot grant verification')
        validate_shape(result, ENVELOPE)
        return result


def damage_candidates(rgb, detection, banner):
    """Reuse v4 boxes + blue digit test. No temporal fusion or close instruction."""
    from damage_trial import digit_features
    if rgb.shape[:2] != (720,1280): raise ValueError('Explicit 1280x720 viewport required')
    positive, negative, rejected = [], [], []
    for box in detection.get('detections', []):
        if box['confidence'] < .80: continue
        x1,y1,x2,y2 = box['xyxy']
        if not 100 <= x1 < x2 <= 1150 or not 140 <= y1 < y2 <= 550:
            rejected.append(dict(box=box, reason='outside_damage_region')); continue
        if box['label'] == 'critical_damage_popup': positive.append(box)
        elif box['label'] == 'normal_damage_number':
            appearance = digit_features(rgb, box['xyxy'])
            if appearance['accepted']: negative.append(dict(box=box, appearance=appearance))
            else: rejected.append(dict(box=box, reason=appearance['reason']))
    conflict = bool(positive and negative)
    ordinal = banner.get('position') if banner.get('position') in (1,2,3) and not banner.get('extra') else None
    value = None if conflict or ordinal is None else True if positive else False if negative else None
    return dict(actual_critical_candidate=value, ordinal_candidate=ordinal, conflict=conflict,
        reason='conflicting_damage_classes' if conflict else 'ordinal_unknown' if ordinal is None else
               'explicit_damage_candidate' if value is not None else 'no_supported_damage_evidence',
        positive=positive, negative=negative, rejected=rejected, banner=banner,
        model_sha256=detection.get('weights_sha256'), damage_value=None,
        physical_card_binding=None, attack_finished=None, extra_finished=None, device_dispatch=False)


def bar_palette_candidate(rgb, roi):
    """Appearance of an explicitly supplied bar-only ROI, not HP or phase OCR."""
    import cv2
    import numpy as np
    x1,y1,x2,y2 = roi; h,w = rgb.shape[:2]
    if not all(type(v) is int for v in roi) or not 0 <= x1 < x2 <= w or not 0 <= y1 < y2 <= h:
        raise ValueError('Bar ROI outside frame')
    hsv=cv2.cvtColor(rgb[y1:y2,x1:x2],cv2.COLOR_RGB2HSV)
    hue,saturation,value=[hsv[:,:,i] for i in range(3)]
    chromatic=(saturation>=100)&(value>=70)
    masks=dict(red=((hue<=10)|(hue>=170)),purple=((hue>=130)&(hue<=165)),
               blue=((hue>=95)&(hue<=125)),green=((hue>=40)&(hue<=85)))
    ratios={name:float(np.mean(mask&chromatic)) for name,mask in masks.items()}
    ranked=sorted(ratios,key=ratios.get,reverse=True)
    best,second=ranked[:2]
    accepted=ratios[best]>=.5 and ratios[best]-ratios[second]>=.15
    return dict(color_candidate=best if accepted else None,raw_pixel_ratios=ratios,
                roi=list(roi),hp=None,bar_index=None,confidence=None,
                reason='reviewed_bar_roi_appearance_only' if accepted else 'occluded_or_ambiguous_bar_color')


def attack_end_candidates(previous_banner, current_banner, ui_result, before_frame, after_frame,
                          context_before, context_after):
    """A positive command-button return AFTER an ordinal is only an end hint.

    Reuses seed UI boxes, not a new YOLO or timer. No disappearance-only success.
    Recovery/operation/generation change and frame gaps invalidate the pair.
    The weak seed detector has no execution approval; 01 must independently
    establish same-turn/target/full completion before using any end result.
    """
    keys=CONTEXT+('operation_id', 'enemy_binding_id')
    valid=all(k in context_before and k in context_after and context_before[k]==context_after[k] and context_after[k] is not None for k in keys)
    valid=valid and after_frame['sequence']==before_frame['sequence']+1 and before_frame['frame_id']!=after_frame['frame_id'] and before_frame.get('sha256') is not None and after_frame.get('sha256') is not None and before_frame['sha256']!=after_frame['sha256']
    button=[d for d in ui_result.get('detections',[]) if d['label']=='attack_button' and d['confidence']>=.80]
    after_has_banner=current_banner.get('position') in (1,2,3) or current_banner.get('extra') is True
    preceding_extra=previous_banner.get('extra') is True
    preceding_attack=previous_banner.get('position') in (1,2,3) or preceding_extra
    candidate=True if valid and button and preceding_attack and not after_has_banner else None
    return dict(attack_end_candidate=candidate,extra_end_candidate=True if candidate and preceding_extra else None,
        attack_finished=None,extra_finished=None,before_frame=deepcopy(before_frame),after_frame=deepcopy(after_frame),
        button_candidates=button,model_sha256=ui_result.get('weights_sha256'),
        reason='positive_control_return_candidate' if candidate else 'no_supported_completion_boundary',
        device_dispatch=False)


def temporal_candidates(before, after, context_before, context_after, before_frame, after_frame,
                        rgb_before=None, rgb_after=None, hud_roi=None):
    """Two-frame Break onset/ROI change only, NOT a gameplay success decision.

    Same context must include operation+enemy candidate binding supplied by 01.
    A detector miss is merely absence of a candidate, never non-Break evidence.
    """
    keys = CONTEXT + ('operation_id', 'enemy_binding_id')
    same = all(k in context_before and k in context_after and context_before[k] == context_after[k] and context_after[k] is not None for k in keys)
    ordered = (before_frame['frame_id'] != after_frame['frame_id'] and
        before_frame.get('sha256') is not None and after_frame.get('sha256') is not None and
        before_frame.get('sha256') != after_frame.get('sha256') and
        after_frame['sequence'] == before_frame['sequence']+1)
    unique = len(before.get('candidates', [])) == len(after.get('candidates', [])) == 1
    a = before.get('candidates', [{}])[0] if before.get('candidates') else {}
    b = after.get('candidates', [{}])[0] if after.get('candidates') else {}
    roi_same = a.get('search_roi') is not None and a.get('search_roi') == b.get('search_roi')
    valid = same and ordered and unique and roi_same
    onset = True if valid and a.get('present') is not True and b.get('present') is True else None
    change = None
    if valid and rgb_before is not None and rgb_after is not None and hud_roi is not None:
        import numpy as np
        if rgb_before.shape != rgb_after.shape: raise ValueError('Viewport changed')
        x1,y1,x2,y2 = hud_roi; h,w = rgb_before.shape[:2]
        if not all(type(v) is int for v in hud_roi) or not 0 <= x1 < x2 <= w or not 0 <= y1 < y2 <= h: raise ValueError('HUD ROI invalid')
        change = float(np.mean(np.abs(rgb_before[y1:y2,x1:x2].astype(float)-rgb_after[y1:y2,x1:x2].astype(float)))/255)
    return dict(schema_version='vision03-temporal-1', before_frame=deepcopy(before_frame),
        after_frame=deepcopy(after_frame), context_valid=valid, break_onset_candidate=onset,
        break_observed=None, no_break_confirmed=None, enemy_count=None, hp=None, bar_index=None,
        hud_roi=hud_roi, hud_mean_absolute_rgb_delta=change, attack_finished=None, extra_finished=None,
        template_sha256=after.get('template_sha256'),
        reason='new_popup_candidate_not_verified_event' if onset else 'missing_or_persistent_popup_is_not_negative',
        unsupported=['unique_boss_identity', 'hp_digits', 'bar_phase', 'attack_end', 'extra_end'],
        device_dispatch=False)
