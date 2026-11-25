"""Optional external-runtime YOLO boxes adapter; never infers battle outcomes.

The model must already exist locally and match a reviewed manifest. No fallback
weights/downloads. Import ultralytics only in a dedicated modern Python runtime.
"""
import hashlib
import math
from pathlib import Path


def normalize_boxes(result, expected_names):
    names = {int(k):v for k,v in result.names.items()} if isinstance(result.names,dict) else dict(enumerate(result.names))
    expected = {int(k):v for k,v in expected_names.items()}
    if names != expected:
        raise ValueError('Model classes differ from reviewed manifest')
    if result.boxes is None:
        return []
    coords = result.boxes.xyxy.cpu().tolist()
    confidences = result.boxes.conf.cpu().tolist()
    classes = result.boxes.cls.cpu().tolist()
    if not len(coords) == len(confidences) == len(classes):
        raise ValueError('Unaligned detector output')
    detections = []
    for box,confidence,index in zip(coords,confidences,classes):
        if len(box)!=4 or not all(type(x) in (int,float) and math.isfinite(x) for x in box):
            raise ValueError('Invalid detection geometry')
        if not (0 <= box[0] < box[2] and 0 <= box[1] < box[3]):
            raise ValueError('Invalid detection bounds')
        if type(confidence) not in (int,float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError('Invalid detection confidence')
        if type(index) not in (int,float) or not math.isfinite(index) or index != int(index) or int(index) not in expected:
            raise ValueError('Unknown detection class')
        detections.append(dict(label=expected[int(index)],confidence=confidence,xyxy=box))
    return detections


class LocalYoloDetector:
    def __init__(self, weights, manifest, confidence=0.5, device='cpu'):
        path = Path(weights)
        if not path.is_file():
            raise ValueError('Reviewed local FGO model weights are missing')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != manifest.get('weights_sha256') or not manifest.get('names'):
            raise ValueError('Weights or classes lack matching provenance')
        if type(confidence) not in (int,float) or not 0 < confidence <= 1:
            raise ValueError('Explicit confidence required')
        from ultralytics import YOLO
        self.model = YOLO(str(path),task='detect')
        self.manifest, self.digest = manifest, digest
        self.confidence, self.device = confidence, device

    def predict(self, image):
        if image is None or isinstance(image,(str,Path)):
            raise ValueError('Pass one captured local image object, not a URL or stream')
        results = self.model.predict(source=image,stream=False,verbose=False,
                                     conf=self.confidence,device=self.device,save=False)
        if len(results) != 1:
            raise ValueError('Exactly one captured frame required')
        return dict(source='yolo_boxes_unverified',weights_sha256=self.digest,
                    detections=normalize_boxes(results[0],self.manifest['names']),
                    battle_result=None)
