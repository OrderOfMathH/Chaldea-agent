"""One reviewed skill-button press, never a complete battle or auto retry.

Python 3.6 compatible. The transport is injected; tests send no game input.
"""
import hashlib
import json
import os
import time
import traceback

from probe_core import ProbeSession, Stopped


PLAN = {'kind': 'servant_skill', 'front_slot': 1, 'skill': 1,
        'target': None, 'target_policy': 'stop_for_review', 'max_presses': 1}


class SkillStepSession(ProbeSession):
    def __init__(self, root, factory, classifier, encoder, approval=None):
        super(SkillStepSession, self).__init__(root, factory, classifier, encoder,
                                               frames=1, deadline=25)
        self.approval = approval
        self.preview = None
        self.used = False

    def run(self):
        if self.used:
            raise RuntimeError('Session already used; never replay an attempted action')
        self.used = True
        adapter, fd, count = None, None, 0
        attempted, outcome, errors = False, 'failed', []
        mode = 'single_skill' if self.approval is not None else 'skill_preview'
        started = time.monotonic()
        self.state = 'running'
        self.log('started', mode=mode, plan=PLAN)

        def capture(name):
            nonlocal count
            self.check_stop(started)
            frame = adapter.capture()
            self.check_stop(started)
            data, metadata = self.encoder(frame)
            (self.directory / name).write_bytes(data)
            count += 1
            self.log('frame', path=name, sha256=hashlib.sha256(data).hexdigest(), metadata=metadata)
            observation = self.classifier(frame, adapter)
            self.log('observation', path=name, observation=observation)
            return frame, observation

        try:
            fd = os.open(str(self.root / 'probe.lock'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, json.dumps({'pid': os.getpid(), 'run_id': self.run_id}).encode('utf-8'))
            self.check_stop(started)
            adapter = self.factory()
            adapter.connect()
            self.log('connected', metadata=adapter.metadata())
            frame, obs = capture('before.png')
            if obs.get('state') != 'battle_attack_marker':
                raise RuntimeError('Attack marker missing; no input allowed')
            descriptor = adapter.describe_skill(PLAN)
            self.log('skill_mapping', descriptor=descriptor)
            if self.approval is None:
                # In-memory evidence only; a JSON file cannot authorize execution.
                self.preview = {'plan': dict(PLAN), 'descriptor': descriptor,
                                'frame': frame, 'at': time.monotonic(),
                                'run_id': self.run_id, 'consumed': False}
                outcome = 'preview_ready'
            else:
                permit = self.approval
                if permit.get('consumed'):
                    raise RuntimeError('Preview already consumed')
                if not 0 <= time.monotonic() - permit['at'] <= 120:
                    raise RuntimeError('Preview expired; refresh and review again')
                if permit['plan'] != PLAN or permit['descriptor'] != descriptor:
                    raise RuntimeError('Plan/device mapping changed')
                if not adapter.same_skill_view(permit['frame'], frame, descriptor):
                    raise RuntimeError('Skill/party view changed; review a fresh preview')
                self.check_stop(started)
                # Persist intent BEFORE dispatch; any exception thereafter is ambiguous.
                permit['consumed'] = True
                intent = {'plan': PLAN, 'preview_run': permit['run_id'],
                          'descriptor': descriptor, 'status': 'dispatch_attempted'}
                with (self.directory / 'intent.json').open('x', encoding='utf-8') as stream:
                    json.dump(intent, stream, ensure_ascii=False, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                self.check_stop(started)
                attempted = True
                self.log('dispatch_attempted', **intent)
                adapter.press_skill_once(descriptor)
                self.log('dispatch_returned', meaning='Transport returned; skill effect unverified')
                for i in range(6):
                    self.cancel.wait(1.0)
                    capture('after-%02d.png' % i)
                outcome = 'sent_needs_review'
        except Stopped as exc:
            outcome = str(exc) + ('_after_dispatch' if attempted else '')
            self.log('stop_observed', reason=outcome)
        except Exception:
            outcome = 'dispatch_uncertain' if attempted else 'blocked'
            self.log('error', traceback=traceback.format_exc())
        finally:
            if adapter is not None:
                try:
                    adapter.close()
                    self.log('device_closed', metadata=adapter.metadata())
                except Exception:
                    errors.append(traceback.format_exc())
            if fd is not None:
                os.close(fd)
                try:
                    (self.root / 'probe.lock').unlink()
                except Exception:
                    errors.append(traceback.format_exc())
            if errors:
                outcome = 'cleanup_failed'
                self.preview = None
            self.result = {'mode': mode, 'outcome': outcome, 'frames_saved': count,
                           'dispatch_attempted': attempted, 'effect_verified': False,
                           'cleanup_errors': errors, 'elapsed_seconds': time.monotonic() - started}
            self.log('stopped', **self.result)
            (self.directory / 'result.json').write_text(json.dumps(self.result, indent=2), encoding='utf-8')
            self.state = 'stopped'
        return self.result
