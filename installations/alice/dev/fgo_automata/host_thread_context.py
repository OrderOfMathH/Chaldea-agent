"""Bounded diagnostic for the caller's own x64 command wrapper, never MuMu VM.

Copies CONTEXT while briefly suspended, always resumes before file parsing.
Module/RVA is direct evidence; stack address scanning is NOT an unwound stack.
No debugger attach, symbol download, device command or game-process access.
ABI: Microsoft winnt CONTEXT (x86 64-bit), GetThreadContext, PSAPI MODULEINFO.
"""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct

class Context(c.Structure):
    _fields_=[('homes',c.c_ulonglong*6),('flags',w.DWORD),('mxcsr',w.DWORD),('segments',w.WORD*6),
        ('eflags',w.DWORD),('debug',c.c_ulonglong*6),('regs',c.c_ulonglong*17),('tail',c.c_byte*976)]

class ModuleInfo(c.Structure):
    _fields_=[('base',c.c_void_p),('size',w.DWORD),('entry',c.c_void_p)]

def export_names(path):
    """Local PE exports only. No private symbols or network search."""
    data=Path(path).read_bytes();pe=struct.unpack_from('<I',data,60)[0]
    if data[:2]!=b'MZ' or data[pe:pe+4]!=b'PE\0\0':return []
    count=struct.unpack_from('<H',data,pe+6)[0];size=struct.unpack_from('<H',data,pe+20)[0];opt=pe+24
    if struct.unpack_from('<H',data,opt)[0]!=0x20b:return []
    exp_rva=struct.unpack_from('<I',data,opt+112)[0];sections=[]
    for n in range(count):
        pos=opt+size+n*40;vs,va,rs,rp=struct.unpack_from('<IIII',data,pos+8);sections.append((va,max(vs,rs),rp))
    def offset(rva):
        for va,size,rp in sections:
            if va<=rva<va+size:return rp+rva-va
        raise ValueError('PE_export_RVA_outside_section')
    if not exp_rva:return []
    fields=struct.unpack_from('<IIHHIIIIIII',data,offset(exp_rva));nf,nn,funcs,names,ords=fields[6:]
    if nf>100000 or nn>100000:raise ValueError('PE_export_count_exceeded')
    result=[]
    for i in range(nn):
        nrva=struct.unpack_from('<I',data,offset(names)+i*4)[0];ordinal=struct.unpack_from('<H',data,offset(ords)+i*2)[0]
        if ordinal>=nf:continue
        rva=struct.unpack_from('<I',data,offset(funcs)+ordinal*4)[0];start=offset(nrva);end=data.find(b'\0',start,start+1024)
        if end<0:continue
        result.append((rva,data[start:end].decode('ascii','replace')))
    return sorted(result)

def contexts(pid,expected_parent,threads,emit,*,expected_name='MuMuManager.exe'):
    import psutil
    p=psutil.Process(pid)
    if p.ppid()!=expected_parent or p.name().casefold()!=expected_name.casefold():raise ValueError('diagnostic_wrapper_identity_changed')
    if c.sizeof(c.c_void_p)!=8 or c.sizeof(Context)!=1232 or Context.regs.offset!=120:raise ValueError('x64_context_ABI_required')
    k=c.WinDLL('kernel32',use_last_error=True)
    for name,args,result in [('OpenProcess',[w.DWORD,w.BOOL,w.DWORD],w.HANDLE),('OpenThread',[w.DWORD,w.BOOL,w.DWORD],w.HANDLE),
        ('CloseHandle',[w.HANDLE],w.BOOL),('SuspendThread',[w.HANDLE],w.DWORD),('ResumeThread',[w.HANDLE],w.DWORD),
        ('GetThreadContext',[w.HANDLE,c.c_void_p],w.BOOL),('IsWow64Process',[w.HANDLE,c.POINTER(w.BOOL)],w.BOOL),
        ('K32EnumProcessModules',[w.HANDLE,c.POINTER(w.HMODULE),w.DWORD,c.POINTER(w.DWORD)],w.BOOL),
        ('K32GetModuleInformation',[w.HANDLE,w.HMODULE,c.POINTER(ModuleInfo),w.DWORD],w.BOOL),
        ('K32GetModuleFileNameExW',[w.HANDLE,w.HMODULE,w.LPWSTR,w.DWORD],w.DWORD),
        ('ReadProcessMemory',[w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)],w.BOOL)]:
        fn=getattr(k,name);fn.argtypes=args;fn.restype=result
    process=k.OpenProcess(0x400|0x10,False,pid)
    if not process:raise OSError(c.get_last_error(),'OpenProcess')
    try:
        wow=w.BOOL()
        if not k.IsWow64Process(process,c.byref(wow)) or wow.value:raise ValueError('native_x64_wrapper_required')
        handles=(w.HMODULE*512)();needed=w.DWORD();modules=[]
        if not k.K32EnumProcessModules(process,handles,c.sizeof(handles),c.byref(needed)) or needed.value>c.sizeof(handles):
            raise OSError(c.get_last_error(),'EnumProcessModules')
        for h in handles[:needed.value//c.sizeof(w.HMODULE)]:
            info=ModuleInfo();name=c.create_unicode_buffer(32768)
            if k.K32GetModuleInformation(process,h,c.byref(info),c.sizeof(info)) and k.K32GetModuleFileNameExW(process,h,name,len(name)):
                modules.append(dict(base=info.base,size=info.size,path=name.value))
        def locate(address):
            for mod in modules:
                if mod['base']<=address<mod['base']+mod['size']:
                    return dict(address=hex(address),module=mod['path'],rva=hex(address-mod['base']))
            return dict(address=hex(address),module=None,rva=None)
        exports={}
        for tid in threads[:6]:
            thread=k.OpenThread(0x2|0x8|0x40,False,tid)
            if not thread:emit(dict(event='thread_context_error',tid=tid,error=c.get_last_error()));continue
            suspended=False
            try:
                buf=c.create_string_buffer(c.sizeof(Context)+16);addr=(c.addressof(buf)+15)&~15;ctx=Context.from_address(addr);ctx.flags=0x100003
                previous=k.SuspendThread(thread)
                if previous==0xffffffff:raise OSError(c.get_last_error(),'SuspendThread')
                suspended=True
                try:
                    if not k.GetThreadContext(thread,addr):raise OSError(c.get_last_error(),'GetThreadContext')
                    rip,rsp=ctx.regs[16],ctx.regs[4]
                    stack=c.create_string_buffer(512);got=c.c_size_t()
                    copied=k.ReadProcessMemory(process,rsp,stack,512,c.byref(got))
                    addresses=struct.unpack('<'+'Q'*(got.value//8),stack.raw[:got.value//8*8]) if copied else []
                finally:
                    resumed=k.ResumeThread(thread);suspended=False
                    if resumed==0xffffffff:raise OSError(c.get_last_error(),'ResumeThread')
                row=dict(event='thread_context',pid=pid,tid=tid,pc=locate(rip),rsp=hex(rsp),
                    prior_suspend_count=previous,resume_return=resumed,stack_kind='address_scan_not_unwound',
                    stack_module_candidates=[dict(stack_offset=i*8,**locate(a)) for i,a in enumerate(addresses) if locate(a)['module']][:12])
                mod=row['pc']['module']
                if mod:
                    if mod not in exports:
                        try:exports[mod]=export_names(mod)
                        except Exception:exports[mod]=[]
                    matches=[x for x in exports[mod] if x[0]<=int(row['pc']['rva'],16)]
                    if matches:
                        rva,name=matches[-1];row['pc']['nearest_export_candidate']=name;row['pc']['export_displacement']=int(row['pc']['rva'],16)-rva
                emit(row)
            except Exception as exc:emit(dict(event='thread_context_error',pid=pid,tid=tid,error=str(exc)))
            finally:
                if suspended:k.ResumeThread(thread)
                k.CloseHandle(thread)
    finally:k.CloseHandle(process)
