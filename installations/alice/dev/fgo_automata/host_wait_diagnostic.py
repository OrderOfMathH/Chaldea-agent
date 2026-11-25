"""Read-only Windows process/wait-chain inspector; no emulator commands.

The caller must bound this helper process. Synchronous WCT itself cannot be
cancelled. Unknown/access denied stays unknown. Never terminates the inspected
process or any of its descendants.
"""
import ctypes as c
import json,sys,time
from ctypes import wintypes as w

def emit(value):print(json.dumps(value,ensure_ascii=True),flush=True)

def inspect(pid,expected_parent=None):
    import psutil
    p=psutil.Process(pid)
    processes=[p]+p.children(recursive=True)
    rows=[]
    for proc in processes:
        try:
            rows.append(dict(pid=proc.pid,ppid=proc.ppid(),name=proc.name(),created=proc.create_time(),
                status=proc.status(),argv=proc.cmdline(),cpu=proc.cpu_times()._asdict(),threads=[t.id for t in proc.threads()]))
        except psutil.Error as exc:rows.append(dict(pid=proc.pid,error=str(exc)))
    emit(dict(event='process_snapshot',inspected_pid=pid,monotonic_ns=time.monotonic_ns(),processes=rows))
    if expected_parent is not None:
        try:
            from host_thread_context import contexts
            contexts(pid,expected_parent,rows[0].get('threads',[]),emit)
        except Exception as exc:emit(dict(event='thread_context_unavailable',error=str(exc)))
    class Lock(c.Structure):_fields_=[('name',w.WCHAR*128),('timeout',c.c_longlong),('alertable',w.BOOL)]
    class Thread(c.Structure):_fields_=[('pid',w.DWORD),('tid',w.DWORD),('wait',w.DWORD),('switches',w.DWORD)]
    class Detail(c.Union):_fields_=[('lock',Lock),('thread',Thread)]
    class Node(c.Structure):_fields_=[('type',c.c_int),('status',c.c_int),('detail',Detail)]
    api=c.WinDLL('advapi32',use_last_error=True)
    api.OpenThreadWaitChainSession.argtypes=[w.DWORD,c.c_void_p];api.OpenThreadWaitChainSession.restype=c.c_void_p
    api.CloseThreadWaitChainSession.argtypes=[c.c_void_p];api.CloseThreadWaitChainSession.restype=None
    api.GetThreadWaitChain.argtypes=[c.c_void_p,c.c_size_t,w.DWORD,w.DWORD,c.POINTER(w.DWORD),c.POINTER(Node),c.POINTER(w.BOOL)]
    api.GetThreadWaitChain.restype=w.BOOL
    handle=api.OpenThreadWaitChainSession(0,None)
    if not handle:raise OSError(c.get_last_error(),'OpenThreadWaitChainSession')
    try:
        for proc in rows:
            for tid in proc.get('threads',[])[:32]:
                nodes=(Node*16)();count=w.DWORD(16);cycle=w.BOOL()
                ok=api.GetThreadWaitChain(handle,0,1|4,tid,c.byref(count),nodes,c.byref(cycle))
                parsed=[]
                if ok:
                    for node in nodes[:min(count.value,16)]:
                        row=dict(type=node.type,status=node.status)
                        if node.type==8:row.update(pid=node.detail.thread.pid,tid=node.detail.thread.tid,
                            wait_time=node.detail.thread.wait,context_switches=node.detail.thread.switches)
                        else:row['object_name']=node.detail.lock.name
                        parsed.append(row)
                emit(dict(event='wait_chain',pid=proc['pid'],tid=tid,ok=bool(ok),error=None if ok else c.get_last_error(),
                    cycle=bool(cycle.value) if ok else None,nodes=parsed))
    finally:api.CloseThreadWaitChainSession(handle)

if __name__=='__main__':
    try:inspect(int(sys.argv[1]),int(sys.argv[2]) if len(sys.argv)>2 else None)
    except Exception as exc:emit(dict(event='inspection_error',error=type(exc).__name__,detail=str(exc)))
