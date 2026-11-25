"""Exclusive lease using the EXISTING Automata probe.lock convention.

No connection or process management. A crashed lease is deliberately not stolen.
The future combined host acquires this before connecting its one BBC adapter;
an already connected legacy host must transfer ownership explicitly, not delete
its lock. Independent STOP does not wait for the native call to return.
"""
import json
import os
from pathlib import Path
import uuid

from execution_native import require


class DeviceLease:
    def __init__(self, owner_id, device_session_id, clock_identity, lease_generation,
                 test_root=None):
        self.root = Path(test_root) if test_root is not None else Path(__file__).resolve().parent
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root/'probe.lock'
        require(all(isinstance(clock_identity.get(k), str) and len(clock_identity[k]) == 64
                    for k in ('host_id','boot_id','domain_id')), 'owner_clock_identity_required')
        require(type(lease_generation) is int and lease_generation >= 0 and owner_id and device_session_id,
                'owner_identity_required')
        self.owner = dict(owner_id=owner_id, device_session_id=device_session_id,
            lease_id=uuid.uuid4().hex, lease_generation=lease_generation,
            **{k:clock_identity[k] for k in ('host_id','boot_id','domain_id')})
        self.fd = None
        self.pid = os.getpid()

    def __enter__(self):
        require(self.fd is None, 'lease_already_entered')
        self.fd = os.open(str(self.path), os.O_CREAT|os.O_EXCL|os.O_WRONLY)
        try:
            data = json.dumps(dict(owner=self.owner,pid=self.pid)).encode('utf-8')
            os.write(self.fd,data); os.fsync(self.fd)
        except Exception:
            os.close(self.fd);self.fd=None
            # Retain ambiguous lock for manual review.
            raise
        return self

    def held(self):
        if self.fd is None or os.getpid() != self.pid:
            return False
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            return saved == dict(owner=self.owner,pid=self.pid)
        except (OSError,ValueError):
            return False

    def __exit__(self, *args):
        owned = self.held()
        if self.fd is not None:
            os.close(self.fd);self.fd=None
        if owned:
            # Never remove another session's/stale legacy lock.
            current = json.loads(self.path.read_text(encoding='utf-8'))
            if current == dict(owner=self.owner,pid=self.pid):
                self.path.unlink()
