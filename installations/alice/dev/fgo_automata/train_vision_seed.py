"""Rebuild a tiny reviewed UI-region experiment; not a Break/critical model."""
import hashlib
import json
from pathlib import Path

from PIL import Image

ROOT=Path(__file__).resolve().parent
NAMES={0:'attack_button',1:'enemy_hp_panel',2:'battle_status'}


def build_dataset():
    target=ROOT/'vision_data/seed-20261019'
    if target.exists():raise FileExistsError('Keep the previous seed dataset as evidence')
    records=[]
    # Manual boxes reviewed against 00-t1-before and native-preflight screenshots.
    # They locate visible panels only; they do not label HP values or Break pips.
    six=[(.085,.002,.245,.125),(.255,.002,.415,.125),(.425,.002,.585,.125),
         (.005,.145,.165,.267),(.175,.145,.335,.267),(.345,.145,.505,.267)]
    three=[(.001,.002,.195,.151),(.196,.002,.393,.151),(.397,.002,.592,.151)]
    before=ROOT/'evidence/t1_simple_20261019'
    sources=[(before/('%02d-'%i+name+'.png'),'train','six',True) for i,name in
        [(0,'t1-before'),(2,'louhi-skill1-settled'),(4,'louhi-skill3-settled'),
         (6,'alice-skill1-settled'),(8,'alice-skill2-settled'),(10,'five-skills-complete')]]
    sources += [(ROOT/'evidence/live_monitor_20261019/native-preflight.png','train','three',True),
                (ROOT/'evidence/live_monitor_20261019/preflight-125404.png','val','three',True),
                (before/'16-np-animation.png','val',None,False)]
    for index,(source,split,layout,attack) in enumerate(sources):
        image=Image.open(source).convert('RGB');crop=None
        if image.size==(912,553):
            crop=(1,40,911,552);image=image.crop(crop)
        elif image.size!=(2560,1440):raise ValueError('Review new screenshot geometry before using boxes')
        boxes=[]
        if layout:
            boxes += [(1,box) for box in (six if layout=='six' else three)]
            boxes.append((2,(.600,.008,.760,.157)))
        if attack:boxes.append((0,(.805,.705,.986,.986)))
        image_folder=target/'images'/split;label_folder=target/'labels'/split
        image_folder.mkdir(parents=True,exist_ok=True);label_folder.mkdir(parents=True,exist_ok=True)
        name='seed-%02d'%index;image_path=image_folder/(name+'.png');image.save(image_path)
        lines=[]
        for kind,(x1,y1,x2,y2) in boxes:
            lines.append('%d %.6f %.6f %.6f %.6f'%(kind,(x1+x2)/2,(y1+y2)/2,x2-x1,y2-y1))
        (label_folder/(name+'.txt')).write_text('\n'.join(lines)+'\n' if lines else '',encoding='utf-8')
        records.append(dict(source=str(source.relative_to(ROOT)),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            crop=crop,image=str(image_path.relative_to(target)),split=split,annotations=boxes,
            annotation_method='Codex manual screenshot review; UI regions only'))
    config={'path':str(target),'train':'images/train','val':'images/val','names':NAMES}
    (target/'dataset.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
    # YOLO expects a YAML dataset descriptor.
    import yaml
    (target/'dataset.yaml').write_text(yaml.safe_dump(config,sort_keys=False,allow_unicode=True),encoding='utf-8')
    (target/'provenance.json').write_text(json.dumps(dict(records=records,
        limitation='9 tiny same-quest frames; near-duplicate wave3 train/val. Validation is a smoke check, not independent generalization.',
        supported=list(NAMES.values()),unsupported=['break_result','remaining_breaks','actual_critical','extra_finished']),ensure_ascii=False,indent=2),encoding='utf-8')
    return target


def train():
    import requests
    from ultralytics import YOLO
    dataset=build_dataset();base=ROOT/'vision_models/yolo11n.pt';base.parent.mkdir(exist_ok=True)
    url='https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt'
    if not base.exists():
        response=requests.get(url,timeout=90);response.raise_for_status();base.write_bytes(response.content)
    (base.with_suffix('.source.json')).write_text(json.dumps(dict(url=url,sha256=hashlib.sha256(base.read_bytes()).hexdigest()),indent=2),encoding='utf-8')
    model=YOLO(str(base))
    model.train(data=str(dataset/'dataset.yaml'),epochs=40,imgsz=640,batch=4,workers=0,device=0,
        project=str(ROOT/'vision_models'),name='ui-seed-20261019',exist_ok=False,
        pretrained=True,amp=False,plots=False,cache=False,seed=19,deterministic=True,
        fliplr=0,flipud=0,mosaic=0,translate=.03,scale=.10,degrees=0,patience=40)
    best=ROOT/'vision_models/ui-seed-20261019/weights/best.pt'
    manifest=dict(model_id='fgo-ui-seed-20261019',weights_sha256=hashlib.sha256(best.read_bytes()).hexdigest(),
        names=NAMES,purpose='experimental UI regions only',decision_ready=False,
        dataset=str(dataset/'provenance.json'),unsupported=['break_result','remaining_breaks','actual_critical','extra_finished'])
    best.with_suffix('.manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print('MODEL_MANIFEST',best.with_suffix('.manifest.json'))


if __name__=='__main__':train()
