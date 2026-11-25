"""Optional BBC-host heartbeat; Python 3.6, cached attributes only.

Load through the original Menu.runTestFile entry. Does not create a device,
invoke a connection, capture, touch, start a battle or change BBC files.
"""
import json
import os
from pathlib import Path
import time


def install(menu, root):
    if getattr(menu, '_automata_launcher_status_installed', False):
        return
    menu._automata_launcher_status_installed = True
    destination = Path(root) / 'launcher_state' / 'bbc-status.json'
    destination.parent.mkdir(parents=True, exist_ok=True)

    def publish():
        try:
            bb = menu.bb
            index = bb.showingPage
            page = bb.pages[index]
            device = page.device
            raw = getattr(page, 'snapshotDevice', None)
            if raw is None:
                raw = getattr(device, 'snapshotDevice', None)
            # __dict__ avoids device properties that could probe/reconnect.
            fields = vars(device)
            native = vars(raw) if raw is not None else {}
            available = fields.get('available')
            if type(available) is not bool:
                available = native.get('available')
            if type(available) is not bool:
                available = None
            data = dict(schema='automata-bbc-launcher-status-1', time=time.time(),
                pid=os.getpid(), executable=os.path.abspath(__import__('sys').executable),
                page=index, device_type=type(raw).__name__ if raw is not None else None,
                cached_available=available, cached_running=fields.get('running'),
                connection_verified=False, execution_verified=False,
                note='BBC cached status only; no capture, live readiness or game input verified')
            temporary = destination.with_suffix('.tmp')
            temporary.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            os.replace(str(temporary), str(destination))
        except Exception:
            # A vanished/unsupported page must expire, never preserve a fresh success.
            pass
        try:
            menu.bb.after(1000, publish)
        except Exception:
            pass
    publish()
