"""Bounded READ-ONLY sampling using the existing lease/capture/03/06 contracts.

No UI, game input, app lifecycle command, training or executable promotion.
Each run ends and becomes stale; archived receipts are never retimestamped.
"""
import argparse
from copy import deepcopy
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'dev/fgo_automata'
sys.path[:0]=[str(ROOT/'dev'),str(APP),str(ROOT/'dev/codex_bridge')]
from codex_bridge.clock_contract import read_clock
from codex_bridge.monitor_reader import read_monitor
from execution_owner import DeviceLease
from mumu_capture import NativeMuMuCapture
from mumu_lifecycle import MuMuLifecycle,PACKAGE
from vision03_candidates import CandidateFrame

KNOWN_NATIVE_SHA='599eb71f2313f52a924071585ae2e824ca64ccd1154782f8c521e6294ad4ce8c'


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(8*1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def save(path,value):
    path=Path(path)
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    temporary.replace(path)


def inventory():
    # Never persist raw process command lines, which can contain credentials.
    code="$p=Get-CimInstance Win32_Process; $p | ForEach-Object { [pscustomobject]@{pid=$_.ProcessId;parent=$_.ParentProcessId;name=$_.Name;controller=([bool]($_.Name -match 'BBchannel|adb.*capture' -or ($_.Name -match 'python' -and $_.CommandLine -match 'sampling04_capture|live_monitor|bbq_supervised_trial|nbb_trial_monitor|native_host|capture_worker')));script=if($_.CommandLine -match '(sampling04_capture|live_monitor|bbq_supervised_trial|nbb_trial_monitor|native_host|capture_worker)'){$Matches[1]}else{$null}} } | ConvertTo-Json -Compress"
    proc=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10,check=True,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    rows=json.loads(proc.stdout.decode('utf-8-sig'))
    by_id={r['pid']:r for r in rows};own=set();pid=os.getpid()
    while pid in by_id and pid not in own:
        own.add(pid);pid=by_id[pid]['parent']
    relevant=[dict(r,self_process_or_launcher=r['pid'] in own) for r in rows
        if r['controller'] or re.search('MuMu|BBchannel|python',r['name'],re.I)]
    conflicts=[r for r in relevant if r['controller'] and not r['self_process_or_launcher']]
    return dict(pid=os.getpid(),processes=relevant,conflicts=conflicts,
        interpretation='point-in-time process audit plus cooperative global lease; not proof against uncooperative hidden controllers')


class ReadOnlyLifecycle(MuMuLifecycle):
    def app(self,*args,**kwargs):raise PermissionError('sampling04_no_game_lifecycle_authority')

    def shell(self,*args):
        allowed=[('am','get-current-user'),('pm','list','packages','--user','0',PACKAGE),
            ('ps','-A','-o','PID,NAME'),('dumpsys','activity','activities'),
            ('cat','/proc/sys/kernel/random/boot_id'),('cat','/proc/uptime'),
            ('getprop','ro.build.version.release'),('dumpsys','package',PACKAGE)]
        if tuple(args) not in allowed:raise PermissionError('sampling04_shell_not_readonly_allowlisted')
        return super().shell(*args)


def capture_run(output,install,instance=0,frames=4,interval_ms=500):
    from PIL import Image
    output=Path(output).resolve()
    if output.exists():raise FileExistsError('Preserve old evidence; choose a new output directory')
    if not 1<=frames<=20 or not 100<=interval_ms<=5000:raise ValueError('Bounded capture required')
    output.mkdir(parents=True);publication=output/'publication';publication.mkdir()
    record=dict(schema_version='sampling04-capture-run-1',game_actions=0,device_dispatch=False,
        owner=None,frames=[],error=None,outcome='starting',family_status='unresolved',independent_test_battles=0)
    dependencies=[Path(__file__),APP/'execution_owner.py',APP/'mumu_capture.py',APP/'mumu_lifecycle.py',
        APP/'vision03_candidates.py',ROOT/'dev/codex_bridge/monitor_reader.py',
        ROOT/'dev/codex_bridge/clock_contract.py',APP/'plans/alice-max-t1-test-1.0.json']
    record['dependency_sha256_start']={str(p.relative_to(ROOT)):sha(p) for p in dependencies}
    source=None;last=None;started=read_clock();records=[]
    try:
        save(output/'inventory-before.json',before:=inventory())
        if before['conflicts']:raise RuntimeError('Existing controller/collector must explicitly transfer ownership')
        if not started['domain_id'] or started['now_ms'] is None:raise RuntimeError('Same-boot host clock unavailable')
        session='04-readonly-'+uuid.uuid4().hex
        binding=dict(session_id=session,plan_sha256=sha(APP/'plans/alice-max-t1-test-1.0.json'),
            quest_attempt_id='unbound-capture-'+uuid.uuid4().hex,wave=None,turn=None,
            phase='readonly_sampling',state_version=0,identity_generation=0,card_generation=0)
        # Routing context only: this does not assert current quest/attempt/T1.
        record.update(binding=binding,binding_scope='unbound observation-only sampling, not execution state',clock_start=started)
        with DeviceLease('04-readonly-sampling',uuid.uuid4().hex,started,1) as lease:
            record['owner']=lease.owner
            save(output/'inventory-owned.json',during:=inventory())
            if during['conflicts']:raise RuntimeError('Another controller appeared before connection')
            identity=dict(collector_id='04-existing-mumu-capture',capture_session_id=uuid.uuid4().hex,
                generation=1,device_session_id=lease.owner['device_session_id'])
            save(publication/'collector-identity.json',identity)
            life=ReadOnlyLifecycle(install,instance);info=life.connect();state=life.state()
            record['device_before']=dict(instance=instance,package=PACKAGE,expected_region='JP',state=state,
                index=info.get('index'),pid=info.get('pid'),created_timestamp=info.get('created_timestamp'))
            record['android_clock']=dict(boot_id=life.shell('cat','/proc/sys/kernel/random/boot_id').strip(),
                uptime_raw=life.shell('cat','/proc/uptime').strip(),
                role='Android diagnostic clock, NEVER mixed with host envelope clock')
            record['android_version']=life.shell('getprop','ro.build.version.release').strip()
            package_text=life.shell('dumpsys','package',PACKAGE)
            version=re.search(r'versionName=([^\s]+)',package_text)
            record['app_version']=version.group(1) if version else None
            dll=Path(install)/'nx_device/12.0/shell/sdk/external_renderer_ipc.dll'
            native_hash=sha(dll) if dll.is_file() else None
            use_native=bool(state['pids'] and state['foreground_package']==PACKAGE and native_hash==KNOWN_NATIVE_SHA)
            if use_native:
                source=NativeMuMuCapture(install,instance,lifecycle=life)
                record['capture_backend']=source.connect()
            else:
                record['capture_backend']=dict(backend='existing_MuMuLifecycle.capture_android_display',
                    native_used=False,reason='FGO_not_foreground_or_native_ABI_not_reviewed',native_dll_sha256=native_hash)
            life_start=read_clock()['now_ms']
            lifecycle=dict(identity,status='running',started_ms=life_start,heartbeat_ms=life_start,ended_ms=None)
            save(output/'lifecycle-start.json',lifecycle)
            for sequence in range(1,frames+1):
                if (output/'STOP').exists():record['outcome']='stopped_by_marker';break
                if not lease.held():raise RuntimeError('Device lease lost')
                if life.state()['foreground_package']!=state['foreground_package']:
                    raise RuntimeError('Android foreground changed; no navigation/recovery attempted')
                stamp=read_clock()
                if source:
                    rgb=source.capture();capture_end=read_clock()['now_ms']
                    image=Image.fromarray(rgb);pixel_sha=hashlib.sha256(rgb.tobytes()).hexdigest()
                else:
                    png,_=life.capture();capture_end=read_clock()['now_ms']
                    image=Image.open(io.BytesIO(png)).convert('RGB');pixel_sha=hashlib.sha256(image.tobytes()).hexdigest()
                path=publication/('frame-%04d.png'%sequence)
                image.save(path,compress_level=1)
                frame_id=identity['capture_session_id']+':'+str(sequence)
                packet=CandidateFrame(path,binding,frame_id)
                published=read_clock();lifecycle.update(heartbeat_ms=published['now_ms'])
                clock={k:stamp[k] for k in ('host_id','boot_id','domain_id','source','unit')}
                clock.update(captured_ms=stamp['now_ms'],published_ms=published['now_ms'],unix_ms=stamp['unix_ms'])
                frame=dict(frame_id=frame_id,sequence=sequence,sha256=sha(path),relative_path=path.name,
                    width=image.width,height=image.height,evidence_kind='real_capture')
                receipt=dict(binding=deepcopy(binding),frame=frame,clock=clock,lifecycle=deepcopy(lifecycle))
                envelope=packet.envelope(receipt)
                save(publication/'observation.json',envelope)
                now=read_clock()
                review=read_monitor(publication,binding,identity,now=now)
                reviewed=read_clock()
                if not review['current_capture_candidate'] or review['device_dispatch'] or review['live_observation']:
                    raise RuntimeError('Read-only candidate integration did not retain expected separation: '+str(review['blockers']))
                row=dict(frame=frame,receipt=receipt,capture_completed_ms=capture_end,
                    publication_completed_ms=now['now_ms'],reader_completed_ms=reviewed['now_ms'],
                    inference_ms=None,upload_completed_ms=None,pixel_sha256=pixel_sha,
                    viewport=[0,0,image.width,image.height],transform='none; native RGB conversion inherited; PNG pixel-preserving',
                    packet_path='candidate-%04d.json'%sequence,review_path='review-%04d.json'%sequence,
                    status='real_frame_candidate_not_independently_verified')
                save(output/row['packet_path'],packet.packet)
                save(output/row['review_path'],review)
                save(output/('envelope-%04d.json'%sequence),envelope)
                records.append(row);last=envelope
                save(output/'frames.json',records)
                time.sleep(interval_ms/1000)
            if record['outcome']=='starting':record['outcome']='readonly_capture_complete'
            if source:source.close();record['capture_cleanup']=source.metadata();source=None
            ended=read_clock();lifecycle.update(status='stopped',heartbeat_ms=ended['now_ms'],ended_ms=ended['now_ms'])
            save(output/'lifecycle-end.json',lifecycle)
            if last:
                terminal=deepcopy(last);terminal['lifecycle']=deepcopy(lifecycle)
                save(publication/'observation.json',terminal)
                save(publication/'result.json',dict(outcome=record['outcome'],game_actions=0))
                save(output/'review-after-stop.json',read_monitor(publication,binding,identity,now=read_clock()))
            record['lease_held_before_release']=lease.held()
    except Exception as exc:
        record.update(outcome='blocked_or_failed_without_game_input',error=type(exc).__name__+': '+str(exc))
        if last:
            terminal=deepcopy(last);end=read_clock()['now_ms']
            terminal['lifecycle'].update(status='failed',ended_ms=end,heartbeat_ms=end)
            save(publication/'observation.json',terminal)
    finally:
        if source:source.close();record['capture_cleanup']=source.metadata()
        record['frames']=records
        record['finished_clock']=read_clock()
        record['dependency_sha256_end']={str(p.relative_to(ROOT)):sha(p) for p in dependencies}
        record['dependencies_unchanged']=record['dependency_sha256_start']==record['dependency_sha256_end']
        record['probe_lock_present_after_exit']=(APP/'probe.lock').exists()
        save(output/'result.json',record)
    return record


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path);p.add_argument('--install',required=True)
    p.add_argument('--instance',type=int,default=0);p.add_argument('--frames',type=int,default=4)
    p.add_argument('--interval-ms',type=int,default=500)
    a=p.parse_args();r=capture_run(a.output,a.install,a.instance,a.frames,a.interval_ms)
    print(json.dumps(dict(outcome=r['outcome'],frames=len(r['frames']),error=r['error'],game_actions=0),ensure_ascii=False))
    sys.exit(1 if r['error'] else 0)
