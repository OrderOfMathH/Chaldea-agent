"""Read-only current Team pixels after the previous S1 owner has released."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np

from alice_s1_team_equipment import equipment_pixels, read_linked_slot
from execution_entry_reconcile import load_reader
from owned_task_loop import load_native_support
from team_native_projection03_v1 import native_source_evidence
from team_navigation03_v2 import portrait_link


# Existing SupportVision page template and SupportNavigation03 refresh search windows.
SUPPORT_ANCHORS = ([0,75,90,110], [875,90,110,85])
DEVICE_KEYS = ('instance','instance_identity','serial','android_boot_id','package','app_pids',
               'foreground_package','logical_display_id','physical_display_id')


def normalized(png, size):
    image=cv2.imdecode(np.frombuffer(png,np.uint8),cv2.IMREAD_COLOR)
    if image is None or list(image.shape[:2][::-1])!=size or size[0]*9!=size[1]*16:
        raise ValueError('s1_effect_original_geometry_changed')
    return cv2.resize(image,(1280,720),interpolation=cv2.INTER_AREA)


def prepare(source):
    before=source['support_frame']
    selection=source['selection']
    png=Path(before['original_path']).read_bytes()
    if (sha256(png).hexdigest()!=before['sha256'] or selection['frame_id']!=before['frame_id']
            or selection['frame_sha256']!=before['sha256']):
        raise ValueError('s1_effect_source_support_changed')
    # This scoped, dedicated reviewer runs only Team vision. SIFT costs more with one thread.
    cv2.setNumThreads(4)
    team,pins=load_reader('select_support')
    _,support,support_pins=load_native_support()
    if pins['module']!='team_navigation03_v2' or support_pins['reader_module']!='support_fields03_v4':
        raise ValueError('s1_effect_formal_reader_changed')
    return dict(team=team,vision=support.reader,support_image=normalized(png,before['resolution']),
                source_sha256=before['sha256'],pins=dict(team=pins,support=support_pins))


def _details(source, session, frame):
    before=source['support_frame']
    post=source['initial_post_frame']
    current={key:deepcopy(frame['binding'].get(key)) for key in DEVICE_KEYS}
    previous={key:deepcopy(before['binding'].get(key)) for key in DEVICE_KEYS}
    equal={k:(current[k] is not None and current[k]==previous[k]==post['binding'].get(k))
           for k in DEVICE_KEYS}
    attr=dict(exclusive_continuity=None,effect_confirmed=None,original_task_id=source['task_id'],
              original_operation_id=source['operation_id'],original_device_session_id=before['device_session_id'],
              original_post_device_session_id=post['device_session_id'],current_device_session_id=session.session_id,
              original_support_frame_id=before['frame_id'],original_support_sha256=before['sha256'],
              original_post_frame_id=post['frame_id'],original_post_sha256=post['sha256'],
              original_binding=previous,current_binding=current,equal_device_fields=equal,
              reason='current_pixels_after_original_owner_release')
    return dict(source_ref=dict(request_id=source['request_id'],operation_id=source['operation_id']),
                source_png_sha256=frame['sha256'],current_frame_id=frame['frame_id'],
                source_original_path=frame['original_path'],current_pixels=dict(servant_id=None,slot=None,
                    is_support=None,craft_essence_id=None,mlb=None),attribution=attr,team_report=None,
                portrait_link=None,team_equipment=None,transition_evidence=None)


def _current(prepared,source,frame,report,png):
    before=source['support_frame']
    team=prepared['team'].analyze(frame['original_path'])
    report['team_report']=team
    if (team['frame_sha256']!=frame['sha256'] or Path(team['source_path']).resolve()!=Path(frame['original_path']).resolve()
            or team['resolution']!=frame['resolution']):
        return 'unknown','s1_effect_team_reader_source_changed'
    if team['scene']!='team_confirmation':
        dim=transition(prepared['support_image'],normalized(png,frame['resolution']),SUPPORT_ANCHORS)
        report['transition_evidence']=dim
        return (('support_list_transition','dimmed_original_support_anchors') if dim['matched']
                else ('unknown','current_team_scene_unknown'))
    slots=team['slots']
    marked=[s for s in slots if s.get('support') is True]
    if len(marked)!=1 or [s['slot'] for s in slots]!=list(range(1,7)):
        return 'team_confirmation','current_unique_support_unknown'
    row=marked[0]
    badge=row['support_evidence']
    if badge.get('value') is not True or not badge.get('box'):
        return 'team_confirmation','current_support_marker_unknown'
    pixels=report['current_pixels']
    pixels.update(servant_id=row['atlas_id'],is_support=True,slot=row['slot'])
    if row['atlas_id']!=205400:
        return 'team_confirmation','current_205400_identity_unknown'
    link=portrait_link(before['original_path'],frame['original_path'],source['selection'],slots)
    report['portrait_link']=link
    if link.get('before_sha256')!=before['sha256'] or link.get('after_sha256')!=frame['sha256']:
        return 'team_confirmation','portrait_comparison_source_changed'
    if link.get('status')=='candidate' and link.get('slot')==row['slot']:
        equip=read_linked_slot(png,team,link,before['sha256'],prepared['vision'])
    else:
        # The past operation need not explain the *current* unique SUPPORT to read its own strip.
        equip=equipment_pixels(normalized(png,frame['resolution']),badge['box'],prepared['vision'])
        equip.update(team_sha256=frame['sha256'],slot=row['slot'],servant_id=row['atlas_id'])
    report['team_equipment']=equip
    pixels.update(craft_essence_id=equip['craft_essence_id'],mlb=equip['mlb'])
    if pixels['craft_essence_id']!=9402100 or pixels['mlb'] is not True:
        return 'team_confirmation',equip.get('reason') or 'current_team_equipment_unknown'
    return 'team_confirmation',None


def review(prepared, source, session, frame):
    detail=_details(source,session,frame)
    result=dict(scene='unknown',issue='unreviewed',report=detail,source_proof={},
                reader_pins=prepared['pins'],evidence_kind='supervised_current_pixels')
    try:
        last=session.last_frame
        if (prepared['source_sha256']!=source['support_frame']['sha256'] or
                session.session_id in (source['support_frame']['device_session_id'],source['initial_post_frame']['device_session_id']) or
                frame['device_session_id']!=session.session_id or last is None or
                (last['frame_id'],last['sha256'])!=(frame['frame_id'],frame['sha256']) or
                frame['frame_id'] in (source['support_frame']['frame_id'],source['initial_post_frame']['frame_id'])):
            raise ValueError('s1_effect_new_owner_frame_required')
        png=Path(frame['original_path']).read_bytes()
        # Both branches are read-only over the same owned bytes. Neither issues a second capture.
        with ThreadPoolExecutor(max_workers=1) as executor:
            validation=executor.submit(native_source_evidence,session,frame,png)
            scene,issue=_current(prepared,source,frame,detail,png)
            result['source_proof']=validation.result()
        if not all(detail['attribution']['equal_device_fields'].values()):
            issue='s1_effect_device_binding_changed'
        result.update(scene=scene,issue=issue)
    except (OSError,ValueError,TypeError,KeyError,cv2.error) as error:
        result['issue']=str(error)
    return result

def transition(before, now, boxes):
    """Compare both fixed Support regions for shared attenuation, without granting an action."""
    regions=[]
    for x,y,w,h in boxes:
        a=cv2.cvtColor(before[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY).astype('float32')
        b=cv2.cvtColor(now[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY).astype('float32')
        am,bm=float(a.mean()),float(b.mean())
        da,db=a-am,b-bm
        av,bv=float((da*da).mean()),float((db*db).mean())
        cov=float((da*db).mean())
        gain=cov/av if av else None
        corr=cov/(av*bv)**0.5 if av and bv else None
        offset=bm-gain*am if gain is not None else None
        residual=float(np.sqrt(np.mean((b-(gain*a+offset))**2))) if offset is not None else None
        # Independent edge agreement rejects a flat dark overlay and unrelated dark regions.
        ea=np.concatenate((np.diff(a,axis=0).ravel(),np.diff(a,axis=1).ravel()))
        eb=np.concatenate((np.diff(b,axis=0).ravel(),np.diff(b,axis=1).ravel()))
        norm=float(np.linalg.norm(ea)*np.linalg.norm(eb))
        edge=float(np.dot(ea,eb))/norm if norm else None
        matched=(av>=100 and bv>=64 and corr is not None and corr>=.97 and edge is not None and edge>=.90
                 and gain is not None and .30<=gain<=.88 and am-bm>=8 and residual<=10)
        regions.append(dict(box=[x,y,w,h],prior_mean=am,current_mean=bm,correlation=corr,
                            prior_std=av**.5,current_std=bv**.5,gain=gain,offset=offset,
                            fitted_rmse=residual,edge_similarity=edge,matched=matched))
    good=(len(regions)==2 and all(r['matched'] for r in regions)
          and abs(regions[0]['gain']-regions[1]['gain'])<=.10
          and abs(regions[0]['offset']-regions[1]['offset'])<=12)
    return dict(matched=good,regions=regions,reason='both_support_anchors_dimmed' if good else 'dimmed_anchors_unproven')
