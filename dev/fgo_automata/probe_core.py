"""Bounded read-only sessions. Python 3.6 compatible for the BBC host."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import traceback
import uuid


class Stopped(RuntimeError):
    pass


class ProbeSession:
    def __init__(self, root, factory, classifier, encoder, frames=3, interval=1.0,
                 deadline=30.0):
        if not 1 <= frames <= 300 or not 0.05 <= interval <= 30 or not 0 < deadline <= 600:
            raise ValueError("Invalid bounded probe parameters")
        self.root = Path(root)
        self.factory, self.classifier, self.encoder = factory, classifier, encoder
        self.frames, self.interval, self.deadline = frames, interval, deadline
        self.cancel = threading.Event()
        self.run_id = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8]
        self.directory = self.root / 'runs' / self.run_id
        self.directory.mkdir(parents=True)
        self.stop_file = self.directory / 'STOP'
        self.state = 'created'
        self.result = None

    def log(self, event, **fields):
        record = dict(time=datetime.datetime.now().astimezone().isoformat(),
                      monotonic=time.monotonic(), event=event, run_id=self.run_id)
        record.update(fields)
        with (self.directory / 'events.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
            stream.flush()

    def request_stop(self):
        # No device calls from another thread: an in-flight native capture must return.
        self.cancel.set()

    def check_stop(self, started):
        if self.cancel.is_set() or self.stop_file.exists():
            raise Stopped('stop_requested')
        if time.monotonic() - started >= self.deadline:
            raise Stopped('deadline')

    def run(self):
        adapter, lock_fd = None, None
        lock_path = self.root / 'probe.lock'
        outcome, count, cleanup_errors = 'failed', 0, []
        started = time.monotonic()
        self.state = 'running'
        self.log('started', mode='read_only', frames=self.frames, deadline=self.deadline)
        try:
            # Never automatically remove a lock left by a crashed host.
            lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(lock_fd, json.dumps({'pid': os.getpid(), 'run_id': self.run_id}).encode('utf-8'))
            self.check_stop(started)
            adapter = self.factory()
            adapter.connect()
            self.log('connected', metadata=adapter.metadata())
            for index in range(self.frames):
                self.check_stop(started)
                frame = adapter.capture()
                # Drop any frame returned after cancellation; do not schedule another capture.
                self.check_stop(started)
                data, frame_meta = self.encoder(frame)
                path = self.directory / ('frame-%03d.png' % index)
                path.write_bytes(data)
                count += 1
                self.log('frame', path=path.name, sha256=hashlib.sha256(data).hexdigest(),
                         metadata=frame_meta)
                observation = self.classifier(frame)
                self.log('observation', path=path.name, observation=observation)
                if index + 1 < self.frames:
                    end = time.monotonic() + self.interval
                    while time.monotonic() < end:
                        self.check_stop(started)
                        self.cancel.wait(min(0.05, max(0, end - time.monotonic())))
            outcome = 'completed'
        except Stopped as error:
            outcome = str(error)
            self.log('stop_observed', reason=outcome)
        except Exception:
            self.log('error', traceback=traceback.format_exc())
        finally:
            if adapter is not None:
                try:
                    adapter.close()
                    self.log('device_closed', metadata=adapter.metadata())
                except Exception:
                    cleanup_errors.append(traceback.format_exc())
            if lock_fd is not None:
                os.close(lock_fd)
                try:
                    lock_path.unlink()
                except Exception:
                    cleanup_errors.append(traceback.format_exc())
            if cleanup_errors:
                outcome = 'cleanup_failed'
                self.log('cleanup_error', errors=cleanup_errors)
            self.result = dict(outcome=outcome, frames_saved=count,
                               elapsed_seconds=time.monotonic() - started,
                               cleanup_errors=cleanup_errors, mode='read_only')
            self.log('stopped', **self.result)
            (self.directory / 'result.json').write_text(
                json.dumps(self.result, ensure_ascii=False, indent=2), encoding='utf-8')
            self.state = 'stopped'
        return self.result
