"""Evidence for one Alice S1 selection. The owned host controls capture and dispatch."""
from copy import deepcopy
from hashlib import sha256
from math import isfinite
from pathlib import Path

WANTED = dict(servant_id=205400, class_name='archer', np_level=5, skill1=10, skill2=10,
              skill3=10, craft_essence_id=9402100, mlb=True)


def _same(value, wanted):
    return type(value) is type(wanted) and value == wanted


def _inside(box, parent):
    if not isinstance(box, (tuple, list)) or len(box) != 4:
        return False
    if not all(type(v) in (int, float) and isfinite(v) for v in box):
        return False
    x, y, w, h = box
    px, py, pw, ph = parent
    return w > 0 and h > 0 and x >= px and y >= py and x+w <= px+pw and y+h <= py+ph


def select_row(report, frame, generation):
    """Return one original occurrence and hit rectangle, or raise before any dispatch."""
    if (not isinstance(generation, str) or not generation or report['list_generation'] != generation
            or not frame.get('frame_id') or report['frame_sha256'] != frame['sha256']
            or report['frame_id'] != frame['sha256'] or report['scene'] != 'support_list'
            or report['navigation03']['refresh']['present'] is not True):
        raise ValueError('current_support_frame_generation_or_scene_unknown')
    if (report['normalized_size'] != [1280, 720] or report['original_size'] != frame['resolution']
            or report['coordinate_space'] != 'normalized_image_pixels_not_device_clicks'):
        raise ValueError('support_pixel_geometry_changed')
    width, height = frame['resolution']
    if width <= 0 or height <= 0 or width*720 != height*1280:
        raise ValueError('unsupported_support_geometry')
    rows = report['support_rows']
    for row in rows:
        if row.get('selectable') is not True or not all(
                _same(row['values'].get(k), v) for k, v in WANTED.items()):
            continue
        box, hit = row['box'], row['selection_rect']
        if row.get('skill_panel') != 'owned':
            raise ValueError('owned_skill_panel_required')
        if any(row['diagnostics'].get(k, {}).get('conflict') for k in WANTED):
            raise ValueError('selected_support_field_conflict')
        if not (_inside(box, [0, 0, 1280, 720]) and _inside(hit, box)
                and sum(c['box'] == box and c['complete'] is True for c in report['row_coverage']) == 1
                and row['id_namespaces'].get('servant_id') == 'atlas_svt_id'
                and row['id_namespaces'].get('craft_essence_id') == 'atlas_equip_id'):
            raise ValueError('selected_support_geometry_or_namespace_unknown')
        for key in ('row_id', 'candidate_id'):
            if not row.get(key) or sum(other.get(key) == row[key] for other in rows) != 1:
                raise ValueError('selected_support_occurrence_ambiguous')
        if sum(other.get('selection_rect') == hit for other in rows) != 1:
            raise ValueError('selected_support_hit_ambiguous')
        if row['candidate_id'] != row.get('selection_evidence_id'):
            raise ValueError('selected_support_anchor_changed')
        regions = row['regions']
        # The native reader trims the first equipment search strip to the bottom of this row.
        cx, cy, cw, ch = regions['craft_essence_id']
        ce_strip = [cx, cy, cw, min(ch, box[1]+box[3]-cy)]
        if not _inside(ce_strip, box) or regions.get('mlb') != ce_strip:
            raise ValueError('first_equip_strip_unbound')
        for field, value in dict(WANTED, selectable=True).items():
            eid = row['candidate_id'] if field == 'selectable' else row['field_evidence_ids'].get(field)
            ev = report['evidence'].get(eid) or {}
            if (ev.get('frame_id') != frame['sha256'] or ev.get('list_generation') != generation
                    or ev.get('row_id') != row['row_id'] or ev.get('field') != field
                    or not _same(ev.get('value'), value) or not _inside(ev.get('box'), box)
                    or (field in ('craft_essence_id', 'mlb') and ev['box'] != ce_strip)
                    or (field in ('skill1','skill2','skill3') and ev['box'] != regions.get(field))
                    or (field == 'selectable' and ev.get('box') != hit)):
                raise ValueError('selected_support_evidence_changed:' + field)
        x, y, w, h = hit
        scale = width/1280
        result = {key: deepcopy(row[key]) for key in ('row_id', 'candidate_id', 'selectable',
                  'selection_evidence_id', 'selection_rect', 'box', 'id_namespaces')}
        result.update(frame_id=frame['frame_id'], frame_sha256=frame['sha256'], list_generation=generation,
                      values={k: row['values'][k] for k in WANTED},
                      field_evidence_ids={k: row['field_evidence_ids'][k] for k in WANTED},
                      rect=[round(n*scale) for n in (x, y, x+w, y+h)])
        return result
    raise ValueError('no_complete_selectable_205400_matching_all_fields')


def _team_sources(before, after, selection, operation_id, dispatched_ms, native_returned_ms):
    if not isinstance(operation_id, str) or not operation_id or selection['frame_id'] != before['frame_id'] or selection['frame_sha256'] != before['sha256']:
        raise ValueError('original_selection_frame_or_operation_changed')
    if (not before['device_session_id'] or before['device_session_id'] != after['device_session_id']
            or before['lifecycle_generation'] != after['lifecycle_generation']
            or before['capture_generation'] >= after['capture_generation'] or before['frame_id'] == after['frame_id']
            or before['resolution'] != after['resolution'] or before['sha256'] == after['sha256']):
        raise ValueError('postcapture_session_generation_or_frame_changed')
    for key in ('instance', 'serial', 'instance_identity', 'android_boot_id', 'package', 'app_pids',
                'foreground_package', 'logical_display_id', 'physical_display_id'):
        if before['binding'][key] is None or before['binding'][key] != after['binding'][key]:
            raise ValueError('postcapture_device_changed:' + key)
    pre, post = before['capture_started'], after['capture_started']
    for key in ('domain_id', 'host_id', 'boot_id', 'unit', 'source'):
        if not pre[key] or pre[key] != post[key]:
            raise ValueError('postcapture_clock_changed:' + key)
    # Sequential native return and the next capture may share a GetTickCount64 tick.
    if not pre['now_ms'] <= dispatched_ms <= native_returned_ms <= post['now_ms'] or dispatched_ms-pre['now_ms'] > 1500:
        raise ValueError('postcapture_order_or_selection_age_invalid')
    paths = []
    for frame in (before, after):
        path = Path(frame['original_path']).resolve()
        if sha256(path.read_bytes()).hexdigest() != frame['sha256']:
            raise ValueError('original_frame_bytes_changed')
        paths.append(path)
    return paths


def team_fields(report, link, selected):
    marked = [slot for slot in report['slots'] if slot.get('support') is True]
    if report.get('scene') != 'team_confirmation' or len(marked) != 1:
        raise ValueError('unique_team_support_required')
    slot = marked[0]
    marker = slot.get('support_evidence') or {}
    column = 35 + 201*(slot['slot']-1)
    # The frozen Team reader searches for each badge in this slot's own window.
    badge_window = [max(0, column-7), 160, 230, 65]
    if (not _same(slot.get('atlas_id'), WANTED['servant_id']) or marker.get('value') is not True
            or slot.get('roi') != [column, 180, 175, 250]
            or not _inside(marker.get('box'), badge_window)
            or link.get('status') != 'candidate' or not _same(link.get('slot'), slot['slot'])):
        raise ValueError('current_team_identity_marker_or_portrait_unknown')
    if any(not _same(selected.get(k), WANTED[k]) for k in ('craft_essence_id', 'mlb')):
        raise ValueError('original_selected_equipment_changed')
    return dict(slot=slot['slot'], current_pixels=dict(servant_id=slot['atlas_id'], support=True,
                    craft_essence_id=None, mlb=None),
                at_selection={k:selected[k] for k in ('craft_essence_id', 'mlb')})


def read_team(before, after, selection, *, operation_id, dispatched_ms, native_returned_ms):
    """Host supplies its reconciled operation and owned frames. Retain unknowns for review."""
    from execution_entry_reconcile import load_reader
    from team_navigation03_v2 import portrait_link

    out = dict(status='unknown', operation_id=operation_id, team_frame_id=after.get('frame_id'),
               team_sha256=after.get('sha256'), team_report=None, portrait_link=None,
               current_pixels=None, at_selection=None)
    try:
        source, post = _team_sources(before, after, selection, operation_id, dispatched_ms, native_returned_ms)
        reader, pins = load_reader('select_support')
        if pins['module'] != 'team_navigation03_v2':
            raise ValueError('pinned_team_v2_reader_required')
        report = reader.analyze(str(post))
        if (report['frame_sha256'] != after['sha256'] or Path(report['source_path']).resolve() != post
                or report['resolution'] != after['resolution']):
            raise ValueError('team_report_source_changed')
        out.update(team_report=report, reader_pins=pins)
        if report['scene'] != 'team_confirmation':
            raise ValueError('team_scene_unknown')
        if [s.get('slot') for s in report['slots']] != list(range(1, 7)):
            raise ValueError('all_six_team_slots_required')
        link = portrait_link(str(source), str(post), selection, report['slots'])
        out['portrait_link'] = link
        if link.get('before_sha256') != before['sha256'] or link.get('after_sha256') != after['sha256']:
            raise ValueError('portrait_link_source_unknown')
        fields = team_fields(report, link, selection['values'])
        out.update(fields)
        out['at_selection'].update(operation_id=operation_id, frame_id=before['frame_id'],
                                   frame_sha256=before['sha256'], row_id=selection['row_id'],
                                   candidate_id=selection['candidate_id'], list_generation=selection['list_generation'])
        from alice_s1_team_equipment import read_linked_slot
        from owned_task_loop import load_native_support
        _, support, _ = load_native_support()
        equipment = read_linked_slot(post.read_bytes(), report, link, before['sha256'], support.reader)
        out['team_equipment'] = equipment
        out['current_pixels'].update({k:equipment[k] for k in ('craft_essence_id','mlb')})
        if not _same(equipment['craft_essence_id'], WANTED['craft_essence_id']) or equipment['mlb'] is not True:
            raise ValueError(equipment.get('reason') or 'current_team_equipment_unknown')
        out['status'] = 'observed'
    except (OSError, KeyError, TypeError, ValueError) as error:
        out['reason'] = str(error)
    return out
