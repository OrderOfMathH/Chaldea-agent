"""No-input arming check for a supervised trial; fresh frames are mandatory.

Caller must use the same current run and recheck immediately before committing
an attack. Passing does not verify recognizers or authorize any new action.
"""
import json
import math
from pathlib import Path


def check_trial_ready(directory, now_ms, max_age_ms=500, require_recording=True):
    directory = Path(directory)
    if (type(now_ms) not in (int, float) or not math.isfinite(now_ms) or
            type(max_age_ms) not in (int, float) or not 0 < max_age_ms <= 5000):
        return dict(ready=False, reason='invalid_clock_or_freshness')
    if (directory/'result.json').exists() or (directory/'STOP').exists():
        return dict(ready=False, reason='observer_finished_or_stopped')
    try:
        state = json.loads((directory/'status.json').read_text(encoding='utf-8'))
        latest = json.loads((directory/'latest.json').read_text(encoding='utf-8'))
        if state.get('phase') != 'ready_readonly':
            return dict(ready=False, reason='observer_not_ready')
        age = now_ms-latest['captured_ms']
        if not math.isfinite(age) or not 0 <= age <= max_age_ms or latest.get('expired') is not False:
            return dict(ready=False, reason='frame_not_fresh')
        if type(latest.get('frame_id')) is not int or latest['frame_id'] < 2:
            return dict(ready=False, reason='insufficient_frames')
        if require_recording:
            sidecar = directory/'capture-times.jsonl'
            if not sidecar.exists():
                return dict(ready=False, reason='recording_not_started')
            # Bounded tail read, since long recordings can have many frames.
            with sidecar.open('rb') as stream:
                stream.seek(max(0, sidecar.stat().st_size-4096))
                rows = stream.read().splitlines()
            recording = json.loads(rows[-1])
            recording_age = now_ms-recording['captured_ms']
            if not math.isfinite(recording_age) or not 0 <= recording_age <= max_age_ms:
                return dict(ready=False, reason='recording_not_fresh')
            if not (directory/'capture-original.mkv').is_file():
                return dict(ready=False, reason='recording_file_missing')
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return dict(ready=False, reason='incomplete_or_invalid_evidence')
    return dict(ready=True, reason='fresh_observer_and_recording', frame_id=latest['frame_id'], age_ms=age)
