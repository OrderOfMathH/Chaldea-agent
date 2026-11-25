"""Evidence-driven missing-card retreat/reentry controller; no BBC API guesses.

The shipped path generates semantic tickets and supports local replay. A real
device adapter must be accepted separately and share the existing device owner.
Every command is persisted before one dispatch and needs a new observed effect.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import threading
import time
import uuid

from support_policy import digest, finite, freeze_support, validate_snapshot, select_support, match_support

CONTEXT=('run_id','quest_attempt_id','identity_generation')


def settings(plan):
    supplied=plan.get('quest_reentry')
    if supplied is not None and not isinstance(supplied,dict):raise ValueError('撤退重进设置必须为对象')
    config=deepcopy(supplied if supplied is not None else dict(enabled=False,quest_identity='',region='JP',
        max_reentries=1,max_support_refreshes=0,timeout_ms=180000))
    if type(config.get('enabled')) is not bool:raise ValueError('撤退重进启用状态无效')
    if not isinstance(config.get('quest_identity'),str):raise ValueError('需要关卡标识')
    if config.get('region')!='JP':raise ValueError('当前重进适配目标仅日服')
    for key,low,high in [('max_reentries',1,100),('max_support_refreshes',0,20),('timeout_ms',1000,600000)]:
        if key in config and key!='timeout_ms' and config[key] is None:continue
        if type(config.get(key)) is not int or not low<=config[key]<=high:raise ValueError('撤退重进有界配置无效：'+key)
    return config


def contract(plan,support_snapshot=None):
    config=settings(plan);support=freeze_support(plan) if support_snapshot is None else deepcopy(support_snapshot)
    validate_snapshot(support)
    blockers=list(support['blockers'])
    if not config['quest_identity'].strip():blockers.append('重进的同一关卡标识待确认')
    for member in plan['party']:
        if (member.get('initial_slot') is None or not (member.get('data_ref') or {}).get('svt_id') or
                member.get('loadout_review_required') or member.get('craft_essence_review_required')):
            blockers.append('重进阵容身份/站位待复核：'+member['party_member_id'])
    result=dict(schema_version='quest-reentry-contract-1',settings=config,support_snapshot=support,
        plan_sha256=digest(plan),blockers=blockers,device_dispatch=False,
        adapter_status='active_retreat_and_support_adapter_not_accepted',
        phases=['back_from_cards_if_needed','battle_menu','retreat_confirmation','same_quest',
                'support_policy_match','verify_team','enter_quest','new_attempt_fresh_cards'],
        never_relax_support=True,missing_cards_uses_same_turn_sl=False)
    result['sha256']=digest(result)
    return result


class ReentrySession:
    def __init__(self,directory,state):
        self.directory=Path(directory);self.state=deepcopy(state);self.lock=threading.RLock()

    @classmethod
    def create(cls,plan,context,directory,now_ms,*,support_snapshot=None):
        from turn_plan import validate
        validate(plan)
        if (not finite(now_ms) or any(not isinstance(context.get(k),str) or not context[k]
                for k in CONTEXT[:2]) or type(context.get('identity_generation')) is not int or context['identity_generation']<0):
            raise ValueError('需要当前运行/关卡尝试/身份代次与单调时钟')
        blueprint=contract(plan,support_snapshot);directory=Path(directory);directory.mkdir(parents=True,exist_ok=False)
        phase='watching' if blueprint['settings']['enabled'] and not blueprint['blockers'] else 'configuration_blocked'
        s=cls(directory,dict(schema_version='quest-reentry-session-1',plan=deepcopy(plan),contract=blueprint,
            context=deepcopy(context),phase=phase,turn_index=0,pending=None,
            started_ms=now_ms,recovery_started_ms=None,last_ms=now_ms,last_frame_ms=None,
            seen_frames=[],retreat_count=0,reentry_count=0,support_refresh_count=0,
            semantic_dispatch_count=0,game_dispatch_count=0,last_support=None))
        s.record('created',phase=phase,blockers=blueprint['blockers']);s.save()
        return s

    @classmethod
    def load_for_review(cls,directory):
        directory=Path(directory)
        data=json.loads((directory/'state.json').read_text(encoding='utf-8'))
        if data.get('schema_version')!='quest-reentry-session-1':raise ValueError('重进会话版本无效')
        c=data['contract']
        if (digest(data['plan'])!=c['plan_sha256'] or
                digest({k:v for k,v in c.items() if k!='sha256'})!=c['sha256']):
            raise ValueError('起始计划/关卡合同已被修改')
        validate_snapshot(c['support_snapshot'])
        s=cls(directory,data);s.pause('process_restarted_review_required')
        return s

    @classmethod
    def create_initial(cls,plan,context,directory,now_ms,scene,*,support_snapshot=None):
        """The SAME support/team/entry chain, with no failed/retreated attempt."""
        if scene not in ('quest_list','support_list','ap_refill','battle_result'):raise ValueError('initial_entry_scene_required')
        result=cls.create(plan,context,directory,now_ms,support_snapshot=support_snapshot)
        if result.state['contract']['blockers']:return result
        result.state.update(initial_entry=True,entry_count=0,phase={'quest_list':'same_quest','support_list':'support','ap_refill':'ap_refill','battle_result':'settlement'}[scene],
                            recovery_started_ms=now_ms)
        result.record('initial_entry_started',scene=scene,failed_attempt=False);result.save()
        return result

    def record(self,event,**values):
        with (self.directory/'events.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(dict(event=event,**values),ensure_ascii=False)+'\n')
            stream.flush();os.fsync(stream.fileno())

    def save(self):
        temp=self.directory/'state.tmp'
        with temp.open('w',encoding='utf-8') as stream:
            json.dump(self.state,stream,ensure_ascii=False,indent=2);stream.flush();os.fsync(stream.fileno())
        os.replace(str(temp),str(self.directory/'state.json'))

    def view(self,reason=None):
        return dict(phase=self.state['phase'],reason=reason,context=deepcopy(self.state['context']),
            action=deepcopy(self.state['pending']) if reason is None and self.state['phase'] not in ('paused','stopped') else None,
            device_dispatch=False,
            retreat_count=self.state['retreat_count'],reentry_count=self.state['reentry_count'],
            support_policy_sha256=self.state['contract']['support_snapshot']['sha256'])

    def pause(self,reason):
        self.state['phase']='paused';self.record('paused',reason=reason);self.save()
        return self.view(reason)

    def stop(self):
        with self.lock:
            (self.directory/'STOP').touch();self.state['phase']='stopped'
            self.record('stopped');self.save();return self.view('stop_requested')

    def _clock(self,now_ms):
        if not finite(now_ms) or now_ms<self.state['last_ms']:return False
        self.state['last_ms']=now_ms;return True

    def _fresh(self,stamp,now_ms):
        from plan_semantics import frame_max_age_ms
        return finite(stamp) and 0<=now_ms-stamp<=frame_max_age_ms(self.state['plan'])

    def _action(self,kind,frame,after,next_phase,**target):
        action=dict(action_id=uuid.uuid4().hex,kind=kind,dispatch_state='requested',
            frame_id=frame['frame_id'],captured_ms=frame['captured_ms'],
            context=deepcopy(self.state['context']),quest_identity=self.state['contract']['settings']['quest_identity'],
            policy_sha256=self.state['contract']['support_snapshot']['sha256'],after_scene=after,
            next_phase=next_phase,target=deepcopy(target))
        self.state['pending']=action;self.record('action_requested',action=action);self.save()
        return self.view()

    def observe(self,frame,now_ms,turn_index=None):
        with self.lock:return self._observe(frame,now_ms,turn_index)

    def rebind_support_preview(self,frame,now_ms):
        """Explicitly cancel an UNDISPATCHED row ticket and reobserve its identity.

        The ordinary observe path stays conservative. Never retry a dispatched
        or uncertain selection, and never substitute another matching friend.
        """
        with self.lock:
            if (self.directory/'STOP').exists():return self.stop()
            old=self.state.get('pending');chosen=self.state.get('last_support') or {}
            if (self.state['phase'] in ('paused','stopped') or not old or old['kind']!='select_support' or
                    old['dispatch_state']!='requested'):return self.view('support_rebind_requires_undispatched_ticket')
            from plan_semantics import frame_max_age_ms
            result=select_support(self.state['contract']['support_snapshot'],frame,self.state['context'],now_ms,frame_max_age_ms(self.state['plan']))
            if (result['status']!='match' or
                    frame.get('quest_identity')!=old['quest_identity'] or frame.get('region')!='JP' or
                    frame.get('plan_sha256')!=self.state['contract']['plan_sha256'] or
                    not self._fresh(frame.get('captured_ms'),now_ms) or frame['captured_ms']<=old['captured_ms'] or
                    frame['frame_id'] in self.state['seen_frames']):
                return self.pause('support_rebind_frame_invalid')
            rows=[r for r in frame.get('support_rows',[]) if r.get('candidate_id')==chosen.get('candidate_id') and r.get('candidate_id')]
            if len(rows)!=1 or match_support(self.state['contract']['support_snapshot'],rows[0])['status']!='match':
                return self.pause('same_candidate_not_reobserved_do_not_substitute')
            if not self._clock(now_ms):return self.pause('clock_mismatch')
            self.record('undispatched_support_ticket_cancelled',action_id=old['action_id'],frame_id=frame['frame_id'])
            self.state['pending']=None;self.state['last_support']=deepcopy(rows[0])
            self.state['last_frame_ms']=frame['captured_ms'];self.state['seen_frames'].append(frame['frame_id'])
            from repeat_entry01 import is_repeat_select
            extra={'repeat_action_id':old['target']['repeat_action_id']} if is_repeat_select(old) else {}
            return self._action('select_support',frame,old['after_scene'],old['next_phase'],
                row_id=rows[0]['row_id'],list_generation=frame['list_generation'],**extra)

    def observe_exhausted(self,frame,now_ms,retry_cursor,turn_index=None):
        """Only the existing player RetryCursor may request exhausted retreat.

        No fabricated missing-card result; the same navigation/support flow runs.
        The caller must bind this cursor to the current persisted attack attempt.
        """
        from card_rules import RetryCursor
        if type(retry_cursor) is not RetryCursor or retry_cursor.next_action()!=('retreat_required',None):
            raise ValueError('Player groups and explicit SL skills not exhausted')
        with self.lock:return self._observe(frame,now_ms,turn_index,exhausted=True)

    def _observe(self,f,now_ms,turn_index,exhausted=False):
        if (self.directory/'STOP').exists():return self.stop()
        if self.state['phase'] in ('stopped','paused','configuration_blocked','limit_reached'):
            return self.view('not_running')
        if not self._clock(now_ms):return self.pause('clock_mismatch')
        if digest(self.state['plan'])!=self.state['contract']['plan_sha256']:return self.pause('starting_plan_changed')
        started=self.state['recovery_started_ms']
        preparation_kinds=('team_change_formation','team_open_master_equipment','team_return_master_equipment','team_swap_slots','team_confirm_formation')
        preparation=self.state['phase']=='team_preparation' or (self.state.get('pending') or {}).get('kind') in preparation_kinds
        from execution_player_restore import initial_preparation
        preparation=preparation or initial_preparation(self.state)
        if not preparation and started is not None and now_ms-started>=self.state['contract']['settings']['timeout_ms']:
            return self.pause('reentry_deadline')
        if (not isinstance(f,dict) or f.get('source') not in ('manual_annotation','verified_adapter') or
                any(f.get(k)!=v for k,v in self.state['context'].items()) or
                f.get('plan_sha256')!=self.state['contract']['plan_sha256'] or
                f.get('quest_identity')!=self.state['contract']['settings']['quest_identity'] or
                f.get('region')!=self.state['contract']['settings']['region'] or
                not isinstance(f.get('frame_id'),str) or not f['frame_id'] or
                not self._fresh(f.get('captured_ms'),now_ms)):
            return self.view('rejected_unbound_or_stale_frame')
        stamp=f['captured_ms']
        if (f['frame_id'] in self.state['seen_frames'] or
                self.state['last_frame_ms'] is not None and stamp<=self.state['last_frame_ms']):
            return self.view('duplicate_or_reordered_frame')
        self.state['seen_frames'].append(f['frame_id']);self.state['seen_frames']=self.state['seen_frames'][-1000:]
        self.state['last_frame_ms']=stamp
        from apple_refill01 import LEAVES as APPLE_LEAVES,observe as observe_apple
        if f.get('scene') in ('ap_refill','ap_refill_confirm') or (self.state.get('pending') or {}).get('kind') in APPLE_LEAVES:
            return observe_apple(self,f,now_ms)
        from settlement_navigation01 import LEAVES as RESULT_LEAVES,observe as observe_result
        if f.get('scene')=='battle_result' or (self.state.get('pending') or {}).get('kind') in RESULT_LEAVES:
            return observe_result(self,f,now_ms)
        if f.get('scene') in ('saint_quartz_refill','revive','quest_result','title','unknown'):
            return self.pause('unrequested_or_unknown_screen')
        pending=self.state['pending'];support_reacquired=False
        if pending:
            if pending['dispatch_state']=='requested':
                # A new frame invalidates a previously previewed row/coordinate.
                return self.pause('new_frame_before_dispatch_review_required')
            if pending['dispatch_state']!='awaiting_effect':return self.pause('dispatch_outcome_uncertain')
            if stamp<=pending['dispatch_ms'] or f.get('scene')!=pending['after_scene']:
                self.save();return self.view('awaiting_fresh_effect')
            if pending['kind'] in ('confirm_support_refresh','support_scroll','support_return','support_skill_panel') and f.get('list_generation')==pending['target']['list_generation']:
                self.save();return self.view('awaiting_new_support_list_generation')
            if pending['kind'] in ('confirm_support_refresh','support_scroll') and not f.get('support_rows'):
                self.save();return self.view('awaiting_current_support_rows')
            if pending['kind']=='support_skill_panel' and f.get('support_panel')!=pending['target']['to_panel']:
                self.save();return self.view('awaiting_verified_support_panel_effect')
            if pending['kind']=='team_return_master_equipment':
                if (f.get('field_evidence',{}).get('mystic_code')!=f['frame_id'] or
                    f.get('mystic_code')!=pending['target'].get('mystic_code')):
                    return self.pause('master_return_joint_effect_unknown_or_changed')
                self.state['observed_mystic_code']=deepcopy(f['mystic_code'])
            if pending['kind'] in ('team_swap_slots','team_confirm_formation'):
                from reentry_native import formation_slots
                try:slots=formation_slots(f,after=True)
                except ValueError:return self.pause('formation_effect_identity_or_slots_unknown')
                self.state['observed_formation_slots']=deepcopy(slots)
            if pending['kind']=='confirm_support_refresh' and self.state['contract']['settings']['max_support_refreshes'] is None:
                # Unlimited successful refreshes must not share a total deadline.
                # A stalled refresh still times out before reaching this branch.
                self.state['recovery_started_ms']=now_ms
            self.state['phase']=pending['next_phase'];self.state['pending']=None
            if pending['kind']=='refresh_support':
                self.state['refresh_opened']=dict(action=deepcopy(pending),frame_id=f['frame_id'])
            if pending['kind'] in ('support_scroll','confirm_support_refresh'):
                support_reacquired=bool(self.state.pop('local_search_requires_poststate',None))
                self.record('support_page_reacquired',action_id=pending['action_id'],frame_id=f['frame_id'],
                    scene=f['scene'],list_generation=f['list_generation'],movement_verified=False)
            else:self.record('effect_observed',action_id=pending['action_id'],frame_id=f['frame_id'],scene=f['scene'])
            if pending['kind'] in preparation_kinds:
                self.state['preparation_scene']=f['scene']
                self.save();return self.view('team_preparation_effect_verified_no_automatic_entry')
        phase=self.state['phase']
        if phase=='support_refresh_confirmation' and f['scene']=='support_refresh_confirmation':
            opened=self.state.get('refresh_opened',{}).get('action',{})
            if opened.get('kind')!='refresh_support' or opened.get('dispatch_state')!='awaiting_effect':
                return self.pause('support_refresh_original_open_required')
            return self._action('confirm_support_refresh',f,'support_list','support',
                refresh_action_id=opened['action_id'],list_generation=opened['target']['list_generation'])
        if phase=='watching':
            from turn_plan import preview_turn
            index=self.state['turn_index'] if turn_index is None else turn_index
            if type(index) is not int or not 0<=index<len(self.state['plan']['turns']):return self.pause('invalid_turn')
            if f.get('scene') not in ('battle_command','battle_cards'):return self.pause('not_a_card_gate_scene')
            cards=f.get('cards')
            members={m['party_member_id'] for m in self.state['plan']['party']}
            if (not isinstance(cards,list) or len(cards)!=5 or any(not isinstance(c,dict) or
                    type(c.get('slot')) is not int or c.get('color') not in ('Q','A','B') or
                    c.get('owner') not in members for c in cards)):
                return self.pause('card_identity_or_colour_unknown')
            try:match=preview_turn(self.state['plan'],f,index)
            except (ValueError,KeyError,TypeError):return self.pause('invalid_card_observation')
            self.record('card_gate',match=match,frame_id=f['frame_id'],turn_index=index)
            if match['status']=='available' and not exhausted:self.save();return self.view('cards_available_no_retreat')
            if match['status'] not in ('missing','available') or match['status']=='available' and not exhausted:
                return self.pause('card_gate_unknown_or_unconfigured')
            if exhausted:self.record('player_retry_exhausted',turn_index=index)
            limit=self.state['contract']['settings']['max_reentries']
            if limit is not None and self.state['retreat_count']>=limit:
                self.state['phase']='limit_reached';self.save();return self.view('reentry_budget_exhausted')
            self.state['turn_index']=index;self.state['recovery_started_ms']=now_ms
            self.state['support_refresh_count']=0;self.state['phase']='menu'
            if f['scene']=='battle_cards':
                return self._action('back_from_cards',f,'battle_command','menu')
        phase=self.state['phase']
        if phase=='menu' and f['scene']=='battle_command':
            return self._action('open_battle_menu',f,'battle_menu','retreat_option')
        if phase=='retreat_option' and f['scene']=='battle_menu':
            return self._action('choose_retreat',f,'retreat_confirmation','retreat_confirm')
        if phase=='retreat_confirm' and f['scene']=='retreat_confirmation':
            if f.get('dialog_kind')!='active_quest_retreat':return self.pause('retreat_dialog_not_verified')
            return self._action('confirm_retreat',f,'quest_list','same_quest')
        if phase=='same_quest' and f['scene']=='quest_list':
            if self.state.get('owned_runtime_required') and (not f.get('quest_anchor') or
                    f.get('quest_anchor',{}).get('frame_id')!=f['frame_id'] or not f['quest_anchor'].get('evidence_id')):
                return self.pause('current_quest_anchor_required_no_navigation_guess')
            return self._action('open_same_quest',f,'support_list','support',quest_identity=f['quest_identity'])
        if phase=='support' and f['scene']=='support_list':
            from plan_semantics import frame_max_age_ms
            result=select_support(self.state['contract']['support_snapshot'],f,self.state['context'],now_ms,frame_max_age_ms(self.state['plan']))
            self.record('support_match',result=result,frame_id=f['frame_id'])
            if result['status']=='match':
                self.state['last_support']=deepcopy(next(r for r in f['support_rows'] if r['row_id']==result['selected']))
                from repeat_entry01 import repeat_source
                repeat=repeat_source(self.state)
                if repeat:
                    permission=f.get('normal_entry_permission') or {}
                    if not permission.get('authorization_id'):return self.pause('repeat_normal_entry_permission_required')
                    ap,cost=f.get('ap_current'),f.get('ap_cost')
                    if any(v is not None and (type(v)is not int or v<0) for v in (ap,cost)) or (ap is not None and cost is not None and cost>ap):
                        return self.pause('ap_insufficient_or_invalid_no_refill')
                    return self._action('select_support',f,'battle_command','verify_start',
                        row_id=result['selected'],list_generation=f['list_generation'],repeat_action_id=repeat['action']['action_id'])
                return self._action('select_support',f,'team_confirmation','team',
                                    row_id=result['selected'],list_generation=f['list_generation'])
            if support_reacquired:
                self.save();return self.view('support_page_reacquired')
            if result['status']=='unknown':
                panel=f.get('support_panel_request') or {}
                if (panel.get('frame_id')==f['frame_id'] and f.get('support_panel')=='append' and
                    panel.get('to_panel')=='owned'):
                    return self._action('support_skill_panel',f,'support_list','support',
                        list_generation=f['list_generation'],from_panel='append',to_panel='owned')
                inspect=f.get('support_inspection') or {}
                row=next((r for r in f.get('support_rows',[]) if r.get('row_id')==inspect.get('row_id') and
                          r.get('candidate_id')==inspect.get('candidate_id') and r.get('candidate_id')),None)
                if row and inspect.get('frame_id')==f['frame_id']:
                    self.state['detail_candidate_id']=row['candidate_id']
                    return self._action('support_details',f,'support_details','details',row_id=row['row_id'],
                        candidate_id=row['candidate_id'],list_generation=f['list_generation'])
                return self.pause('support_evidence_unknown')
            if f.get('support_scroll_available') is True:
                return self._action('support_scroll',f,'support_list','support',list_generation=f['list_generation'])
            limit=self.state['contract']['settings']['max_support_refreshes']
            if limit is None or self.state['support_refresh_count']<limit:
                return self._action('refresh_support',f,'support_refresh_confirmation','support_refresh_confirmation',list_generation=f['list_generation'])
            return self.pause('no_matching_support_do_not_relax')
        if phase=='details' and f['scene']=='support_details':
            detail=f.get('support_detail') or {}
            if (not detail.get('candidate_id') or detail.get('candidate_id')!=self.state.get('detail_candidate_id') or
                    detail.get('frame_id')!=f['frame_id']):
                return self.pause('support_detail_identity_unknown')
            return self._action('support_return',f,'support_list','support',candidate_id=detail['candidate_id'],
                                list_generation=f.get('list_generation'))
        if phase=='title' and f['scene']=='title_screen':
            closed=self.state.get('support_expiry_closed',{}).get('action',{})
            if closed.get('kind')!='dismiss_support_expired' or not closed.get('action_id'):
                return self.pause('title_original_close_required')
            return self._action('title_touch',f,'home','entry_interrupted',closed_action_id=closed['action_id'])
        if phase=='support_expired' and f['scene']=='support_selection_expired':
            rejected=self.state.get('rejected_entry',{}).get('action',{})
            if rejected.get('kind')!='enter_quest' or not rejected.get('action_id'):
                return self.pause('support_expiry_original_rejected_entry_required')
            return self._action('dismiss_support_expired',f,'support_list','support',
                rejected_action_id=rejected['action_id'])
        if phase=='team' and f['scene']=='team_confirmation':
            selected=f.get('selected_support')
            current=self.state.get('confirmed_current_team')
            if current:
                from current_team_entry01 import matches
                if not matches(self.state,f):return self.pause('declared_current_team_not_verified')
            elif match_support(self.state['contract']['support_snapshot'],selected)['status']!='match':
                return self.pause('selected_support_not_verified')
            if not self._party_matches(f.get('party')):return self.pause('team_identity_or_slots_changed')
            if self.state.get('owned_runtime_required'):
                if not current and (not self.state['last_support'] or selected.get('candidate_id')!=self.state['last_support'].get('candidate_id')):
                    return self.pause('borrowed_candidate_changed')
                if f.get('mystic_code') is None:
                    self.save();return self.view('mystic_code_observation_required')
                if f.get('mystic_code')!={k:self.state['plan']['mystic_code'][k] for k in ('id','level')}:
                    return self.pause('mystic_code_not_verified')
                ap,cost=f.get('ap_current'),f.get('ap_cost')
                permission=f.get('normal_entry_permission') or {}
                if permission.get('existing_ap_only') is True and permission.get('authorization_id'):
                    if (any(v is not None and (type(v)is not int or v<0) for v in (ap,cost)) or
                            (ap is not None and cost is not None and cost>ap)):
                        return self.pause('ap_insufficient_or_invalid_no_refill')
                elif type(cost) is not int or type(ap) is not int or not 0<=cost<=ap:
                    return self.pause('ap_unknown_or_insufficient_no_refill')
            return self._action('enter_quest',f,'battle_command','verify_start')
        if phase=='verify_start' and f['scene']=='battle_command':
            if (f.get('wave'),f.get('turn'))!=(1,1) or not self._party_matches(f.get('party')):
                return self.pause('new_quest_start_not_verified')
            if self.state.get('owned_runtime_required') and (f.get('mystic_code')!={k:self.state['plan']['mystic_code'][k] for k in ('id','level')} or
                    match_support(self.state['contract']['support_snapshot'],f.get('selected_support'))['status']!='match' or
                    f.get('selected_support',{}).get('candidate_id')!=(self.state['last_support'] or {}).get('candidate_id')):
                return self.pause('battle_party_costume_borrowed_support_unverified')
            if self.state.get('initial_entry'):
                self.state['entry_count']=self.state.get('entry_count',0)+1;self.state['initial_entry']=False
            else:self.state['reentry_count']+=1
            self.state['context']['quest_attempt_id']=uuid.uuid4().hex
            self.state['context']['identity_generation']+=1
            self.state['phase']='watching';self.state['turn_index']=0
            self.state['seen_frames']=[];self.state['last_frame_ms']=None
            self.state['recovery_started_ms']=None
            self.record('new_attempt',context=self.state['context'],reset_to_turn=1,old_skill_state_invalidated=True)
            self.save();return self.view('reentered_waiting_for_new_attempt_cards')
        self.save();return self.view('awaiting_expected_scene')

    def _party_matches(self,observed):
        expected=self.state['plan']['party']
        if not isinstance(observed,list) or len(observed)!=len(expected):return False
        if any(not isinstance(m,dict) for m in observed):return False
        byid={m.get('party_member_id'):m for m in observed}
        if len(byid)!=len(observed):return False
        for member in expected:
            current=byid.get(member['party_member_id'],{})
            if (current.get('slot')!=member['initial_slot'] or
                    current.get('svt_id')!=(member.get('data_ref') or {}).get('svt_id')):return False
        return True

    def dispatch_once(self,action_id,adapter,now_ms):
        """Injection point, not a shipped BBC implementation. Receipt != effect."""
        with self.lock:
            if (self.directory/'STOP').exists() or self.state['phase'] in ('paused','stopped'):
                return self.view('stopped_or_paused')
            action=self.state['pending']
            if (not action or action['action_id']!=action_id or action['dispatch_state']!='requested'):
                return self.view('duplicate_or_unexpected_dispatch')
            if not self._clock(now_ms) or not self._fresh(action['captured_ms'],now_ms):
                return self.pause('expired_before_dispatch')
            started=self.state['recovery_started_ms']
            # Opening an explicitly authorized formation/equipment page after
            # a verified stopped selection is preparation, not a quest retry.
            # Its original trial expiry/leaf limit remains checked at dispatch;
            # do not reset the historical reentry clock or its retry budget.
            preparation=action['kind'] in ('team_change_formation','team_open_master_equipment','team_return_master_equipment','team_swap_slots','team_confirm_formation','dismiss_login_bonus','home_list_scroll','home_open_main_interlude','main_interlude_list_scroll','home_open_crown')
            from execution_player_restore import initial_preparation
            preparation=preparation or initial_preparation(self.state)
            if not preparation and started is not None and now_ms-started>=self.state['contract']['settings']['timeout_ms']:
                return self.pause('reentry_deadline_before_dispatch')
            kind=getattr(adapter,'evidence_kind',None)
            if (kind not in ('test_double','accepted_device_adapter','supervised_owned_adapter') or
                    action['kind'] not in getattr(adapter,'capabilities',()) or
                    kind=='accepted_device_adapter' and (not isinstance(getattr(adapter,'acceptance_id',None),str) or not adapter.acceptance_id)):
                return self.view('adapter_capability_not_accepted')
            if kind=='supervised_owned_adapter':
                from reentry_native import ReentryNativeAdapter
                if (type(adapter) is not ReentryNativeAdapter or not getattr(adapter.transport,'session',None) or
                        adapter.transport.session.runtime_holder is None or not callable(adapter.validate_live)):
                    return self.view('supervised_owner_adapter_required')
            storage_start=time.monotonic()*1000
            action['dispatch_state']='uncertain';action['dispatch_ms']=now_ms
            self.state['semantic_dispatch_count']+=1
            if action['kind']=='confirm_retreat':self.state['retreat_count']+=1
            if action['kind']=='refresh_support':self.state['support_refresh_count']+=1
            self.record('dispatch_intent',action=action,adapter_kind=kind);self.save()
            # Durable storage may consume freshness; adapter must also check STOP,
            # current scene/list generation and freshness at its actual native call.
            if (self.directory/'STOP').exists():return self.stop()
            dispatch_now=now_ms+time.monotonic()*1000-storage_start
            if (not self._fresh(action['captured_ms'],dispatch_now) or
                    not preparation and started is not None and dispatch_now-started>=self.state['contract']['settings']['timeout_ms']):
                return self.pause('expired_during_durable_intent_no_dispatch')
            try:
                if kind in ('accepted_device_adapter','supervised_owned_adapter'):self.state['game_dispatch_count']+=1
                receipt=adapter.dispatch(deepcopy(action))
                self.record('dispatch_returned_effect_unverified',action_id=action_id,receipt=receipt)
                action['dispatch_state']='awaiting_effect';self.save();return self.view('awaiting_fresh_effect')
            except Exception as exc:
                return self.pause('dispatch_uncertain_no_retry: '+str(exc))
