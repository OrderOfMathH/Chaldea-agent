"""The remaining close after the original returned MC skill and menu reopen."""
from functools import partial
import execution_target_continue as core
SCHEMA='automata-master-close-poststate-readonly-1'
load_reader=core.load_reader
original=partial(core.original,role='master_close')
request=partial(core.request,role='master_close')
get_request=partial(core.get_request,role='master_close')
read_packet=partial(core.read_packet,role='master_close')
review_and_commit=partial(core.review_and_commit,role='master_close')
checkpoint=partial(core.checkpoint,role='master_close')
action=partial(core.action,role='master_close')
prepare_step=partial(core.prepare_step,role='master_close')
effect_source=partial(core.effect_source,role='master_close')


def current_page(state,frame):
    old=state['battle_continuation_checkpoint']['remaining_master_close']['original_operation']
    core.require(state['cursor']==6 and all(old['context'].get(k)==state.get(k) for k in core.BIND),
        'master_close_current_context_changed')
    return core.master_close_page(frame,old)
