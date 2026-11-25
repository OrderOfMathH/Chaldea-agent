"""Reuse existing FastCard banks after the original single-inspect proof.

Candidate only. Never pin, select a card, create entities or default availability.
"""
from copy import deepcopy
from pathlib import Path
import time
from PIL import Image
from fast_cards import FastCardDetector
from card_appearance_join import observed_front_join,fast_bindings_for_observed_front
from inspect_continuity03_v1 import inspect_card_continuity
import battle_marker03_v1 as marker

APP=Path(__file__).resolve().parent;VERSION='inspect-cards03-1'
CONTINUITY_PIN='e20f16a3d51ac0e172a64650626c5075b4f7e26654c13f809e12a1895edd6ea1'
JOIN_PIN='63e6f9202febbc318bd9d19e37c0ef9f97cc42deabab3662fa38241710838c1d'
REVIEWED_ASSET_ALIASES={605200:'605200',505500:'505500',1001800:'1001800',205400:'205400',106500:'106500',1102200:'1102200'}

def _join_inspect_fast(fast,proof):
    """Private semantic join; it does not manufacture current name pixels."""
    current=proof['current_marker'];prior=proof['preinspect_marker'];original=proof['initial_party_proof']
    identities=observed_front_join(original,prior)
    if (fast.get('frame_id')!=current['frame_id'] or fast.get('frame_sha256')!=current['frame_sha256'] or
            current['scene']!='battle_cards' or not fast.get('card_page_candidate')):
        raise ValueError('same_current_inspect_card_pixels_required')
    rows=fast.get('cards') or []
    if len(rows)!=5 or sorted(c.get('slot',0) for c in rows)!=[1,2,3,4,5]:raise ValueError('five_current_screen_slots_required')
    aliases={'appearance-'+str(k):v for k,v in identities.items()};cards=[]
    for row in rows:
        owner=aliases.get(row.get('owner'));color=row.get('color') if row.get('color') in ('B','A','Q') else None
        cards.append(dict(slot=row['slot'],owner=owner,color=color,selectable=None,entity_id=None,
            appearance_owner=row.get('owner'),raw_candidate=deepcopy(row),
            owner_status='candidate_from_current_face_and_single_inspect_continuity' if owner else 'unknown'))
    return dict(cards=cards,identity_name_source_frame=prior['frame_id'],current_name_pixels_claimed=False,
        current_face_source_frame=current['frame_id'],current_face_source_sha256=current['frame_sha256'],
        unknown=[dict(slot=c['slot'],field=k) for c in cards for k in ('owner','color','selectable') if c[k] is None],
        physical_entities_created=False,accepted=False,production_accepted=False)

def inspect_card_candidates(runtime,frame,reader,*,inspect_operation_id,expected_code_sha256,stage='inspect_effect'):
    """Only original runtime + frame + fixed reader; no caller party/card dict."""
    started=time.perf_counter()
    if (marker.sha(__file__)!=expected_code_sha256 or marker.sha(APP/'inspect_continuity03_v1.py')!=CONTINUITY_PIN or
            marker.sha(APP/'card_appearance_join.py')!=JOIN_PIN):raise ValueError('fixed_inspect_cards_producer_required')
    with runtime.session.mutex:
        proof=inspect_card_continuity(runtime,frame,reader,inspect_operation_id=inspect_operation_id,
            expected_code_sha256=CONTINUITY_PIN,stage=stage)
        state=deepcopy(runtime._check());event=deepcopy(runtime.event)
        original=proof['initial_party_proof'];prior=proof['preinspect_marker']
        bindings=fast_bindings_for_observed_front(original,prior,REVIEWED_ASSET_ALIASES)
        # Explicit sealed independent path; never FastCardDetector's BBC default.
        detector=FastCardDetector(assets=reader.assets.folder,bindings=bindings,workers=1)
        try:
            declared={str((reader.assets.folder/e['file']).resolve()):e['sha256'] for e in reader.assets.manifest['entries']}
            if any(declared.get(str(Path(f['path']).resolve()))!=f['sha256'] for f in detector.files):
                raise ValueError('card_bank_file_not_in_sealed_manifest')
            with Image.open(frame['original_path']) as im:fast=detector.predict(im.convert('RGB'))
            fast.update(frame_id=frame['frame_id'],frame_sha256=frame['sha256'])
            result=_join_inspect_fast(fast,proof);resource_files=deepcopy(detector.files)
        finally:detector.close()
        runtime.validate_frame(frame)
        if marker.sha(frame['original_path'])!=frame['sha256'] or state!=runtime._check() or event!=runtime.event:
            raise ValueError('inspect_cards_source_or_context_changed')
        result.update(version=VERSION,continuity=proof,raw_fast=fast,resource_files=resource_files,
            base_assets_sha256=reader.assets.sha256,selected_reference_banks=bindings,
            pinned=False,device_dispatch=False,algorithm_ms=(time.perf_counter()-started)*1000,
            remaining=['current_selectability_and_unselected_hand','original_verified_entity_binding','01_fresh_effect_or_Back_admission'])
        return result
