"""04 offline, reviewable lineage/annotation handoff. Never imports a device API.

Outputs are additive: use a new --output directory for each revision.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT/'dev/fgo_automata'
sys.path.insert(0, str(APP))
from vision03_evaluation import legacy_catalog

ODYSSEUS = 'odysseus-20261020-whole-battle-NBB-QAB-BBQ-SL'
LOUHI = 'Louhi-upload-whole-battle'
ALIASES = {'QAB-20261020-whole-battle': ODYSSEUS,
           'BBQ-20261021-whole-battle-including-SL': ODYSSEUS,
           'NBB-20261020': ODYSSEUS, ODYSSEUS: ODYSSEUS, LOUHI: LOUHI}


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(8*1024*1024), b''): h.update(chunk)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def reference(path):
    path = Path(path).resolve()
    return dict(path=str(path), sha256=sha(path), bytes=path.stat().st_size)


def image_ref(path):
    from PIL import Image
    value = reference(path)
    with Image.open(path) as image: value['size'] = list(image.size)
    return value


def video_ref(path, family):
    import av
    path = Path(path)
    row = dict(reference(path), battle_family=family, split='regression', region='JP',
               capture_session_id=None, quest_attempt_id=None,
               original_capture_clock_identity=None, source_kind='retained_video')
    with av.open(str(path)) as video:
        stream = video.streams.video[0]
        row.update(encoded_size=[stream.width, stream.height], codec=stream.codec_context.name)
    sidecar = path.with_name('capture-times.jsonl')
    if sidecar.exists():
        times = [json.loads(line) for line in sidecar.read_text().splitlines() if line.strip()]
        row.update(sidecar=reference(sidecar), frame_count=len(times),
            source_frame_range=[times[0]['frame_id'], times[-1]['frame_id']],
            video_frame_range=[times[0]['video_frame'], times[-1]['video_frame']],
            captured_ms_range=[times[0]['captured_ms'], times[-1]['captured_ms']],
            max_source_gap_ms=max(t.get('source_gap_ms') or 0 for t in times),
            timing_scope='historical sidecar only; no host/boot proof, never fresh')
    return row


def build(output):
    output = Path(output)
    if output.exists(): raise FileExistsError('Choose a new output directory; preserve prior handoff')
    output.mkdir(parents=True)
    evidence = APP/'evidence'
    qab = evidence/'qab_latency_20261020'
    bbq = evidence/'bbq_sl_20261021'
    nbb = evidence/'nbb_break_20261020'
    capture = evidence/'sampling04_20261024/current-01'
    catalog = legacy_catalog(APP)
    old_manifest = APP/'vision_data/critical-20261019/manifest.json'
    old = read(old_manifest)
    sources = [video_ref(qab/'live/capture-original.mkv', ODYSSEUS)]
    for path in sorted(bbq.glob('live-*/recording/segment-*/capture-original.mkv')):
        sources.append(video_ref(path, ODYSSEUS))
    original_louhi = Path(old['source_video'])
    if original_louhi.exists():
        item = video_ref(original_louhi, LOUHI)
        if item['sha256'] != old['source_sha256']: raise ValueError('Original Louhi video changed')
        sources.append(item)
    else:
        sources.append(dict(path=str(original_louhi), sha256=old['source_sha256'],
            available=False, hash_status='declared_by_retained_manifest_not_reverified',
            battle_family=LOUHI, split='regression'))
    source_qab = sources[0]
    source_bbq = next(s for s in sources if 'live-01' in s['path'] and 'segment-000' in s['path'])
    qab_times = {r['video_frame']:r for r in map(json.loads,(qab/'live/capture-times.jsonl').read_text().splitlines())}
    bbq_times = {r['frame_id']:r for r in map(json.loads,(bbq/'live-01/recording/segment-000/capture-times.jsonl').read_text().splitlines())}
    manual_qab = read(qab/'manual-review.json')
    for sample in catalog['samples']:
        sample['legacy_battle_family'] = sample['battle_family']
        sample['battle_family'] = ALIASES[sample['battle_family']]
        sample.update(exhaustive=False, annotation_status='imported_partial_pending_second_review',
            region='JP', image_size=image_ref(sample['image'])['size'],
            actual_critical=None, ordinal=None, card_event_id=None, source_video_sha256=None,
            damage_value=None, target_entity_id=None, hit_id=None)
        name = sample['sample_id']
        if name.startswith('qab-'):
            vf = int(name.split('-')[1]); timing = qab_times[vf]
            sample.update(source_video_sha256=source_qab['sha256'], source_timing=timing,
                source_frame_index=timing['frame_id'], video_frame_index=vf,
                transform='decoded retained 1280x720 video to PNG; upstream recording resampled, not native pixels')
            for ordinal, label in enumerate(manual_qab['reviews'], 1):
                if label['review_video_frame_range'][0] <= vf <= label['review_video_frame_range'][1]:
                    sample.update(ordinal=ordinal, actual_critical=label['human_actual_critical'],
                        card_event_id='QAB-T4-'+str(ordinal), annotation_basis=label['proof'],
                        annotation_source=reference(qab/'manual-review.json'),
                        truth_scope='historical whole-card review; frame-local hit observability not implied')
        elif name.startswith('saber-') and name[6:].isdigit():
            fid = int(name[6:]); timing = bbq_times[fid]
            ordinal = {3084:1,3126:3,3104:2,3106:2,3108:2,3110:2}.get(fid)
            sample.update(source_video_sha256=source_bbq['sha256'], source_timing=timing,
                source_frame_index=fid, video_frame_index=timing['video_frame'],
                ordinal=ordinal, actual_critical=None if ordinal is None else ordinal!=2,
                card_event_id=None if ordinal is None else 'BBQ-live01-T5-'+str(ordinal),
                annotation_source=reference(bbq/'ACCEPTANCE.md'),
                annotation_basis='Historical manual review: gold zero with CRITICAL or positive blue ordinary zero',
                transform='decoded retained 1280x720 video to PNG; upstream recording resampled')
        elif name=='saber-command-negative':
            sample.update(source_image=reference(bbq/'before-cards.png'),
                transform=dict(crop_xyxy=[0,40,959,579], resized_to=[1280,720]),
                annotation_basis='background/card page, not an observed attack outcome')
        else:
            original = next(s for s in old['samples'] if Path(s['image']).stem==name)
            sample.update(source_video_sha256=old['source_sha256'], source_time_approx_seconds=original['approx_second'],
                source_frame_index=None, transform='legacy JPEG re-encoded PNG; exact original frame index unknown',
                source_image=reference(old_manifest.parent/original['image']),
                actual_critical=original['actual_critical'], ordinal=1 if name.startswith('first') else 2,
                card_event_id='Louhi-'+original['attack'], annotation_source=reference(old_manifest),
                annotation_basis=original['annotation'])
    catalog['model_training_families'] = [ODYSSEUS, LOUHI]
    catalog['family_aliases'] = ALIASES
    catalog['model_ancestry'] = dict(
        weights=reference(APP/'vision_models/damage-trial-20261021-v4/weights/best.pt'),
        manifest=reference(APP/'vision_models/damage-trial-20261021-v4/weights/best.manifest.json'),
        training_script=reference(ROOT/'tools/train_damage_trial.py'),
        rule='v4 and all inherited trained families are regression only; no training or threshold changes this task')
    catalog['annotation_policy'] = 'No exhaustive frame labels, no independent score; imported card truth differs from visible hit truth'
    save(output/'dataset.json', catalog)
    lineage = dict(schema_version='sampling04-lineage-1', sources=sources, aliases=ALIASES,
        merge_review=dict(status='single_reviewer_pending_second_review',
            reason='Retained NBB T3 ends T4, QAB T4 ends T5, BBQ T5 begins at same Odysseus HP 514279; live02 is same-battle SL.',
            evidence=[reference(nbb/'ACCEPTANCE.md'), reference(qab/'manual-review.json'), reference(bbq/'ACCEPTANCE.md')]),
        independent_test_battles=0, training_ancestry_policy='All ancestor-trained families excluded from validation/test',
        future_assignments=dict(train=[], validation=[], independent_test=[]),
        future_policy='Assign whole battle before capture. SL/segments/transcodes/near frames inherit family. Test use for tuning retires family.',
        seed_ui=dict(status='quarantined_unknown_source_lineage', independent_test_battles=0))
    save(output/'lineage.json', lineage)
    # New manual visible-hit labels, separate from imported whole-card truth.
    specs = [
        ('blue-zero-3106', bbq/'review/source-3106.png', ODYSSEUS, source_bbq['sha256'], bbq_times[3106],
         'BBQ-live01-T5-2', 2, 'blue', 0, False, [563,239,608,292], 'blue ordinary glyph + RESIST; 2nd Attack Buster visible'),
        ('gold-zero-3084', bbq/'review/source-3084.png', ODYSSEUS, source_bbq['sha256'], bbq_times[3084],
         'BBQ-live01-T5-1', 1, 'gold', 0, True, [434,133,484,197], 'gold zero plus explicit CRITICAL; 1st Attack Buster visible'),
        ('weak-normal-8091', old_manifest.parent/'images/second-005.jpg', LOUHI, old['source_sha256'], None,
         'Louhi-second_buster', 2, 'orange_red_weak', 8091, False, [560,388,711,443],
         'visible ordinary orange/red damage + WEAK; historical continuous attack review confirms noncritical'),
        ('qab-arts-hit2', qab/'review-vf1276.png', ODYSSEUS, source_qab['sha256'], qab_times[1276],
         'QAB-T4-2', 2, 'blue', 10645, False, [501,319,679,371], 'positive blue 10645; 2nd Attack Arts; previous hit overlaps above'),
    ]
    hits=[]
    for sid,path,family,video_hash,timing,event,ordinal,color,value,critical,box,basis in specs:
        hits.append(dict(sample_id=sid, image=image_ref(path), battle_family=family, split='regression',
            source_video_sha256=video_hash, source_timing=timing, approximate_source_seconds=6.27 if timing is None else None,
            card_event_id=event, hit_id=event+('-hit2' if sid=='qab-arts-hit2' else '-visible-hit'),
            ordinal=ordinal, screen_slot=None, physical_card_id=None, operation_id=None, target_entity_id=None,
            bbox_xyxy=box, damage_value=value, actual_critical=critical, color=color, observable=True,
            annotation_basis=basis, annotation_status='single_reviewer_pending_second_review',
            annotator='Codex visual review 2026-10-25; not an independent human second review',
            exhaustive=False, region='JP'))
    hits.append(dict(sample_id='qab-arts-occluded-previous-hit', image=image_ref(qab/'review-vf1276.png'),
        battle_family=ODYSSEUS, split='regression', source_video_sha256=source_qab['sha256'],
        source_timing=qab_times[1276], card_event_id='QAB-T4-2', hit_id='QAB-T4-2-previous-hit', ordinal=2,
        bbox_xyxy=[521,286,665,326], damage_value=None, actual_critical=None, observable=False,
        annotation_basis='Previous glyph overlaps RESIST/current hit; exact value not independently readable in this frame',
        annotation_status='single_reviewer_pending_second_review', exhaustive=False,
        target_entity_id=None, operation_id=None, physical_card_id=None))
    save(output/'visible-hit-labels.json',dict(schema_version='sampling04-visible-hits-1',labels=hits,
        labels_are_predictions=False, exhaustive=False, second_reviewer=None,
        independent_accuracy=None, temporal_ranges=dict(QAB_T4_2_video_frames=[1268,1280],
            BBQ_T5_2_source_frames_review=[3104,3110]),
        range_scope='review coverage, not exact hit onset/end; sidecars contain real capture gaps'))
    save(output/'break-event.json',dict(schema_version='sampling04-break-label-1',
        battle_family=ODYSSEUS, split='regression', source=reference(nbb/'manual-review.json'),
        before=image_ref(nbb/'before.png'), after=image_ref(nbb/'after-turn4.png'),
        manual_break=True, before_hp=395017, after_hp=663900, before_bar='purple', after_bar='red',
        before_turn=3, after_turn=4, enemy_name='オデュッセウス',
        popup_first_frame=None,popup_range=None,complete_attack=False,extra_complete=None,
        actual_critical=[None,None], annotation_status='historical_manual_partial_pending_second_review'))
    actual = read(capture/'result.json')
    labels=[]
    for seq, np2 in [(1,32),(4,47)]:
        labels.append(dict(image=image_ref(capture/'publication'/('frame-%04d.png'%seq)),
            frame_id=actual['frames'][seq-1]['frame']['frame_id'], wave=1, wave_total=1, turn=1, enemy_count=2,
            enemy_hud=[dict(name='セイバー',hp=1366794),dict(name='宮本伊織',hp=637761)],
            visible_friendly_hud=[dict(name='ヒロインXX・オルタ',hp=12724,np=45),dict(name='刑部姫',hp=14045,np=np2)],
            party_member_binding=None, full_front_line=None, skills=None,cards=None, target_popup=None,
            phase='battle_animation', matches_frozen_alice_t1=False, actual_critical=None, break_event=None,
            annotation_status='single_reviewer_pending_second_review',
            basis='Raw HUD text and animation, no plan-derived identity or results'))
    save(output/'capture-manual-review.json',dict(schema_version='sampling04-manual-capture-1',
        capture_result=reference(capture/'result.json'), labels=labels,
        family_status='unresolved_quarantined',battle_family=None,split=None,
        lineage_reason='No battle start/training ancestry; 4 adjacent frames do not establish an independent battle',
        envelope_modified=False, independent_test_battles=0, current_scene='unknown after later failed capture'))
    files=[reference(p) for p in sorted(output.glob('*.json'))]
    save(output/'manifest.json', dict(schema_version='sampling04-handoff-1', files=files,
        game_actions=0, device_dispatch=False, independent_test_battles=0,
        production_modules_modified=False, created_date='2026-10-25'))
    return dict(output=str(output), regression_samples=len(catalog['samples']), visible_hit_labels=len(hits),
                regression_families=2, independent_test_battles=0)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path)
    print(json.dumps(build(p.parse_args().output),ensure_ascii=False))
