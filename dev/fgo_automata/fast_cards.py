"""Single-frame JP command-card candidates; no device or action capability.

Fixed ROIs, resident templates, and explicit party-only face banks. Architecture
references: BBC static checkCommandCard and Mash MIT cv.py; see research note.
Scores are correlations, not calibrated probabilities. Never infers actual crit.
"""
import hashlib
import json
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor


class FastCardDetector:
    manifest = {'names': {}}
    scope = 'experimental_command_cards_only'

    def __init__(self, assets=None, bindings=(), working_width=640, workers=5):
        import cv2
        import numpy as np
        from PIL import Image
        self.cv, self.np = cv2, np
        if working_width not in (640, 1280):
            raise ValueError('Supported matching widths: 640 or 1280')
        self.scale = working_width/1280
        self.working_width = working_width
        self.assets = Path(assets or Path(__file__).parent/'runtime/BBchannel/assets')
        self.templates = {}
        self.faces = []
        self.files = []
        self.bindings = list(bindings)
        if len(self.bindings) > 3:
            raise ValueError('At most three explicitly bound front members')
        ids = [b.get('party_member_id') for b in self.bindings]
        if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('Unique explicit party_member_id required')

        def read(path):
            data = path.read_bytes()
            self.files.append(dict(path=str(path), sha256=hashlib.sha256(data).hexdigest()))
            with Image.open(path) as im:
                return np.array(im.convert('RGBA'))

        for key, name in [('B', 'Buster'), ('A', 'Arts'), ('Q', 'Quick'), ('back', 'back')]:
            rgba = read(self.assets/'battle/JP'/(name+'.png'))
            rgb = rgba[:, :, :3]
            self.templates[key] = cv2.resize(rgb, None, fx=2/3*self.scale, fy=2/3*self.scale, interpolation=cv2.INTER_AREA)
        for binding in self.bindings:
            sid = binding.get('asset_id')
            if not isinstance(sid, str) or not sid.isdigit():
                raise ValueError('asset_id must be an explicitly reviewed local BBC directory ID')
            paths = sorted((self.assets/'commands_JP'/sid).glob('card_servant_*.png'))
            paths = [p for p in paths if p.stem.rsplit('_', 1)[-1].isdigit()]
            if not paths or len(paths) > 32:
                raise ValueError('Missing or excessive portrait bank: '+sid)
            seen = set()
            for path in paths:
                rgba = read(path)
                digest = hashlib.sha256(rgba.tobytes()).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                # Lower face and card ribbons overlap: retain only upper face.
                y0, y1 = round(rgba.shape[0]*.2), round(rgba.shape[0]*.5)
                gray = cv2.cvtColor(rgba[y0:y1, :, :3], cv2.COLOR_RGB2GRAY)
                alpha = rgba[y0:y1, :, 3]
                bank = []
                for width in (230, 243):
                    width = round(width*self.scale)
                    size = (width, max(1, round(width*gray.shape[0]/gray.shape[1])))
                    template = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
                    mask = (cv2.resize(alpha, size, interpolation=cv2.INTER_AREA)>32).astype(np.uint8)*255
                    if mask.any():
                        bank.append((template, mask))
                self.faces.append((binding['party_member_id'], str(path), bank))
        self.digest = hashlib.sha256(json.dumps(self.files, sort_keys=True).encode()).hexdigest()
        if workers not in (1, 5):
            raise ValueError('One or five bounded card workers required')
        self.pool = ThreadPoolExecutor(max_workers=workers)

    def close(self):
        self.pool.shutdown(wait=True)

    def roi(self, array, x0, y0, x1, y1):
        return array[round(y0*self.scale):round(y1*self.scale),
                     round(x0*self.scale):round(x1*self.scale)]

    def score(self, roi, template, mask=None):
        if roi.shape[0] < template.shape[0] or roi.shape[1] < template.shape[1]:
            return -1.0
        values = self.cv.matchTemplate(roi, template, self.cv.TM_CCOEFF_NORMED, mask=mask)
        finite = values[self.np.isfinite(values)]
        return float(finite.max()) if finite.size else -1.0

    def card(self, rgb, gray, i, width, height):
        x0, x1 = i*256, (i+1)*256
        scores = {c: self.score(self.roi(rgb, x0,480,x1,645), self.templates[c]) for c in 'BAQ'}
        ranked = sorted(scores, key=scores.get, reverse=True)
        best, second = ranked[:2]
        color = best if scores[best]>=.70 and scores[best]-scores[second]>=.10 else None
        owners, paths = {}, {}
        if self.faces:
            roi = self.roi(gray,x0,350,x1,550)
            for member, path, bank in self.faces:
                value = max([self.score(roi, template, mask) for template, mask in bank] or [-1])
                if value > owners.get(member, -2):
                    owners[member], paths[member] = value, path
        order = sorted(owners, key=owners.get, reverse=True)
        owner = None
        if order:
            winner = order[0]
            margin = owners[winner]-(owners[order[1]] if len(order)>1 else -1)
            if owners[winner]>=.75 and margin>=.08:
                owner = winner
        box = [round(x0*width/1280), round(350*height/720),
               round(x1*width/1280), round(645*height/720)]
        return dict(slot=i+1, color=color, owner=owner, xyxy=box,
            color_scores=scores, owner_scores=owners, portrait_path=paths.get(owner),
            selectable=None, critical_chance=None, actual_critical=None,
            owner_binding_verified=False)

    def predict(self, image):
        started = time.perf_counter()
        width, height = image.size
        result = dict(source='fast_cards_unverified', weights_sha256=self.digest, detections=[],
                      cards=[], card_page_candidate=False, executable=False, sl_allowed=False,
                      identity_binding='explicit_candidates_only', assets_sha256=self.digest,
                      actual_critical=[None]*3, reason='No verified card-page evidence')
        # Input must be full game viewport, not a desktop window with titlebar.
        if abs(width/height-16/9)>.01 or width<640:
            result['reason']='Requires full 16:9 game viewport, at least 640px wide'
            return result
        rgb = self.np.array(image.convert('RGB'))
        rgb = self.cv.resize(rgb, (self.working_width, round(720*self.scale)), interpolation=self.cv.INTER_AREA)
        back = self.score(self.roi(rgb, 1090,645,1280,720), self.templates['back'])
        result['page_score'] = back
        if back < .70:
            result['reason']='Card-page marker absent or uncertain'
        else:
            result['card_page_candidate'] = True
            gray = self.cv.cvtColor(rgb, self.cv.COLOR_RGB2GRAY) if self.faces else None
            # Same immutable frame in all jobs; map preserves the five slot order.
            result['cards'] = list(self.pool.map(lambda i: self.card(rgb, gray, i, width, height), range(5)))
            result['reason']='Single-frame candidates; stun, support duplicates and identity changes need validation'
        result['recognition_ms']=(time.perf_counter()-started)*1000
        return result


def load_bindings(path):
    if path is None:
        return []
    path=Path(path)
    if path.stat().st_size>16384:
        raise ValueError('Oversized front binding file')
    value=json.loads(path.read_text(encoding='utf-8'))
    if value.get('schema_version')!='fast-card-front-1' or value.get('region')!='JP':
        raise ValueError('Explicit JP fast-card-front-1 binding required')
    return value['bindings']
