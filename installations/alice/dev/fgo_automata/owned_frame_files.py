"""Windows read-share-only seals for immutable current-frame evidence.

No device/clock/controller. A seal denies writes/deletes/renames until closed;
hashes are checked after acquiring the handles, never cached by timestamps.
"""
import ctypes,hashlib,os
from pathlib import Path

def files(frame):
    values=[(str(Path(frame['original_path']).resolve()),frame['sha256'])]
    p=frame.get('capture_provenance') or {}
    if p:values.append((str(Path(p['raw_original_path']).resolve()),p['raw_sha256']))
    if p.get('transport_original_path'):values.append((str(Path(p['transport_original_path']).resolve()),p['transport_sha256']))
    return tuple(values)


class FrameFiles:
    def __init__(self,frame):
        if os.name!='nt':raise ValueError('native_file_seal_windows_only')
        self.handles=[];self.closed=False;self.frame_id=frame['frame_id'];self.files=files(frame);self.png=None
        self.api=ctypes.WinDLL('kernel32',use_last_error=True)
        self.api.CreateFileW.argtypes=[ctypes.c_wchar_p,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_void_p,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_void_p]
        self.api.CreateFileW.restype=ctypes.c_void_p
        self.api.CloseHandle.argtypes=[ctypes.c_void_p];self.api.CloseHandle.restype=ctypes.c_int
        try:
            for path,sha in self.files:
                # GENERIC_READ, FILE_SHARE_READ only: existing/future writer
                # and delete handles conflict. Never FILE_SHARE_WRITE/DELETE.
                h=self.api.CreateFileW(path,0x80000000,1,None,3,0x80,None)
                if h in (None,ctypes.c_void_p(-1).value):raise OSError(ctypes.get_last_error(),'frame_seal_open_failed',path)
                self.handles.append(h)
                data=Path(path).read_bytes()
                if hashlib.sha256(data).hexdigest()!=sha:raise ValueError('frame_seal_hash_changed')
                if self.png is None:self.png=data
        except Exception:self.close();raise

    def read(self,frame):
        if self.closed or frame['frame_id']!=self.frame_id or files(frame)!=self.files:
            raise ValueError('frame_seal_binding_changed')
        return self.png

    def close(self):
        if self.closed:return
        self.closed=True
        for h in self.handles:self.api.CloseHandle(h)
        self.handles=[];self.png=None
