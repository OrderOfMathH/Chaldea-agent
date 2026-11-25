"""Explicit offline process fixture. No network, model, tools or game imports."""
import json
from pathlib import Path
import sys
import time

if __name__=='__main__':
    output,checkpoint,behavior=sys.argv[1:]
    prompt=sys.stdin.read()
    if behavior=='timeout':time.sleep(30)
    if behavior=='crash':sys.exit(7)
    if behavior=='quota':
        print('usage_limit_exceeded: synthetic process fixture',file=sys.stderr);sys.exit(7)
    context=json.loads(prompt.split('\n',1)[1])
    choice='continue_local' if 'continue_local' in context['allowed_choices'] else 'pause'
    value=dict(checkpoint_id=checkpoint,choice=choice)
    if behavior=='invalid':value['skill']='forbidden'
    Path(output).write_text(json.dumps(value),encoding='utf-8')
    print(json.dumps(dict(type='synthetic_process.completed',actual_model_call=False)))
