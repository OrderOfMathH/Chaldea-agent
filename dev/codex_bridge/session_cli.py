"""Control-only session launcher/client. Never allocates or connects a device."""
import argparse
import json
import os
from pathlib import Path
from task_service import TaskService,DEFAULT_ROOT
from task_session import SessionHost,SessionClient


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default=os.environ.get('CHALDEA_TASK_ROOT') or str(DEFAULT_ROOT))
    sub=p.add_subparsers(dest='command',required=True);sub.add_parser('serve')
    for name in ('health','pause','stop','shutdown','diagnose'):sub.add_parser(name)
    q=sub.add_parser('request');q.add_argument('--method',required=True);q.add_argument('--args',required=True);q.add_argument('--request-id',required=True)
    a=p.parse_args()
    if a.command=='serve':
        host=SessionHost(TaskService(a.root)).start();host.serve();return
    if a.command=='diagnose':
        from task_bootstrap import diagnostics
        print(json.dumps(diagnostics(a.root),ensure_ascii=False,indent=2));return
    client=SessionClient(a.root)
    result=client.call(a.method,json.loads(Path(a.args).read_text(encoding='utf-8')),a.request_id) if a.command=='request' else client.call(a.command)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
