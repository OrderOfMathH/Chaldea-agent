"""Independent STOP entrypoint: standard library only, no SQLite or MCP import."""
import argparse
import json
import os
from pathlib import Path


def signal_stop(directory):
    directory=Path(directory).resolve();directory.mkdir(parents=True,exist_ok=True)
    path=directory/'STOP'
    with path.open('ab') as stream:
        stream.write(b'STOP\n');stream.flush();os.fsync(stream.fileno())
    return dict(status='stop_latched',path=str(path),device_dispatch=False,game_closed=False,
                pending_native_call='cannot_be_retracted')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--session',required=True);a=p.parse_args()
    print(json.dumps(signal_stop(a.session),ensure_ascii=False))
