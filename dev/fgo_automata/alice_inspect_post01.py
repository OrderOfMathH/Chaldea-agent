"""One fresh hand observation on the existing S0 owner, after a separate returned inspect."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

from execution_native import require
from execution_entry_reconcile import current_frame
from device_session import command


class Reviewer:
    def __init__(self,source):
        self.source=source

    def __enter__(self):
        self.pool=ThreadPoolExecutor(max_workers=1)
        app=Path(__file__).resolve().parents[2]/'installations/alice/dev/fgo_automata'
        self.proc=subprocess.Popen([sys.executable,'-I','-B','-X','utf8',str(app/'alice_inspect_post_pixels01.py')],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8',
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            self.pins=self.exchange(self.source,30)['ready']
        except BaseException:
            self.__exit__(None,None,None)
            raise
        return self

    def exchange(self,data,timeout):
        self.proc.stdin.write(json.dumps(data)+'\n');self.proc.stdin.flush()
        future=self.pool.submit(self.proc.stdout.readline)
        try:
            reply=future.result(timeout=timeout)
        except FutureTimeout as exc:
            raise ValueError('inspect_post_reader_timeout') from exc
        require(reply,'inspect_post_dedicated_reader_failed')
        return json.loads(reply)

    def __exit__(self,*unused):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.pool.shutdown(wait=True)
        self.proc.stdin.close();self.proc.stdout.close()


def review(prepared,source,session,frame):
    before=source['before'];op=source['operation'];step=op['native_steps'][0]
    _,live=current_frame(session,frame,before)
    require(live and session.runner is command and frame['capture_encoding']=='native_rgba_v1' and
            session.session_id==frame['device_session_id']!=before['device_session_id'] and
            frame['frame_id']!=before['frame_id'] and session.lease.owner!=op['owned_binding'] and
            before['capture_started']['now_ms']<=step['dispatched_ms']<=step['returned_ms']<=frame['capture_started']['now_ms'],
            'inspect_post_independent_current_owner_required')
    report=prepared.exchange(frame,2)
    require(report['source_png_sha256']==frame['sha256'],'inspect_post_reader_frame_changed')
    values=report['native_report']['values']
    report.update(source_ref=deepcopy(source['source_ref']),entry_task_id=source['entry_task_id'],
        current_frame_id=frame['frame_id'],original_frame_id=before['frame_id'],
        original_owner=op['owned_binding'],original_device_session_id=before['device_session_id'],
        new_owner=deepcopy(session.lease.owner),new_device_session_id=session.session_id,
        original_context=op['context'],same_device=True,
        current_battle_context=dict(wave=values.get('battle.wave'),turn=values.get('battle.turn')),
        attribution=dict(exclusive_continuity=None,effect_confirmed=None,quest_attempt_id=None,card_generation=None))
    if report['scene']!='battle_cards':
        issue='inspect_post_current_card_page_unknown'
    elif report['current_battle_context']!={'wave':1,'turn':1}:
        issue='inspect_post_current_wave_turn_unknown'
    elif report.get('card_evidence_issue'):
        issue=report['card_evidence_issue']
    elif values.get('cards.complete') is not True or values.get('cards.selection_complete') is not True or any(
            row.get('owner') is None or row.get('selectable') is not True for row in report['cards']):
        issue='inspect_post_card_owner_or_selectability_unknown'
    else:
        issue=None
    # The frame and screen slot locate a current physical card. Binding an old deal entity needs additional evidence.
    report['current_pixels']=dict(scene=report['scene'],battle_context=report['current_battle_context'],
        cards=[dict(row,current_slot_ref=dict(frame_id=frame['frame_id'],frame_sha256=frame['sha256'],slot=row['slot']))
               for row in (report.get('cards') or [])])
    report['original_effect_issue']='inspect_post_cross_owner_attempt_and_card_generation_unknown'
    return dict(scene=report['scene'],issue=issue,report=report,reader_pins=prepared.pins,
        evidence_kind='supervised_current_pixels',source_proof=dict(original_sha256=frame['sha256'],
        capture_provenance=deepcopy(frame['capture_provenance'])))
