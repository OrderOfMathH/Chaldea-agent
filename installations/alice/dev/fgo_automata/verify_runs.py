"""Verify stored evidence, without connecting to an emulator."""
import hashlib
import json
from pathlib import Path

from PIL import Image


def verify(directory):
    events = [json.loads(line) for line in (directory / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
    result = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
    if result.get('mode') in ('inspect', 'open', 'restart'):
        assert events[-1]['event'] == 'finished', 'Missing lifecycle terminal event'
        frames = [e for e in events if e['event'] == 'screenshot']
        assert len(frames) == len(list(directory.glob('*.png'))), 'Lifecycle frame count differs'
        for event in frames:
            path = directory / event['path']
            assert hashlib.sha256(path.read_bytes()).hexdigest() == event['sha256']
            with Image.open(path) as img:
                assert list(img.size) == event['resolution']; img.verify()
        intents = [e['action'] for e in events if e['event'] == 'intent']
        assert intents == result['app_actions']
        assert intents.count('close') <= 1 and intents.count('launch') <= 1
        assert result['battle_restored'] is False, 'App readiness cannot prove battle recovery'
        return {'run': directory.name, 'outcome': result['outcome'], 'verified_frames': len(frames)}
    frames = [event for event in events if event['event'] == 'frame']
    assert events[-1]['event'] == 'stopped', 'Missing terminal event'
    assert len(frames) == result['frames_saved'] == len(list(directory.glob('*.png'))), 'Frame count differs'
    for event in frames:
        path = directory / event['path']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == event['sha256']
        with Image.open(path) as img:
            assert list(img.size) == event['metadata']['shape'][1::-1]
            img.verify()
    close = [event for event in events if event['event'] == 'device_closed']
    if result['outcome'] in ('completed', 'stop_requested', 'preview_ready', 'sent_needs_review'):
        assert close and close[-1]['metadata']['native_disconnected']
        assert close[-1]['metadata']['running'] is False
        assert close[-1]['metadata']['prepared'] is False
        assert close[-1]['metadata']['task_name'] is None
        assert close[-1]['metadata']['screen_cleared']
    return {'run': directory.name, 'outcome': result['outcome'], 'verified_frames': len(frames)}


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    results = []
    for directory in sorted((root / 'runs').iterdir()):
        if directory.is_dir():
            try:
                results.append(verify(directory))
            except Exception as error:
                results.append({'run': directory.name, 'verification_error': str(error)})
    output = {'runs': results, 'lock_present': (root / 'probe.lock').exists()}
    (root / 'evidence' / 'run-verification.json').write_text(json.dumps(output, indent=2), encoding='utf-8')
    print(json.dumps(output, indent=2))
