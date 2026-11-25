"""Offline request/frame correlation for future sensors, Python 3.6 compatible.

References: Mash screen/client.rs and recognition_diagnostics.py (MIT);
Maa formation_session.py (AGPL) token/revision design. See source reuse report.
No controller, network, image library, or trust promotion is performed here.
"""
from copy import deepcopy
import hashlib
import math
import time
import uuid


def _timestamp(value):
    return type(value) in (float, int) and math.isfinite(value)


class FrameRequests:
    """One pending frame request per attempt; later requests supersede earlier ones.

    The byte representation is caller-defined (e.g. exact PNG bytes). The hash
    proves byte correspondence only, not pixel validity or recognition accuracy.
    """
    def __init__(self, request_id, plan_sha256, attempt_id):
        if not all(isinstance(s, str) and s for s in (request_id, plan_sha256, attempt_id)):
            raise ValueError('Request, plan hash and attempt are required')
        self.context = dict(request_id=request_id, plan_sha256=plan_sha256, attempt_id=attempt_id,
                            session_id=uuid.uuid4().hex)
        self.generation = 0
        self.counter = 0
        self.pending = None
        self.stopped = False
        self.last_diagnostic = None

    def issue(self, frame, captured_at, now=None, max_age=5):
        now = time.time() if now is None else now
        # A failed acquisition must invalidate the prior frame as well.
        self.pending = None
        self.last_diagnostic = dict(error='request_not_issued', frame_sha256=None)
        if self.stopped:
            raise ValueError('Observation session stopped')
        if not isinstance(frame, (bytes, bytearray)) or not frame or len(frame) > 32*1024*1024:
            self.last_diagnostic = dict(error='frame_unavailable', frame_sha256=None)
            raise ValueError('Missing or oversized frame')
        if (not _timestamp(now) or not _timestamp(captured_at) or not _timestamp(max_age) or
                not 0 <= now-captured_at <= max_age):
            self.last_diagnostic['error'] = 'frame_time_invalid'
            raise ValueError('Frame time invalid or stale')
        self.counter += 1
        frozen = bytes(frame)
        meta = dict(self.context, id=self.counter, generation=self.generation,
                    frame_sha256=hashlib.sha256(frozen).hexdigest(), captured_at_unix=captured_at)
        self.pending = (deepcopy(meta), frozen)
        self.last_diagnostic = dict(error=None, frame_sha256=meta['frame_sha256'])
        return deepcopy(meta)

    def accept(self, response, now=None, max_age=5):
        if self.stopped or self.pending is None:
            raise ValueError('No pending frame request')
        expected, frame = self.pending
        if not isinstance(response, dict) or any(
                type(response.get(k)) is not type(v) or response.get(k) != v
                for k, v in expected.items()):
            raise ValueError('Response does not match request, attempt, generation or frame')
        now = time.time() if now is None else now
        if (not _timestamp(now) or not _timestamp(max_age) or
                not 0 <= now-expected['captured_at_unix'] <= max_age):
            self.pending = None
            raise ValueError('Response frame expired')
        if not isinstance(response.get('result'), dict):
            raise ValueError('Missing sensor result')
        result = deepcopy(response['result'])
        # Upstream source labels cannot grant permission to our preflight.
        result['source'] = 'unverified_external'
        envelope = dict(expected, result=result, source='unverified_external',
                        device_dispatch=False)
        self.pending = None
        return envelope, frame

    def invalidate(self, reason):
        self.generation += 1
        self.pending = None
        self.last_diagnostic = dict(error=str(reason), frame_sha256=None)

    def stop(self):
        self.invalidate('stopped')
        self.stopped = True
