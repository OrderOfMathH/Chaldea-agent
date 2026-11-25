"""Targeted B4 delta + affected producer contracts; no service/device creation."""
from pathlib import Path
import sys,os,json,hashlib,argparse,io,unittest,time,traceback
from unittest import mock
ROOT=Path(__file__).resolve().parents[3];APP=ROOT/'dev/fgo_automata'
sys.dont_write_bytecode=True
sys.path[:0]=[str(APP),str(ROOT/'dev/codex_bridge'),str(ROOT/'dev')]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def snapshot():
    files=[p for p in (ROOT/'dev/codex_bridge/runs/tasks').rglob('*') if p.is_file()]
    files += list((APP/'plans').glob('alice-max-t1*.json'))
    files += list(APP.glob('*.py'))+list((ROOT/'dev/codex_bridge').glob('*.py'))
    files += [p for p in (APP/'recognition').rglob('*') if p.is_file()]
    return {str(p.relative_to(ROOT)):dict(sha256=sha(p),mtime_ns=p.stat().st_mtime_ns) for p in sorted(set(files))}
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True);args=parser.parse_args()
    out=Path(args.out).resolve();home=APP/'evidence/t1_gap03_20261105'
    if out.parent!=home.resolve() or out.exists():raise ValueError('new_isolated_B4_run_required')
    out.mkdir(parents=True);before=snapshot();dump(out/'protected-before.json',before)
    denied=[];start=time.perf_counter()
    def write_ok(p):
        if isinstance(p,int):return
        if not Path(p).resolve().is_relative_to(out):
            denied.append('write:'+str(p));raise RuntimeError('isolated_write_boundary:'+str(p))
    def audit(event,args):
        if event in ('subprocess.Popen','os.system','os.startfile','socket.connect','socket.bind','socket.getaddrinfo','sqlite3.connect','ctypes.dlopen'):
            # Standard Python extension libraries may use ctypes, but the native
            # MuMu/device SDK is never needed by pixel-only tests.
            if event=='ctypes.dlopen' and not any(s in str(args).lower() for s in ('mumu','adb','sdk')):return
            denied.append(event);raise RuntimeError('offline_boundary:'+event)
        if event=='open':
            p,mode,flags=args
            if (isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)):write_ok(p)
        if event in ('os.mkdir','os.remove','os.rmdir','os.chmod','os.utime'):write_ok(args[0])
        if event in ('os.rename','os.link'):write_ok(args[0]);write_ok(args[1])
        if event=='os.symlink':raise RuntimeError('offline_symlink_forbidden')
    sys.addaudithook(audit)
    result={};log=io.StringIO()
    try:
        import device_session
        def no_device(*args,**kw):
            denied.append('DeviceSession/transport');raise RuntimeError('offline_device_constructor_forbidden')
        mock.patch.object(device_session.DeviceSession,'__init__',no_device).start()
        mock.patch.object(device_session.OwnedAdbTransport,'__init__',no_device).start()
        import test_t1_gap03 as delta
        import test_t1_native_readers03 as previous
        import test_current_t1_fields03 as base
        # Test boundary is active BEFORE importing/constructing any service.
        # These suites use no Store or DeviceSession at all; only tiny runtimes.
        delta.OUT=out/'delta';delta.OUT.mkdir();base.OUT=out/'affected';base.OUT.mkdir()
        previous.OUT=out/'previous';previous.OUT.mkdir()
        suite=unittest.defaultTestLoader.loadTestsFromModule(delta)
        for name in ('test_real_native_support_produce_recompute_original_consumer',
                     'test_saved_team_master_surface_and_wrong_stage_unknowns',
                     'test_twelve_original_actions_including_recovery_no_ready_fill'):
            suite.addTest(previous.NativeTests(name))
        for name in ('test_binding_old_attempt_and_generations','test_mid_inference_generation_change',
                     'test_verified_tamper_and_field_tamper','test_stale_sequence_not_republished'):
            suite.addTest(base.ContractTests(name))
        run=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
        result.update(tests=run.testsRun,failures=len(run.failures),errors=len(run.errors),test_success=run.wasSuccessful())
        from current_t1_adapter03 import registration_candidate
        from current_t1_fields03 import action_coverage
        dump(out/'registration-candidate.json',registration_candidate())
        dump(out/'original-actions.json',action_coverage(delta.PLAN,include_sl=True))
    except Exception:
        result.update(fatal_error=traceback.format_exc(),test_success=False)
    finally:
        (out/'tests.log').write_text(log.getvalue(),encoding='utf8')
        after=snapshot();dump(out/'protected-after.json',after)
        changed=[k for k in sorted(set(before)|set(after)) if before.get(k)!=after.get(k)]
        sources=[APP/n for n in ('current_t1_fields03.py','current_t1_adapter03.py','current_t1_native03.py',
            'test_t1_gap03.py','t1_pixel_evidence03.py','t1_event_evidence03.py','current_t1_card_components03.py','recognition/current_t1_fields03/manifest.json','recognition/t1_gap03/calibration.json')]+[Path(__file__)]
        dump(out/'pins.json',{str(p.relative_to(ROOT)):sha(p) for p in sources})
        frozen=out/'source';frozen.mkdir()
        for p in sources:(frozen/p.name).write_bytes(p.read_bytes())
        result.update(protected_count=len(before),changed=changed,denied=denied,elapsed_s=time.perf_counter()-start,
            real_device_connections=0,real_captures=0,game_inputs=0,model_calls=0,store_constructed=False,
            independent_acceptances=0,registration_changed=False,evidence_kind='saved_native_pixels_and_synthetic_contracts',
            device_latency_ms=None)
        dump(out/'result.json',result);print(json.dumps(result,ensure_ascii=False))
    return 0 if result.get('test_success') and not changed and not denied else 1
if __name__=='__main__':raise SystemExit(main())
