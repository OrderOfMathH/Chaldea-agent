"""One original-entry interruption/notification leaf; no device or retry engine.

03 owns pixels. 01 only consumes a sealed exact reader and binds its result to
the current owner, original entry ticket, original trial and original journal.
"""
import hashlib,importlib,json
from copy import deepcopy
from pathlib import Path
from execution_native import require

APP=Path(__file__).resolve().parent
ROLE='dismiss_login_bonus'
_READERS={}

def load_reader(kind='cumulative_login_bonus'):
    files=dict(cumulative_login_bonus='login_bonus_reader01.json',consecutive_login_bonus='login_consecutive_reader01.json',
        dramalogue_login_bonus='login_dramalogue_reader01.json',grand_campaign_login_bonus='login_grand_reader01.json',
        waxing_moon_login_bonus='login_waxing_reader01.json',winter_countdown_login_bonus='login_winter_countdown_reader01.json',winter_special_login_bonus='login_winter_special_reader01.json',friend_points_notice='friend_points_reader01.json')
    require(kind in files,'login_notice_kind_unsupported')
    path=APP/files[kind]
    require(path.is_file(),'login_bonus03_fixed_reader_not_delivered')
    pins=json.loads(path.read_text(encoding='utf8'))
    require(set(pins)=={'module','class','code_sha256','assets_path','assets_sha256'} and
        pins['module'].isidentifier(),'login_bonus_reader_pin_shape')
    source=APP/(pins['module']+'.py');assets=(APP/pins['assets_path']).resolve()
    require(assets.is_relative_to(APP) and hashlib.sha256(source.read_bytes()).hexdigest()==pins['code_sha256'] and
        hashlib.sha256(assets.read_bytes()).hexdigest()==pins['assets_sha256'],'login_bonus_reader_fixed_pins_changed')
    key=pins['code_sha256']+pins['assets_sha256']
    if key not in _READERS:_READERS[key]=getattr(importlib.import_module(pins['module']),pins['class'])()
    return _READERS[key],pins

def pixel_report(reader,frame):
    # No name/scene/close coordinate inferred from a historical notification.
    report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
    controls=report.get('controls',[])
    control=controls[0] if len(controls)==1 and controls[0].get('role')==ROLE else {}
    sha=report.get('frame_sha256')
    title_roi=control.get('title_roi_original_xywh');button_roi=control.get('button_roi_original_xywh')
    if report.get('version')=='login-bonus-dramalogue03-1' and control:
        # This sealed reader exposes match boxes in its documented 1280x720
        # analysis image, while the original 01 evidence contract needs original
        # xywh. Convert that report's pixels; never fill a missing match.
        require(report.get('resolution')==frame['resolution'],'notice_report_resolution_changed')
        size=report['resolution'];scale=(size[0]/1280,size[1]/720)*2
        def original_roi(key):
            match=report.get(key) or {};box=match.get('box')
            require(match.get('present') is True and isinstance(box,list) and len(box)==4 and
                all(type(v) in (int,float) for v in box) and 0<=box[0]<1280 and 0<=box[1]<720 and
                0<box[2]<=1280-box[0] and 0<box[3]<=720-box[1],'notice_matched_roi_required')
            return [round(v*s) for v,s in zip(box,scale)]
        title_roi=original_roi('title');button_roi=original_roi('button_face')
        x,y,w,h=button_roi
        require(control.get('rect')==[x,y,x+w,y+h],'notice_button_control_roi_changed')
    return dict(source_png_sha256=sha,scene=report.get('scene'),popup_kind=report.get('popup_kind'),
        raw_report=report,controls=controls,evidence={
            'scene':dict(current_png_sha256=sha,roi=title_roi,method='03_exact_title_color_and_position'),
            'close_control':dict(current_png_sha256=sha,roi=button_roi,method='03_close_caption_and_button_face')})


def transition_candidate(before,after,pins):
    # Only a documented, pinned 03 transition is callable; no generic no-match.
    if pins['module']=='login_bonus_consecutive03_v1' and pins['class'] in ('WinterCountdownLoginBonus03','WinterSpecialLoginBonus03','FriendPointsNotice03'):
        from login_bonus_consecutive03_v1 import free_notice_transition_candidate
        return free_notice_transition_candidate(before,after)
    if pins['module']=='login_bonus_consecutive03_v1':
        from login_bonus_consecutive03_v1 import cumulative_to_consecutive_candidate
        return cumulative_to_consecutive_candidate(before,after)
    if pins['module']=='login_bonus_dramalogue03_v1':
        from login_bonus_dramalogue03_v1 import consecutive_to_dramalogue_candidate
        return consecutive_to_dramalogue_candidate(before,after)
    if pins['module']=='login_bonus_grand03_v1':
        from login_bonus_grand03_v1 import dramalogue_to_grand_candidate
        return dramalogue_to_grand_candidate(before,after)
    if pins['module']=='login_bonus_waxing03_v1':
        from login_bonus_waxing03_v1 import grand_to_waxing_candidate
        return grand_to_waxing_candidate(before,after)
    raise ValueError('specific_notice_transition_reader_not_delivered')

def project(runtime,frame,reader,pins):
    kind=runtime.entry_session.state.get('current_notice_kind','cumulative_login_bonus')
    fixed,fixed_pins=load_reader(kind)
    require(reader is fixed and pins==fixed_pins,'login_reader_not_fixed')
    module=importlib.import_module(pins['module'])
    functions=dict(cumulative_login_bonus='project_native_login_bonus',consecutive_login_bonus='project_native_consecutive_bonus',
        dramalogue_login_bonus='project_native_dramalogue_bonus',grand_campaign_login_bonus='project_native_grand_bonus',
        waxing_moon_login_bonus='project_native_waxing_bonus',winter_countdown_login_bonus='project_native_consecutive_bonus',winter_special_login_bonus='project_native_consecutive_bonus',friend_points_notice='project_native_consecutive_bonus')
    fn=getattr(module,functions[kind])
    return fn(runtime,frame,reader,role=ROLE,
        expected_code_sha256=pins['code_sha256'],expected_assets_sha256=pins['assets_sha256'])
