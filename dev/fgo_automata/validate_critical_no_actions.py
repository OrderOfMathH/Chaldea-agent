"""Persist a synthetic local early-failure/dry-run example, never a video result."""
import argparse
import json
from pathlib import Path
from critical_monitor import PerCardCriticalMonitor
from critical_close import LocalCloseController


class NoDevice:
    def app(self,*args,**kwargs):
        raise AssertionError('No device action permitted in this validation')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    context=dict(session_id='SYNTHETIC-NO-DEVICE',attempt_id='fixture-only',wave=3,turn=3,started_ms=1000)
    observation=dict(context,schema_version='critical-observation-1',source='manual_annotation',
        frame_id='fixture-frame',captured_ms=1100,phase='player_attack',position=1,actor_id='Louhi',
        value=False,confidence=1,damage_region_visible=True,evidence_id='SYNTHETIC-NOT-VIDEO',
        binding_evidence_id='SYNTHETIC-BINDING',proof_kind='validated_noncritical_damage',
        negative_validation_id='SYNTHETIC-MANUAL-NEGATIVE',coverage=dict(complete=True,occluded=False,max_gap_ms=33))
    monitor=PerCardCriticalMonitor(context,['Louhi']*3,[True]*3)
    early=monitor.feed(observation,1110)
    controller=LocalCloseController(args.output,NoDevice(),context,clock=lambda:1110)
    close=controller.request(early['close_request'])
    duplicate=controller.request(early['close_request'])
    result=dict(validation_kind='SYNTHETIC_NO_DEVICE_INPUT_NOT_VIDEO_INFERENCE',input=observation,
                early_result=early,close_result=close,duplicate_result=duplicate,
                game_actions=0,close_latency_ms=None,recovery_verified=False)
    (args.output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(status=close['status'],duplicate=duplicate['reason'],game_actions=0)))


if __name__=='__main__':main()
