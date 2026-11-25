"""Same-video popup detector experiment; no independent validation claim.

Reuses 03's reviewed eight frames unchanged, no downloads. The validation path
deliberately points to training data and is labelled resubstitution, not a split.
"""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent


def main():
    import yaml
    from ultralytics import YOLO
    source = ROOT / 'vision_data/critical-20261019'
    data = ROOT / 'vision_data/critical-popup-experiment-20261019'
    output = ROOT / 'vision_models/critical-popup-experiment-20261019'
    if data.exists() or output.exists():
        raise FileExistsError('Preserve previous experiment; choose a new output name')
    (data / 'images').mkdir(parents=True)
    (data / 'labels').mkdir()
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    for sample in manifest['samples']:
        image = source / sample['image']
        if hashlib.sha256(image.read_bytes()).hexdigest() != sample['sha256']:
            raise ValueError('Reviewed source changed')
        shutil.copy2(image, data / 'images' / image.name)
        shutil.copy2(source / sample['label_file'], data / 'labels' / (image.stem + '.txt'))
    descriptor = dict(path=str(data), train='images', val='images', names={0:'critical_damage_popup'})
    (data / 'dataset.yaml').write_text(yaml.safe_dump(descriptor, allow_unicode=True), encoding='utf-8')
    provenance = dict(source_manifest=str(source / 'manifest.json'), independent_sequences=1,
                      evaluation='resubstitution on the same eight frames; NOT generalization',
                      decision_ready=False, noncritical_classifier=False)
    (data / 'provenance.json').write_text(json.dumps(provenance, indent=2), encoding='utf-8')
    base = ROOT / 'vision_models/yolo11n.pt'
    if not base.is_file(): raise FileNotFoundError('Use previously inspected local base weights')
    model = YOLO(str(base))
    model.train(data=str(data / 'dataset.yaml'), epochs=60, imgsz=640, batch=4,
                workers=0, device=0, project=str(ROOT / 'vision_models'), name=output.name,
                exist_ok=False, pretrained=True, amp=False, plots=False, cache=False,
                seed=19, deterministic=True, fliplr=0, flipud=0, mosaic=0,
                translate=.02, scale=.05, degrees=0, patience=60)
    best = output / 'weights/best.pt'
    metadata = dict(model_id=output.name, weights_sha256=hashlib.sha256(best.read_bytes()).hexdigest(),
                    names={0:'critical_damage_popup'}, decision_ready=False,
                    evaluation=provenance['evaluation'], noncritical_classifier=False,
                    provenance=str(data / 'provenance.json'))
    best.with_suffix('.manifest.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print(json.dumps(metadata))


if __name__ == '__main__': main()
