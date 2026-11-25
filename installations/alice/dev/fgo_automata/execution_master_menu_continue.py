"""Fixed already-open MC210 S1 channel; its original menu tap is never repeated."""
from functools import partial
import execution_target_continue as core
SCHEMA='automata-master-menu-poststate-readonly-1'
load_reader=core.load_reader
original=partial(core.original,role='master_skill')
request=partial(core.request,role='master_skill')
get_request=partial(core.get_request,role='master_skill')
read_packet=partial(core.read_packet,role='master_skill')
review_and_commit=partial(core.review_and_commit,role='master_skill')
checkpoint=partial(core.checkpoint,role='master_skill')
action=partial(core.action,role='master_skill')
prepare_step=partial(core.prepare_step,role='master_skill')
effect_source=partial(core.effect_source,role='master_skill')


def current_page(state,frame):
    old=state['battle_continuation_checkpoint']['remaining_master']['original_operation']
    core.require(state['cursor']==6 and all(old['context'].get(k)==state.get(k) for k in core.BIND),
        'master_menu_current_context_changed')
    return core.master_page(frame,old)
