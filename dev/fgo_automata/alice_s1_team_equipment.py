"""Read the equipped CE on the Team frame linked by the original selection receipt.

Returns pixel evidence only. The caller owns source, deadline, operation and STOP.
"""
import hashlib
import json

import cv2
import numpy as np

from support_vision import crop, score_template


def equipment_pixels(image, badge_box, vision):
    # Calibrated on the full, unscaled Team original f6ad00b6... (1280-wide coordinates).
    x, y, _, _ = badge_box
    area = [x-74, y+249, 198, 96]
    art = crop(image, area)
    if art is None:
        return dict(craft_essence_id=None, mlb=None, reason='team_equip_strip_outside_frame')
    face = vision.assets / 'equip/9402100.png'
    meta = json.loads(face.with_suffix('.json').read_bytes())
    data = face.read_bytes()
    if (meta['id'] != 9402100 or meta['region'] != 'JP' or
            meta['url'] != 'https://static.atlasacademy.io/JP/EquipFaces/f_94021000.png' or
            hashlib.sha256(data).hexdigest() != meta['sha256']):
        raise ValueError('team_equip_face_reference_changed')
    reference = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    hit = score_template(art, reference, (1.19, 1.21, 1.23, 1.25, 1.27))
    # Team shows the full EquipFace, while Support crops it to a narrow strip.
    # The marker is searched only inside the lower right of the matched artwork.
    result = dict(craft_essence_id=None, mlb=None, search_xywh=area, equip=hit,
                  equip_reference_sha256=meta['sha256'], reason='team_equip_face_unknown')
    if hit['box'] is None or hit['score'] < .88:
        return result
    dx, dy, w, h = hit['box']
    right = [x-74+dx+w-38, y+249+dy+h-35, 38, 35]
    marker = vision.mlb(crop(image, right))
    result.update(craft_essence_id=9402100, mlb=marker['value'], marker=marker,
                  marker_xywh=right, reason='team_equip_pixels' if marker['value'] is True
                  else 'team_equip_mlb_unknown')
    return result


def read_selected_team_equipment(raw_png, team_report, continuity, action_id, vision):
    """Use the original team's unique SUPPORT and link; never inherit list CE/MLB."""
    unknown = dict(craft_essence_id=None, mlb=None, action_id=action_id)
    if (team_report.get('scene') != 'team_confirmation' or not action_id or
            continuity.get('action_id') != action_id or continuity.get('status') != 'candidate' or
            not continuity.get('events_sha256') or not continuity.get('source_frame_sha256')):
        return dict(unknown, reason='original_team_selection_link_required')
    selected = continuity.get('selected_support') or {}
    portrait = continuity.get('portrait_link') or {}
    if (portrait.get('slot') != continuity.get('team_slot') or
            selected.get('values', {}).get('servant_id') != 205400 or
            selected.get('field_evidence_ids', {}).get('servant_id') != team_report.get('frame_sha256')):
        return dict(unknown, reason='original_selected_support_changed')
    result = read_linked_slot(raw_png, team_report, portrait, continuity['source_frame_sha256'], vision)
    return dict(result, action_id=action_id, select_events_sha256=continuity['events_sha256'])


def read_linked_slot(raw_png, team_report, portrait, before_sha256, vision):
    """Both selection hosts have checked their operation; bind the pixel read to its two images."""
    unknown = dict(craft_essence_id=None, mlb=None)
    slots = [s for s in team_report['slots'] if s.get('support') is True]
    if (team_report.get('scene') != 'team_confirmation' or len(slots) != 1 or
            portrait.get('status') != 'candidate' or portrait.get('slot') != slots[0]['slot'] or
            not before_sha256 or portrait.get('before_sha256') != before_sha256 or
            slots[0].get('atlas_id') != 205400 or
            (slots[0].get('support_evidence') or {}).get('value') is not True):
        return dict(unknown, reason='unique_linked_205400_slot_required')
    badge_box = slots[0]['support_evidence'].get('box')
    if (not isinstance(badge_box, (list, tuple)) or len(badge_box) != 4 or
            any(type(v) is not int for v in badge_box) or min(badge_box[2:]) <= 0):
        return dict(unknown, reason='current_support_badge_box_unknown')
    frame_sha = hashlib.sha256(raw_png).hexdigest()
    if frame_sha != team_report.get('frame_sha256') or portrait.get('after_sha256') != frame_sha:
        return dict(unknown, reason='team_pixels_or_identity_frame_changed')
    im = cv2.imdecode(np.frombuffer(raw_png, np.uint8), cv2.IMREAD_COLOR)
    if (im is None or list(im.shape[:2][::-1]) != team_report.get('resolution') or
            im.shape[1]*9 != im.shape[0]*16):
        return dict(unknown, reason='team_geometry_unknown')
    norm = cv2.resize(im, (1280, 720), interpolation=cv2.INTER_AREA)
    result = equipment_pixels(norm, badge_box, vision)
    return dict(result, team_sha256=frame_sha, slot=slots[0]['slot'], servant_id=205400)
