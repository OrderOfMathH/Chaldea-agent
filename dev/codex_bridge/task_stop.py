"""Task STOP: standard library only; works with a locked registry or dead model."""
import argparse
import json
from pathlib import Path
from stop import signal_stop


def stop_task(root,task_id):
    if not isinstance(task_id,str) or len(task_id)!=32 or any(c not in '0123456789abcdef' for c in task_id):
        raise ValueError('invalid_task_id')
    path=Path(root).resolve()/'tasks'/task_id
    if not (path/'task-marker.json').is_file():raise ValueError('unknown_task_id')
    return dict(signal_stop(path),task_id=task_id,runner_acknowledged=False,device_state='not_observed')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--task-id',required=True);a=p.parse_args()
    print(json.dumps(stop_task(a.root,a.task_id),ensure_ascii=False))
