"""Fixed Lilith S3 option channel over the same returned-skill review lifecycle."""
from functools import partial
import execution_target_continue as core
SCHEMA='automata-option-poststate-readonly-1'
load_reader=core.load_reader
original=partial(core.original,role='special_option')
request=partial(core.request,role='special_option')
get_request=partial(core.get_request,role='special_option')
read_packet=partial(core.read_packet,role='special_option')
review_and_commit=partial(core.review_and_commit,role='special_option')
checkpoint=partial(core.checkpoint,role='special_option')
action=partial(core.action,role='special_option')
prepare_step=partial(core.prepare_step,role='special_option')
effect_source=partial(core.effect_source,role='special_option')


def current_page(state,frame):
    old=state['battle_continuation_checkpoint']['remaining_option']['original_operation']
    core.require(state['cursor']==5 and all(old['context'].get(k)==state.get(k) for k in core.BIND),
        'option_current_context_changed')
    return core.option_page(frame,old)
