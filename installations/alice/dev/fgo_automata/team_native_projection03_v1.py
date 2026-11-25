"""Only the original owner's explicit native SDK frame; no capture or fallback."""
from copy import deepcopy
from io import BytesIO
import hashlib,json,time
from pathlib import Path
import numpy as np
from PIL import Image
from team_formation03_v1 import FormationNavigation03,ROLES
from team_navigation03_v1 import TeamNavigation03,bind_observed_party,selection_continuity

APP=Path(__file__).resolve().parent
VERSION='team-native-projection03-1'
SOURCE='mumu_native_raw_lossless_png'
ENCODING='native_rgba_v1'
PNG_DOMAIN='lossless_RGB_png_derived_from_MuMu_SDK_raw_sha256'
FROZEN_READERS={'formation':('team_formation03_v1.py','284aa32ead779425fbbe8173dc65553aee8cdda8977635b6d30a706a861cb5a5'),
    'team':('team_navigation03_v1.py','568470a499609e691ad6729f95fbca3aa3f388a2a89ad4db021c7a7efadeea15')}
def sha(data):return hashlib.sha256(data).hexdigest()

def native_source_evidence(session,frame,png_bytes=None):
    """File/provenance validation only, NOT visual truth or an owner bypass."""
    if frame['source']!=SOURCE or frame.get('capture_encoding')!=ENCODING or session.capture_encoding!=ENCODING:
        raise ValueError('explicit_native_source_and_encoding_required')
    p=frame.get('capture_provenance') or {};leaf=getattr(session,'_native_capture',None)
    if leaf is None or leaf.closed:raise ValueError('original_owned_native_leaf_required')
    if p.get('original_adb_png') is not False or p.get('raw_hash_domain')!='original_MuMu_SDK_buffer_bytes_sha256' or p.get('png_hash_domain')!=PNG_DOMAIN or frame.get('png_hash_domain')!=PNG_DOMAIN:
        raise ValueError('native_hash_domains_required')
    expected=(Path(session.adapter.install)/'nx_device/12.0/shell/sdk/external_renderer_ipc.dll').resolve()
    if Path(p.get('dll','')).resolve()!=expected or leaf.metadata.get('dll')!=str(expected) or p.get('dll_sha256')!=leaf.metadata.get('dll_sha256') or sha(expected.read_bytes())!=p.get('dll_sha256'):
        raise ValueError('native_owned_SDK_origin_changed')
    if p.get('sdk_display_id')!=frame['binding']['logical_display_id'] or not p.get('sdk_request_id'):
        raise ValueError('native_display_or_request_unbound')
    raw_path=Path(p.get('raw_original_path','')).resolve();png_path=Path(frame['original_path']).resolve()
    if raw_path.parent!=png_path.parent:raise ValueError('native_original_outside_frame_directory')
    w,h=frame['resolution'];raw=raw_path.read_bytes()
    if type(w)is not int or type(h)is not int or not(0<w<=4096 and 0<h<=4096) or len(raw)!=w*h*4 or p.get('raw_bytes')!=len(raw) or p.get('row_bytes')!=w*4 or sha(raw)!=p.get('raw_sha256'):
        raise ValueError('native_raw_bytes_changed')
    if p.get('conversion')!='bottom_up_RGBA_to_top_down_RGB_no_resize':raise ValueError('native_conversion_unsupported')
    pixels=np.frombuffer(raw,dtype='uint8').reshape(h,w,4)[::-1,:,:3].copy()
    rgb_sha=sha(pixels.tobytes())
    if rgb_sha!=p.get('decoded_RGB_sha256'):raise ValueError('native_RGB_hash_changed')
    png=png_path.read_bytes() if png_bytes is None else png_bytes
    if sha(png)!=frame['sha256']:raise ValueError('native_derived_PNG_hash_changed')
    with Image.open(BytesIO(png)) as image:
        if image.format!='PNG' or image.size!=(w,h) or sha(image.convert('RGB').tobytes())!=rgb_sha:
            raise ValueError('native_PNG_not_lossless_original_RGB')
    capture=p.get('sdk_capture_clock') or {};clocks=[capture.get('started',{}),capture.get('completed',{})]
    for c in clocks:
        if any(c.get(k)!=frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')):
            raise ValueError('native_sdk_clock_domain_changed')
    if not frame['capture_started']['now_ms']<=clocks[0]['now_ms']<=clocks[1]['now_ms']<=frame['capture_completed']['now_ms']:
        raise ValueError('native_sdk_clock_order_invalid')
    return dict(source=SOURCE,capture_encoding=ENCODING,png_hash_domain=PNG_DOMAIN,
        capture_provenance=deepcopy(p),original_sha256=frame['sha256'],
        byte_conversion_verified=True,visual_semantics_verified=False)

def _begin(runtime,frame,reader,view,code_pin,assets_pin):
    png=runtime.validate_frame(frame);state=runtime._check()
    if runtime.mode!='production' or code_pin!=sha(Path(__file__).read_bytes()):raise ValueError('fixed_native_projection_required')
    name,reader_pin=FROZEN_READERS[view]
    if sha((APP/name).read_bytes())!=reader_pin:raise ValueError('frozen_native_pixel_reader_changed')
    wanted=FormationNavigation03 if view=='formation' else TeamNavigation03
    if type(reader) is not wanted or reader.assets_sha256!=assets_pin:raise ValueError('fixed_native_reader_assets_required')
    source=native_source_evidence(runtime.session,frame,png)
    entry=getattr(runtime,'entry_session',None)
    if entry is None or any(entry.state['context'][k]!=runtime.task_binding[v] for k,v in [('run_id','session_id'),('quest_attempt_id','quest_attempt_id')]):
        raise ValueError('native_team_original_entry_required')
    return state,entry,source

def _publication(runtime,frame,state,entry,scene,source):
    from native_observation import binding_from_state
    clock={k:frame['capture_started'][k] for k in ('host_id','boot_id','domain_id','source','unit')}
    clock.update(captured_ms=frame['capture_started']['now_ms'],published_ms=frame['consumer_readable']['now_ms'])
    return dict(schema_version='automata-native-observation-2',frame_id=frame['frame_id'],owned_frame=deepcopy(frame),
        binding=binding_from_state(state),clock=clock,resolution=deepcopy(frame['resolution']),region='JP',scene=scene,
        quest_identity=entry.state['contract']['settings']['quest_identity'],source_evidence=source,
        production_accepted=False,producer=VERSION,controls=[])

def project_native_formation(runtime,frame,reader,*,role,expected_code_sha256,expected_assets_sha256):
    from execution_trial import check
    with runtime.session.mutex:
        started=time.perf_counter();state,entry,source=_begin(runtime,frame,reader,'formation',expected_code_sha256,expected_assets_sha256)
        if role not in ROLES or entry.state.get('pending'):raise ValueError('native_formation_role_or_pending_reconciliation_required')
        check(runtime,role);report=reader.analyze(frame['original_path'],frame_id=frame['frame_id'])
        runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['scene']!='team_formation_configuration':raise ValueError('native_configuration_pixels_unknown')
        controls=[deepcopy(c) for c in report['controls'] if c['role']==role]
        if len(controls)!=1:raise ValueError('native_current_formation_role_unavailable')
        controls[0]['binding']=dict(quest_identity=entry.state['contract']['settings']['quest_identity'],
            party_generation=state['party_generation'],quest_attempt_id=runtime.task_binding['quest_attempt_id'])
        value=_publication(runtime,frame,state,entry,report['scene'],source)
        value.update(controls=controls,formation_report=report,projection_ms=(time.perf_counter()-started)*1000)
        runtime.validate_frame(frame);check(runtime,role);runtime._pin_native(value)
        return value

def project_native_team(runtime,frame,reader,*,expected_code_sha256,expected_assets_sha256):
    with runtime.session.mutex:
        state,entry,source=_begin(runtime,frame,reader,'team',expected_code_sha256,expected_assets_sha256)
        report=reader.analyze(frame['original_path']);runtime.validate_frame(frame)
        if report['frame_sha256']!=frame['sha256'] or report['scene']!='team_confirmation':raise ValueError('native_team_pixels_unknown')
        bound=bind_observed_party(report,state['handoff']['plan']);continuity=selection_continuity(report,entry)
        value=_publication(runtime,frame,state,entry,'team_confirmation',source)
        value.update(party=bound['party'],party_conflicts=bound['conflicts'],selected_support=continuity['selected_support'],
            mystic_code=None,ap_current=None,ap_cost=None,team_report=report,selection_continuity=continuity)
        runtime.validate_frame(frame);runtime._pin_native(value)
        return value
