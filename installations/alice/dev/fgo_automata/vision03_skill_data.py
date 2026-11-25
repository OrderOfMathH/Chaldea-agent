"""Validated offline skill-page dataset. Labels never enter the recognizer.

An annotation is a claim with provenance, not independent acceptance. Unknown
battle ancestry stays unassigned; an algorithm cannot prove family independence.
"""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from vision03_evaluation import split_audit
from vision03_skill import APP, ROOT

REVIEWED_SHA={
    't1-before':'d2d6dae503a013a15e05bea61c6408f4f3e2209e5d402827030baa0793c06ba1',
    't1-after':'c85ad60001a9cc812bd56ea1fe59989f8cc283c65c91f60acf00af2c712779ea',
    't1-five':'3fafd68ce99437205eb8048ace243fde8efcc66dfe8b4e3996de70be14812f28',
    't1-animation':'05bd258ae53fa8ea59719b76e6337cbdc3d955a84a1165f0a4514c619bb036b5',
    'qab-page':'b968fdd8f216cf8146e83181aae3b601c091d91d7ca212453764bef5f7d7a50d',
    'bbq-restored':'fb4e98d880204f6c35364195465c2c3d96fc1aa2ba8c120598eb508c55d7b3e1',
    '04-current-1':'4ffa56d8b52b5467d2aa219362b5e262848239495bc444c82c35b42fbd823fdf',
    '04-current-2':'6a1d1a35c4e4c66226f7325c29693c2c1921b9f0020446f33a802376ecb1f250',
    '04-current-3':'9545e0a566d44eed5a9ff9a6eac85c7be5a054b55483a9a26fa4896f0dd810b2',
    '04-current-4':'3011adaab2465d44f3a48b63d4919fdd967393bccce1444b039befcce46b4abc',
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def local_path(value):
    path=(ROOT/value).resolve()
    if ROOT not in path.parents:raise ValueError('Dataset path outside workspace')
    return path


def default_catalog():
    definitions=[
        ('t1-before','t1_simple_20261019/00-t1-before.png','T1-20261019-whole-battle',0,1,1,[]),
        ('t1-after','t1_simple_20261019/02-louhi-skill1-settled.png','T1-20261019-whole-battle',2,1,1,[0]),
        ('t1-five','t1_simple_20261019/10-five-skills-complete.png','T1-20261019-whole-battle',10,1,1,[0,2,3,4,5]),
        ('t1-animation','t1_simple_20261019/16-np-animation.png','T1-20261019-whole-battle',16,None,None,None),
        ('qab-page','qab_latency_20261020/before-skill-page.png','QAB-20261020-whole-battle',0,1,4,[3,4,5,6,7,8]),
        ('bbq-restored','bbq_sl_20261021/zero-fix/08-restored-scene.png','BBQ-20261021-whole-battle-including-SL',8,1,5,[5,6,8]),
    ]
    samples=[]
    for sid,relative,family,seq,wave,turn,positives in definitions:
        path=APP/'evidence'/relative
        if digest(path)!=REVIEWED_SHA[sid]:raise ValueError('Previously reviewed image changed')
        viewport=[1,40,911,552] if sid.startswith('t1') else [0,40,960,580]
        labels=dict(scene='other' if positives is None else 'battle_skill_page',wave=wave,turn=turn,
                    cooldown_marker=[None]*9 if positives is None else [i in positives for i in range(9)])
        # Empty front position is not a ready skill (absence only is annotated).
        samples.append(dict(sample_id=sid,image=str(path.relative_to(ROOT)),sha256=digest(path),
            battle_family=family,source_group=family,sequence=seq,split='regression',region='JP',viewport=viewport,
            annotation=dict(reviewer='assistant_visual_review',reviewed_on='2026-10-24',
                scope='visible_fields_only_not_independent_human_acceptance',frame_sha256=digest(path),labels=labels)))
    directory=APP/'evidence/sampling04_20261024/current-01'
    capture_file=directory/'frames.json'
    if capture_file.exists():
        for index,record in enumerate(json.loads(capture_file.read_text(encoding='utf-8')),1):
            path=directory/'publication'/record['frame']['relative_path']
            if record['frame']['sha256']!=REVIEWED_SHA.get('04-current-'+str(index)):
                raise ValueError('New 04 frame needs explicit annotation; no inherited labels')
            samples.append(dict(sample_id='04-current-'+str(index),image=str(path.relative_to(ROOT)),
                sha256=record['frame']['sha256'],frame_id=record['frame']['frame_id'],
                battle_family=None,source_group=record['receipt']['lifecycle']['capture_session_id'],
                sequence=record['frame']['sequence'],split='unassigned',region='JP',viewport=record['viewport'],
                capture_ref=dict(path=str(capture_file.relative_to(ROOT)),sha256=digest(capture_file),index=index-1),
                annotation=dict(reviewer='assistant_visual_review',reviewed_on='2026-10-25',
                    scope='visible_fields_only_not_independent_human_acceptance',frame_sha256=record['frame']['sha256'],
                    labels=dict(scene='other',wave=1,turn=1,cooldown_marker=[None]*9))))
    return dict(schema_version='vision03-skill-dataset-1',samples=samples,
                note='Old families are development regression; 04 capture family is not yet adjudicated')


def validate_catalog(catalog):
    from PIL import Image
    if catalog.get('schema_version')!='vision03-skill-dataset-1':raise ValueError('Dataset schema')
    manifest=json.loads((APP/'recognition/skill_jp_v1/manifest.json').read_text(encoding='utf-8'))
    contaminated={e['battle_family'] for e in manifest['entries']}
    source_hashes={e['source_sha256'] for e in manifest['entries']}
    known_roots={APP/'evidence/t1_simple_20261019':'T1-20261019-whole-battle',
                 APP/'evidence/qab_latency_20261020':'QAB-20261020-whole-battle',
                 APP/'evidence/bbq_sl_20261021':'BBQ-20261021-whole-battle-including-SL'}
    for entry in manifest['entries']:
        if digest(local_path(entry['source']))!=entry['source_sha256']:raise ValueError('Calibration source changed')
    samples=catalog.get('samples')
    if not isinstance(samples,list) or not samples:raise ValueError('Empty samples')
    ids=set(); groups=defaultdict(set); hashes=defaultdict(set)
    for row in samples:
        sid=row['sample_id']
        if not isinstance(sid,str) or not sid or sid in ids:raise ValueError('Duplicate or invalid sample ID')
        ids.add(sid)
        path=local_path(row['image']);actual=digest(path)
        for directory,family in known_roots.items():
            if directory in path.parents and row.get('battle_family')!=family:raise ValueError('Known battle ancestry renamed')
        if row['sha256']!=actual:raise ValueError('Frame hash mismatch: '+sid)
        annotation=row['annotation']
        if annotation['frame_sha256']!=actual or not annotation.get('reviewer') or not annotation.get('scope'):
            raise ValueError('Annotation not bound to reviewed original frame')
        labels=annotation['labels']
        if set(labels)!= {'scene','wave','turn','cooldown_marker'}:raise ValueError('Unexpected label fields')
        if labels['scene'] not in ('battle_skill_page','command_cards','target_dialog','other',None):raise ValueError('Scene label')
        for key in ('wave','turn'):
            if labels[key] is not None and (type(labels[key]) is not int or labels[key]<1):raise ValueError('HUD label')
        markers=labels['cooldown_marker']
        if len(markers)!=9 or any(v is not None and type(v) is not bool for v in markers):raise ValueError('Nine nullable physical cooldown labels required')
        if labels['scene']!='battle_skill_page' and any(v is not None for v in markers):raise ValueError('Invisible skills cannot be labelled ready/cooldown')
        if type(row['sequence']) is not int or row['sequence']<0:raise ValueError('Source sequence')
        if not row.get('source_group'):raise ValueError('Source lineage required')
        viewport=row['viewport']
        with Image.open(path) as im:w,h=im.size
        if len(viewport)!=4 or any(type(v) is not int for v in viewport):raise ValueError('Viewport')
        x1,y1,x2,y2=viewport
        if not (0<=x1<x2<=w and 0<=y1<y2<=h):raise ValueError('Viewport bounds')
        if row['region'] not in ('JP','CN','NA','TW','KR'):raise ValueError('Explicit region required')
        split=row['split']
        if split=='unassigned':
            if row.get('battle_family') is not None:raise ValueError('Assign reviewed family before partition')
        elif not row.get('battle_family'):raise ValueError('Whole battle family missing')
        if split in ('validation','independent_test'):
            if actual in source_hashes or row['battle_family'] in contaminated:raise ValueError('Calibration ancestry contamination')
            # Require a separately stored adjudication; this is auditable input, not proof generated by this tool.
            proof=row.get('lineage_review',{})
            review_path=local_path(proof.get('path',''))
            if digest(review_path)!=proof.get('sha256'):raise ValueError('Lineage review hash')
            review=json.loads(review_path.read_text(encoding='utf-8'))
            if not (review.get('reviewer') and review.get('independent_from_calibration') is True and
                    review.get('battle_family')==row['battle_family'] and row['source_group'] in review.get('source_groups',[]) and
                    actual in review.get('frame_hashes',[]) and review.get('partition')==split):
                raise ValueError('Independent family not externally adjudicated')
        groups[row['source_group']].add((row.get('battle_family'),split));hashes[actual].add(split)
        if row.get('capture_ref'):
            ref=row['capture_ref'];capture_path=local_path(ref['path'])
            if digest(capture_path)!=ref['sha256']:raise ValueError('Capture manifest changed')
            record=json.loads(capture_path.read_text(encoding='utf-8'))[ref['index']]
            if record['frame']['sha256']!=actual or record['frame']['frame_id']!=row.get('frame_id'):
                raise ValueError('Capture frame mapping mismatch')
    if any(len(v)>1 for v in groups.values()):raise ValueError('Same source group assigned multiple families/splits')
    if any(len(v)>1 for v in hashes.values()):raise ValueError('Duplicate content across splits')
    audit=split_audit([r for r in samples if r['split']!='unassigned'],contaminated)
    if not audit['valid']:raise ValueError(json.dumps(audit['problems']))
    audit['unassigned_frames']=sum(r['split']=='unassigned' for r in samples)
    audit['independent_battles']=len({r['battle_family'] for r in samples if r['split']=='independent_test'})
    return audit


def metrics(records):
    totals={k:Counter() for k in ('scene','wave','turn','cooldown_marker')}
    def scalar(key,truth,prediction):
        total=totals[key]
        if truth is None:
            total['unlabelled']+=1
            if prediction is not None:total['unlabelled_predictions']+=1
        else:
            total['labelled']+=1
            total['unknown' if prediction is None else 'correct' if prediction==truth else 'conflict']+=1
    for row in records:
        labels,pred=row['labels'],row['prediction']
        scalar('scene',labels['scene'],pred['scene'])
        for key in ('wave','turn'):scalar(key,labels[key],pred[key])
        slots={(s['front_slot']-1)*3+s['skill_slot']-1:s['cooldown_marker'] for s in pred['skills']}
        for i,truth in enumerate(labels['cooldown_marker']):
            value=slots.get(i);scalar('cooldown_marker',truth,value)
            total=totals['cooldown_marker']
            if truth is True:total['positive']+=1;total['detected' if value is True else 'missed']+=1
            if truth is False:total['negative']+=1;total['false_positive' if value is True else 'abstained_negative']+=1
    result={}
    for key,total in totals.items():
        result[key]=dict(total,unknown_rate=total['unknown']/total['labelled'] if total['labelled'] else None,
            conditional_accuracy=total['correct']/(total['correct']+total['conflict']) if total['correct']+total['conflict'] else None)
    result['note']='A missing cooldown marker abstains; no true-negative availability or skill effect is inferred. Other scene abstentions are not positive classification.'
    return result
