"""One visible Crown HOME entry, using the existing HOME and Maa readers."""
from copy import deepcopy
from pathlib import Path
import hashlib,json
from crown_navigation_pixels03 import CrownNavigationPixels03
from home_navigation03_v1 import HomeNavigation03

APP=Path(__file__).resolve().parent
VERSION='home-crown03-1'
ROLE='home_open_crown'
PURPOSE='one_home_open_crown_zero_resources'


class HomeCrown03:
    def __init__(self):
        self.home=HomeNavigation03();self.crown=CrownNavigationPixels03()
        self.assets_path=APP/'recognition/home_crown03_v1/manifest.json'
        self.meta=json.loads(self.assets_path.read_bytes())
        self.assets_sha256=hashlib.sha256(self.assets_path.read_bytes()).hexdigest()

    def analyze(self,path,*,frame_id=None):
        home=self.home.analyze(path,frame_id=frame_id)
        crown=self.crown.analyze(path,frame_id=home['frame_id'])
        if crown['frame_sha256']!=home['frame_sha256']:raise ValueError('crown_home_source_changed')
        hit=crown['matches']['grand001'];present=home['scene']=='home' and hit['value'] is True
        report=dict(version=VERSION,frame_id=home['frame_id'],frame_sha256=home['frame_sha256'],
            resolution=home['resolution'],scene=home['scene'],home_anchors=home['home_anchors'],
            stable_ui_rois_original_xywh=home['stable_ui_rois_original_xywh'],
            controls=[],target_entry=dict(status='candidate' if present else 'unknown',kind='crown_class_selection_entry'),
            title=deepcopy(hit),raw_home=home,raw_crown=crown,assets_sha256=self.assets_sha256,
            quest=None,difficulty=None,accepted=False,production_accepted=False,device_dispatch=False,
            native_validation=self.meta['native_validation'])
        if present:report['controls']=[dict(role=ROLE,frame_id=report['frame_id'],binding=None,
            rect=deepcopy(hit['rect']),enabled=True,evidence_id=report['frame_sha256']+':grand001',
            evidence=deepcopy(hit),purpose=PURPOSE,accepted=False)]
        return report

    def analyze_crown_page(self,path,*,frame_id=None):
        raw=self.crown.analyze(path,frame_id=frame_id)
        # No current Crown page has yet been supplied. Only explicitly installed
        # page anchors can establish the after-page; the HOME title cannot do so.
        keys=self.meta['class_page_anchor_keys']
        present=bool(keys) and all(raw['matches'][key]['value'] is True for key in keys)
        return dict(version=VERSION,frame_id=raw['frame_id'],frame_sha256=raw['frame_sha256'],
            resolution=raw['resolution'],scene='crown_class_selection' if present else None,
            scene_rois=[raw['matches'][key]['rect'] for key in keys] if present else [],
            page_anchors={key:deepcopy(raw['matches'][key]) for key in keys},raw_crown=raw,
            controls=[],quest=None,difficulty=None,accepted=False,production_accepted=False,
            native_validation=self.meta['native_validation'])


def transition_report(reader,source,frame):
    before=reader.analyze(source['original_path'],frame_id=source['frame_id'])
    after=reader.analyze_crown_page(frame['original_path'],frame_id=frame['frame_id'])
    if before['frame_sha256']!=source['sha256'] or after['frame_sha256']!=frame['sha256']:
        raise ValueError('crown_navigation_original_source_changed')
    passed=(before['scene']=='home' and len(before['controls'])==1 and
        after['scene']=='crown_class_selection' and source['sha256']!=frame['sha256'])
    roi=after['scene_rois'][0] if after['scene_rois'] else None
    return dict(source_png_sha256=after['frame_sha256'],scene=after['scene'],raw_report=after,
        before_report=before,transition=dict(status='candidate' if passed else 'unknown',
            before_frame_sha256=source['sha256'],after_frame_sha256=frame['sha256'],accepted=False),
        evidence={key:dict(current_png_sha256=frame['sha256'],roi=roi,
            method='current_crown_page_anchor_match') for key in ('scene','navigation_list')})
