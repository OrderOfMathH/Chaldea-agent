"""Replay normalized annotated frames. No capture, model or game dispatch."""
import argparse
import json
from pathlib import Path
from battle_monitor import ResultMonitor


def replay(source, destination):
    data = json.loads(Path(source).read_text(encoding='utf-8-sig'))
    monitor = ResultMonitor(data['context'],data['requirements'],data.get('baseline'),data['policy'])
    path = Path(destination);path.parent.mkdir(parents=True,exist_ok=True)
    state = None
    with path.open('x',encoding='utf-8') as output:
        for item in data['frames']:
            state = monitor.feed(item['frame'],item['now_ms'])
            output.write(json.dumps(dict(now_ms=item['now_ms'],frame_id=item['frame'].get('frame_id'),result=state),ensure_ascii=False)+'\n')
            output.flush()
            if state['status'] != 'observing':break
        if state is None or state['status'] == 'observing':
            state = monitor.tick(data['context']['started_ms']+data['policy']['deadline_ms'])
            output.write(json.dumps(dict(event='end_of_replay_deadline',result=state),ensure_ascii=False)+'\n')
    return state


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();print(json.dumps(replay(args.source,args.output),ensure_ascii=False,indent=2))
