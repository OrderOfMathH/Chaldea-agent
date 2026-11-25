"""Battle-family split audit and abstention-aware offline metrics (stdlib only)."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def split_audit(samples, trained_families=()):
    """SL retries/crops/exports of a battle belong to the SAME family.

    Families, source hashes and annotations are curated data, not derived from
    frame timestamps. Reject missing lineage and duplicate cross-split content.
    A trained family's reassignment cannot make it an independent test.
    """
    families, hashes, problems = defaultdict(set), defaultdict(set), []
    for sample in samples:
        sid = sample.get('sample_id', '?')
        if not sample.get('battle_family') or not sample.get('sha256'):
            problems.append(dict(sample=sid, reason='missing_lineage')); continue
        split = sample.get('split')
        if split not in ('train', 'validation', 'independent_test', 'regression'):
            problems.append(dict(sample=sid, reason='unknown_split')); continue
        family = sample['battle_family']
        families[family].add(split); hashes[sample['sha256']].add(split)
        if family in trained_families and split in ('validation', 'independent_test'):
            problems.append(dict(sample=sid, reason='model_training_contamination'))
    for kind, groups in [('battle_family', families), ('image_hash', hashes)]:
        for key, splits in groups.items():
            if len(splits) > 1: problems.append(dict(reason=kind+'_cross_split', key=key, splits=sorted(splits)))
    counts = Counter(s.get('split') for s in samples)
    return dict(valid=not problems, problems=problems, counts=dict(counts),
                independent_test_available=not problems and counts['independent_test'] > 0)


def legacy_catalog(app):
    app = Path(app)
    directory = app/'vision_data/damage-trial-20261021-v4'
    source = directory/'provenance.json'
    provenance = json.loads(source.read_text(encoding='utf-8'))
    families = {'qab':'QAB-20261020-whole-battle', 'saber':'BBQ-20261021-whole-battle-including-SL',
                'first':'Louhi-upload-whole-battle', 'second':'Louhi-upload-whole-battle'}
    samples = []
    for old in provenance['samples']:
        family = families.get(old['name'].split('-')[0])
        if family is None: raise ValueError('Unknown source family: '+old['name'])
        image = directory/'images'/old['split']/(old['name']+'.png')
        actual = sha256(image)
        if actual != old['sha256']: raise ValueError('Image provenance hash mismatch: '+str(image))
        samples.append(dict(sample_id=old['name'], battle_family=family, split='regression',
            historical_split='validation' if old['split']=='val' else old['split'],
            image=str(image.resolve()), sha256=actual, boxes=old['boxes'], source=old['source'],
            annotation_scope='legacy_partial_detection_boxes_not_exhaustive_hits',
            actual_critical=None, ordinal=None, operation_id=None, physical_card_id=None))
    return dict(schema_version='vision03-dataset-1', provenance_sha256=sha256(source),
        classes=[provenance['names'][str(i)] for i in range(2)],
        model_training_families=sorted(set(families.values())), samples=samples,
        note='Existing v4 ancestry is contaminated; regrouping is NOT new training or independent validation')


def iou(a,b):
    overlap = max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    area = (a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-overlap
    return overlap/area if area > 0 else 0


def detection_metrics(records, classes, threshold=.5):
    """Match highest-confidence predictions once; no duplicate TP inflation.

    Unmatched boxes are called unlabelled predictions unless ground truth was
    explicitly reviewed as exhaustive. Never call them false positives merely
    because a legacy annotation omitted red digits / another hit.
    """
    totals = {c:Counter() for c in classes}
    for record in records:
        for index,label in enumerate(classes):
            truth = [b[1:] for b in record['boxes'] if b[0] == index]
            predictions = sorted([d for d in record['detections'] if d['label']==label], key=lambda x:x['confidence'], reverse=True)
            used = set(); total = totals[label]; total['labelled'] += len(truth)
            for pred in predictions:
                candidates = [(iou(pred['xyxy'], box),i) for i,box in enumerate(truth) if i not in used]
                score, target = max(candidates, default=(0,None))
                if score >= threshold:
                    used.add(target); total['matched'] += 1
                else: total['false_positive' if record.get('exhaustive') is True else 'unlabelled_prediction'] += 1
            total['missed'] += len(truth)-len(used)
    result = {}
    exhaustive = bool(records) and all(r.get('exhaustive') is True for r in records)
    for label,total in totals.items():
        labelled = total['labelled']; matches = total['matched']; denom = matches+total['false_positive']
        result[label] = dict(total, labelled_box_recall=matches/labelled if labelled else None,
            precision=matches/denom if exhaustive and denom else None)
    return dict(iou_threshold=threshold, classes=result, exhaustive_annotations=exhaustive,
                scope='labelled_box_regression_only', independent_accuracy=None)


def binding_metrics(records):
    known = [r for r in records if type(r.get('actual_critical')) is bool]
    observed = [r for r in known if type(r.get('actual_critical_candidate')) is bool]
    bound = [r for r in observed if r.get('ordinal') is not None and r.get('ordinal_candidate') == r['ordinal']]
    exact = [r for r in bound if r['actual_critical'] == r['actual_critical_candidate']]
    count = len(known)
    return dict(labelled_frames=count, observed=len(observed), correctly_bound=len(bound),
        bound_and_class_correct=len(exact), unknown_rate=(count-len(observed))/count if count else None,
        conflict_rate=sum(bool(r.get('conflict')) for r in known)/count if count else None,
        wrong_ordinal=sum(r.get('ordinal_candidate') != r.get('ordinal') for r in observed),
        conditional_bound_accuracy=len(exact)/len(bound) if bound else None,
        physical_card_accuracy=None, independent_accuracy=None,
        scope='frame_candidates_not_temporally_fused_card_outcomes')


def model_inventory(app):
    rows=[]
    for manifest in sorted((Path(app)/'vision_models').glob('*/weights/*.manifest.json')):
        value=json.loads(manifest.read_text(encoding='utf-8'))
        weights=manifest.with_name(manifest.name.replace('.manifest.json','.pt'))
        actual=sha256(weights) if weights.exists() else None
        rows.append(dict(model_id=value.get('model_id', manifest.parents[1].name),
            manifest=str(manifest.resolve()), manifest_sha256=sha256(manifest), weights_sha256=actual,
            expected_sha256=value.get('weights_sha256'), hash_matches=actual is not None and actual==value.get('weights_sha256'),
            decision_ready=value.get('decision_ready'), scope=value.get('normal_scope', value.get('scope'))))
    return rows
