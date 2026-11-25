"""Experimental Break-word template candidates. Never infers non-Break or SL.

Uses the user's single screenshot sample. Requires the isolated vision runtime.
Template score is NOT calibrated confidence and target binding is NOT verified.
"""
import hashlib
import json
import math
from pathlib import Path
import time


class BreakTemplateDetector:
    def __init__(self, folder=None, threshold=.88, scales=(.6, .75, .9, 1., 1.15, 1.35, 1.6, 2.)):
        from PIL import Image
        import cv2
        import numpy as np
        self.cv2, self.np = cv2, np
        self.folder = Path(folder) if folder else Path(__file__).parent/'vision_data/break-20261020'
        manifest = json.loads((self.folder/'manifest.json').read_text(encoding='utf-8'))
        path = self.folder/'break-word.png'
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest['template_sha256']:
            raise ValueError('Break template hash mismatch')
        if type(threshold) not in (int, float) or not math.isfinite(threshold) or not 0 < threshold <= 1:
            raise ValueError('Invalid experimental template threshold')
        if (not scales or len(scales) > 16 or any(type(x) not in (int, float) or
                not math.isfinite(x) or not .25 <= x <= 4 for x in scales)):
            raise ValueError('Explicit bounded template scales required')
        rgb = np.asarray(Image.open(path).convert('RGB'))
        self.template = self.gold(rgb)
        if np.count_nonzero(self.template) < 16 or np.std(self.template) < 1:
            raise ValueError('Insufficient template text pixels')
        self.threshold, self.scales = threshold, tuple(scales)
        self.template_hash = manifest['template_sha256']

    def gold(self, rgb):
        np = self.np
        r, g, b = (rgb[:, :, i].astype('int16') for i in range(3))
        return ((r >= 150) & (g >= 145) & (b < 145) & (abs(r-g) < 115)).astype(np.uint8)*255

    def predict(self, image, rois=None):
        """PIL RGB frame + explicit optional enemy ROIs -> unverified candidates.

        Default ROI is only a bounded HUD search band, with target_ref=None.
        ROIs are search hints and never establish which enemy was broken.
        """
        started = time.monotonic()
        if not hasattr(image, 'convert'):
            raise ValueError('Pass a captured PIL image, not a path or URL')
        width, height = image.size
        if not 1 <= width*height <= 32*1024*1024:
            raise ValueError('Image size exceeds bounded detector input')
        rgb = self.np.asarray(image.convert('RGB'))
        if rois is None:
            rois = [(None, [0, 0, width, min(height, max(64, int(height*.35)))])]
        if not isinstance(rois, (tuple, list)) or not 1 <= len(rois) <= 3:
            raise ValueError('At most three explicit HUD ROIs required')
        results = []
        for target, box in rois:
            if target not in (None, 'enemy1', 'enemy2', 'enemy3'):
                raise ValueError('Invalid enemy search hint')
            if (not isinstance(box, (tuple, list)) or len(box) != 4 or
                    any(type(x) is not int for x in box) or
                    not 0 <= box[0] < box[2] <= width or not 0 <= box[1] < box[3] <= height):
                raise ValueError('ROI outside current frame')
            x1, y1, x2, y2 = box
            search = self.gold(rgb[y1:y2, x1:x2])
            best_score, best_box = None, None
            for scale in self.scales:
                h, w = self.template.shape
                w, h = max(4, int(round(w*scale))), max(4, int(round(h*scale)))
                if w > x2-x1 or h > y2-y1:
                    continue
                template = self.cv2.resize(self.template, (w, h), interpolation=self.cv2.INTER_NEAREST)
                if self.np.std(template) < 1:
                    continue
                scores = self.cv2.matchTemplate(search, template, self.cv2.TM_CCOEFF_NORMED)
                _, score, _, point = self.cv2.minMaxLoc(scores)
                if math.isfinite(score) and (best_score is None or score > best_score):
                    best_score = float(score)
                    best_box = [point[0]+x1, point[1]+y1, point[0]+x1+w, point[1]+y1+h]
            candidate = best_score is not None and best_score >= self.threshold
            results.append(dict(target_ref=target, target_binding_verified=False,
                present=True if candidate else None, template_score=best_score,
                xyxy=best_box if candidate else None, search_roi=list(box)))
        return dict(source='break_template_unverified', candidates=results,
            template_sha256=self.template_hash, threshold=self.threshold, threshold_calibrated=False,
            inference_ms=(time.monotonic()-started)*1000, break_observed=None,
            no_break_confirmed=False, sl_allowed=False)
