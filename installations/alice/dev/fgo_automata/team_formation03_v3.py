"""Offline Formation confirmation evidence; no runtime, Store or device APIs.

Drag retains v2's caption gate. Confirm requires page/button, six-slot target
layout and two ordered, stable original frames. No current time is generated.
"""
from copy import deepcopy
import json,time
from pathlib import Path
import cv2
import numpy as np
import team_formation03_v2 as old
from team_formation03_v1 import observed_baseline
from team_formation03_delta import compare_requested_swap_1_2
from support_vision import read_image,crop
from support_policy import digest

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/team_formation03_v3'
VERSION='team-formation03-3'
sha=old.sha

class FormationNavigation03(old.FormationNavigation03):
    def __init__(self):
        self.rules=json.loads((ASSETS/'manifest.json').read_text(encoding='utf8'))
        for name,expected in self.rules['dependencies'].items():
            if sha(APP/name)!=expected:raise ValueError('frozen_confirm_dependency_changed:'+name)
        super().__init__()
        self.v2_assets_sha256=self.assets_sha256
        self.assets_sha256=sha(ASSETS/'manifest.json')

    def _single(self,path,frame_id):
        r=super().analyze(path,frame_id=frame_id)
        r['version']=VERSION
        # Layout comparison must not be gated by the instructions for dragging.
        r['requested_swap']=compare_requested_swap_1_2(observed_baseline(),r)
        r['controls']=[c for c in r['controls'] if c['role']=='team_swap_slots']
        r['confirmation_evidence']=dict(
            page=deepcopy(r['page']),button=deepcopy(r['start_control']),
            six_slots=dict(observations=deepcopy(r['slots']),comparison=deepcopy(r['requested_swap'])),
            drag_caption_required_for_confirm=False,accepted=False)
        for key in ('page','button'):
            leaf=r['confirmation_evidence'][key]
            leaf.update(status='candidate' if leaf.get('value') is True else 'unknown',
                reason='original_positive_template_ncc_and_color' if leaf.get('value') is True else 'original_template_or_color_gate_not_met',
                required_ncc=.985,maximum_color_error=12)
        r['confirmation_evidence']['six_slots'].update(
            status='candidate' if r['requested_swap'].get('requested_layout_candidate') else 'unknown',
            reason=r['requested_swap']['reason'])
        return r

    def _pair(self,previous_path,path,prior,current):
        result=dict(status='unknown',reason='stable_ordered_pair_required',accepted=False,rois=[])
        if prior['scene']!='team_formation_configuration' or not prior['requested_swap'].get('requested_layout_candidate'):
            return dict(result,reason='previous_target_layout_or_page_unknown')
        if prior['frame_sha256']==current['frame_sha256']:
            return dict(result,reason='duplicate_image_not_temporal_evidence')
        a,b=Path(previous_path),Path(path)
        try:
            first=json.loads(a.with_suffix('.json').read_text(encoding='utf8'))
            last=json.loads(b.with_suffix('.json').read_text(encoding='utf8'))
            for record,png,report in ((first,a,prior),(last,b,current)):
                if record['sha256']!=report['frame_sha256'] or Path(record['original_path']).resolve()!=png.resolve():
                    raise ValueError('pair_sidecar_pixels_unbound')
            keys=('host_id','boot_id','domain_id','source','unit')
            if any(first['capture_started'][k]!=last['capture_started'][k] for k in keys):
                raise ValueError('pair_clock_domain_changed')
            delta=last['capture_started']['now_ms']-first['capture_started']['now_ms']
            if not 0<delta<=self.rules['pair_max_gap_ms']:raise ValueError('pair_reversed_or_gap_unsupported')
            for key in ('instance','serial','instance_identity','android_boot_id','package','app_pids',
                        'foreground_package','logical_display_id','physical_display_id'):
                if first['binding'][key]!=last['binding'][key]:raise ValueError('pair_device_lineage_changed')
            if first['source']!=last['source'] or first['resolution']!=last['resolution']:
                raise ValueError('pair_source_or_resolution_changed')
            result.update(source_interval_ms=delta,time_source='original_sidecars_historical_not_current',
                previous_sidecar_sha256=sha(a.with_suffix('.json')),current_sidecar_sha256=sha(b.with_suffix('.json')))
        except (OSError,KeyError,ValueError,TypeError) as error:
            return dict(result,reason=str(error))
        images=[cv2.resize(read_image(p),(1280,720),interpolation=cv2.INTER_AREA) for p in (a,b)]
        for slot in range(6):
            # Face interiors exclude animated footer, CE strip and rim effects.
            box=[50+201*slot,215,145,195]
            u,v=[crop(im,box) for im in images]
            score=float(cv2.matchTemplate(v,u,cv2.TM_CCOEFF_NORMED)[0,0])
            error=float(np.abs(u.astype('float32')-v.astype('float32')).mean())
            passed=bool(np.isfinite(score) and score>=self.rules['stable_ncc'] and error<=self.rules['stable_color_error'])
            result['rois'].append(dict(slot=slot+1,canonical_xywh=box,ncc=score,color_error=error,stable=passed))
        if all(r['stable'] for r in result['rois']):result.update(status='candidate',reason='six_target_faces_stable_in_ordered_pair')
        else:result['reason']='face_motion_or_appearance_change_unknown'
        if sha(a)!=prior['frame_sha256'] or sha(b)!=current['frame_sha256']:
            return dict(result,status='unknown',reason='pair_changed_during_analysis')
        result.update(previous_frame_sha256=prior['frame_sha256'],current_frame_sha256=current['frame_sha256'])
        return result

    def analyze(self,path,*,frame_id=None,previous_path=None):
        start=time.perf_counter();r=self._single(path,frame_id)
        evidence=r['confirmation_evidence'];reason='configuration_page_unknown'
        ready=(r['scene']=='team_formation_configuration' and r['requested_swap'].get('requested_layout_candidate'))
        if r['scene']=='team_formation_configuration':reason='six_slot_target_layout_or_unique_support_unknown'
        if ready:
            reason='stable_ordered_pair_required'
            if previous_path is not None:
                try:
                    prior=self._single(previous_path,None)
                    pair=self._pair(previous_path,path,prior,r)
                except (OSError,ValueError) as error:pair=dict(status='unknown',reason=str(error),accepted=False)
                evidence['stability']=pair;reason=pair['reason']
                # Current scene is itself a joint positive page AND button proof.
                if pair['status']=='candidate':
                    x1,y1,x2,y2=self.rules['confirm_rect_xyxy_1280'];w,h=r['resolution']
                    rect=[round(x1*w/1280),round(y1*h/720),round(x2*w/1280),round(y2*h/720)]
                    r['controls']=[dict(role='team_confirm_formation',frame_id=r['frame_id'],binding=None,
                        evidence_id=digest(dict(current=r['frame_sha256'],pair=pair,assets=self.assets_sha256)),
                        enabled=True,rect=rect,accepted=False)]
                    reason='page_button_target_layout_and_stable_pair_positive'
        evidence.update(status='candidate' if any(c['role']=='team_confirm_formation' for c in r['controls']) else 'unknown',reason=reason,
            current_frame_sha256=r['frame_sha256'],coordinate_domain='canonical_1280x720_xywh; controls_original_xyxy')
        r.update(formation_pipeline_ms=(time.perf_counter()-start)*1000,current_clock=None,accepted=False,execution_eligible=False)
        return r

    def analyze_returned_team(self,path):
        r=super().analyze_returned_team(path)
        r.update(formation_version=VERSION,formation_assets_sha256=self.assets_sha256)
        return r
