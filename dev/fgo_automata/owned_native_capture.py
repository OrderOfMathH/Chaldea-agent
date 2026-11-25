"""Bounded SDK call isolation INSIDE one DeviceSession capture backend.

Child has no ADB/lifecycle/input/lease and never captures without one parent
request. Parent alone owns guards, source publication and all device decisions.
"""
import hashlib,io,json,queue,subprocess,sys,threading,time,uuid
from pathlib import Path

PREFIX='AUTOMATA_NATIVE_REPLY '

def encode(raw,size):
    import numpy as np
    from PIL import Image
    w,h=size
    if type(w) is not int or type(h) is not int or len(raw)!=w*h*4 or not (0<w<=4096 and 0<h<=4096):raise ValueError('native_raw_geometry_invalid')
    rgb=np.frombuffer(raw,dtype=np.uint8).reshape(h,w,4)[::-1,:,:3].copy()
    out=io.BytesIO();Image.fromarray(rgb,'RGB').save(out,format='PNG',compress_level=1)
    return out.getvalue(),dict(raw_sha256=hashlib.sha256(raw).hexdigest(),raw_bytes=len(raw),
        decoded_RGB_sha256=hashlib.sha256(rgb).hexdigest(),row_bytes=w*4,
        raw_hash_domain='original_MuMu_SDK_buffer_bytes_sha256',pixel_hash_domain='original_resolution_row_major_RGB_bytes',
        png_hash_domain='lossless_RGB_png_derived_from_MuMu_SDK_raw_sha256',original_adb_png=False,
        conversion='bottom_up_RGBA_to_top_down_RGB_no_resize',pixel_layout_basis='existing_capture_conversion_requires_current_readonly_comparison')

class OwnedNativeCapture:
    def __init__(self,session):
        self.session=session;self.closed=False;self.queue=queue.Queue();self.seq=0
        path=str(Path(__file__).resolve());argv=[path,'worker',str(session.adapter.install),str(session.adapter.instance),str(session.directory.resolve())]
        code='import sys,runpy;sys.path[:]=%r;sys.argv=%r;runpy.run_path(%r,run_name="__main__")'%(sys.path,argv,path)
        self.proc=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-c',code],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.noise=[];self.errors=[]
        def read():
            for line in iter(self.proc.stdout.readline,b''):
                if line.startswith(PREFIX.encode()):
                    try:self.queue.put(json.loads(line[len(PREFIX):]))
                    except Exception as exc:self.queue.put(dict(error=str(exc)))
                else:self.noise.append(line.decode('utf8','replace')[:1000])
            self.queue.put(dict(error='native_worker_exited'))
        def stderr():
            for line in iter(self.proc.stderr.readline,b''):self.errors.append(line.decode('utf8','replace')[:1000])
        threading.Thread(target=read,daemon=True).start();threading.Thread(target=stderr,daemon=True).start()
        try:
            ready=self._receive('ready');self.metadata=ready['metadata']
            from execution_timing import CLOCK,valid_clock
            now=session.clock()
            if not valid_clock(ready.get('clock')) or any(ready['clock'].get(k)!=now.get(k) for k in CLOCK):
                raise RuntimeError('native_worker_host_clock_unbound')
            session._log('native_capture_leaf_connected',worker_pid=self.proc.pid,metadata=self.metadata,
                controls_device=False,captures_without_request=False)
        except Exception:self.close(force=True);raise
    def _receive(self,request):
        end=time.monotonic()+self.session.command_timeout
        while True:
            self.session._check();self.session._check_capture_deadline()
            left=end-time.monotonic()
            if left<=0:raise RuntimeError('native_capture_leaf_timeout_no_retry')
            try:reply=self.queue.get(timeout=min(.05,left))
            except queue.Empty:continue
            if reply.get('request_id')!=request or reply.get('error'):raise RuntimeError('native_capture_leaf_failed:'+str(reply))
            return reply
    def capture(self):
        if self.closed:raise RuntimeError('native_capture_leaf_closed')
        self.seq+=1;request=uuid.uuid4().hex
        path=self.session.directory/(self.session.session_id+'-native-'+str(self.seq)+'.rgba')
        msg=dict(request_id=request,op='capture',raw_path=str(path.resolve()),display=self.session.binding['logical_display_id'])
        self.session._log('native_capture_leaf_requested',request=msg,worker_pid=self.proc.pid)
        sent=self.session.clock()
        self.proc.stdin.write((json.dumps(msg)+'\n').encode());self.proc.stdin.flush()
        try:reply=self._receive(request)
        except Exception:self.close(force=True);raise
        raw=path.read_bytes()
        if reply['raw_path']!=str(path.resolve()) or hashlib.sha256(raw).hexdigest()!=reply['raw_sha256']:
            raise RuntimeError('native_raw_reply_hash_or_path_changed')
        from execution_timing import CLOCK,valid_clock
        now=self.session.clock();stamps=[sent,reply['captured']['started'],reply['captured']['completed'],now]
        if (not all(valid_clock(c) and all(c.get(k)==now.get(k) for k in CLOCK) for c in stamps) or
                any(a['now_ms']>b['now_ms'] for a,b in zip(stamps,stamps[1:]))):
            raise RuntimeError('native_capture_clock_or_order_changed')
        self.session._log('native_capture_leaf_returned',reply=reply)
        return raw,reply['resolution'],dict(self.metadata,raw_original_path=str(path.resolve()),
            sdk_display_id=reply['display'],sdk_capture_clock=reply['captured'],sdk_request_id=request)
    def close(self,force=False):
        if self.closed:return
        self.closed=True
        try:
            if self.proc.poll() is None:
                if not force:
                    try:self.proc.stdin.close();self.proc.wait(timeout=.5)
                    except (OSError,subprocess.TimeoutExpired):force=True
                if force and self.proc.poll() is None:self.proc.kill();self.proc.wait(timeout=1)
        finally:
            self.session._log('native_capture_leaf_closed',worker_pid=self.proc.pid,forced=force,
                exit_code=self.proc.returncode,stdout_noise=self.noise[-8:],stderr=self.errors[-8:])

def worker():
    from mumu_capture import NativeCaptureLeaf
    from clock_contract import read_clock
    install,instance,directory=sys.argv[2:];directory=Path(directory).resolve();leaf=None
    def emit(r):print(PREFIX+json.dumps(r,ensure_ascii=True),flush=True)
    try:
        # Clock identity initialization may run a bounded host CIM query once.
        # Complete it BEFORE ready; frame clocks still bracket the real SDK call.
        clock=read_clock()
        if clock.get('error') or clock.get('now_ms') is None:raise RuntimeError('native_worker_clock_unavailable')
        leaf=NativeCaptureLeaf(install,int(instance));emit(dict(request_id='ready',metadata=leaf.metadata,clock=clock))
        for line in sys.stdin:
            msg=json.loads(line);request=msg.get('request_id')
            try:
                path=Path(msg['raw_path']).resolve()
                if msg['op']!='capture' or path.parent!=directory or path.exists():raise ValueError('native_capture_request_invalid')
                started=read_clock();raw,size,display=leaf.capture(msg['display']);ended=read_clock()
                path.write_bytes(raw)
                emit(dict(request_id=request,raw_path=str(path),raw_sha256=hashlib.sha256(raw).hexdigest(),
                    resolution=size,display=display,captured=dict(started=started,completed=ended)))
            except Exception as exc:emit(dict(request_id=request,error=str(exc)));break
    except Exception as exc:emit(dict(request_id='ready',error=str(exc)))
    finally:
        if leaf:leaf.close()

if __name__=='__main__' and len(sys.argv)>1 and sys.argv[1]=='worker':worker()
