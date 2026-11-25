"""Read-only screenshot sources. No touch, app launch, close or reconnect loop.

Native ABI follows statically inspected BBC mumuApi declarations and previously
verified capture flow; evidence/live_monitor_20261019/mumu-api-static.txt.
The packaged BBC program is reference evidence, not acquired source code.
"""
import ctypes
import hashlib
import os
from pathlib import Path
import struct
import time

from mumu_lifecycle import MuMuLifecycle, PACKAGE


def load_capture_sdk(install,loader=ctypes.CDLL):
    """Public external_renderer_ipc.h capture ABI; no input exports loaded."""
    dll=Path(install)/'nx_device/12.0/shell/sdk/external_renderer_ipc.dll'
    if not dll.is_file():raise FileNotFoundError('Inspected MuMu 12 native SDK not found')
    directory=os.add_dll_directory(str(dll.parent)) if hasattr(os,'add_dll_directory') else None
    try:
        lib=loader(str(dll));ci=ctypes.c_int;ptr=ctypes.POINTER
        lib.nemu_connect.argtypes=[ctypes.c_wchar_p,ci];lib.nemu_connect.restype=ci
        lib.nemu_disconnect.argtypes=[ci];lib.nemu_disconnect.restype=None
        lib.nemu_get_display_id.argtypes=[ci,ctypes.c_char_p,ci];lib.nemu_get_display_id.restype=ci
        lib.nemu_capture_display.argtypes=[ci,ctypes.c_uint,ci,ptr(ci),ptr(ci),ptr(ctypes.c_ubyte)]
        lib.nemu_capture_display.restype=ci
        return lib,directory,dict(dll=str(dll.resolve()),dll_sha256=hashlib.sha256(dll.read_bytes()).hexdigest(),
            abi_source='MaaXYZ/EmulatorExtras/Mumu/external_renderer_ipc/external_renderer_ipc.h')
    except Exception:
        if directory:directory.close()
        raise


class NativeCaptureLeaf:
    """SDK buffer leaf only. No lifecycle, ADB, lease, timer or input methods.

    DeviceSession supplies the already guarded instance/display. The owning
    session bounds the worker process because this vendor ABI has no timeout.
    """
    def __init__(self,install,instance,loader=ctypes.CDLL):
        if type(instance) is not int or instance<0:raise ValueError('native_instance_required')
        self.handle=0;self.directory=None;self.closed=False
        self.lib,self.directory,self.metadata=load_capture_sdk(install,loader)
        try:
            self.handle=self.lib.nemu_connect(str(Path(install).resolve()),instance)
            if self.handle<=0:raise RuntimeError('native_connect_failed')
        except Exception:self.close();raise
    def capture(self,expected_display):
        if self.closed or self.handle<=0:raise RuntimeError('native_leaf_closed')
        display=self.lib.nemu_get_display_id(self.handle,PACKAGE.encode('utf8'),0)
        if display<0 or display!=expected_display:raise RuntimeError('native_display_not_current_guarded_display')
        width,height=ctypes.c_int(),ctypes.c_int()
        rc=self.lib.nemu_capture_display(self.handle,display,0,ctypes.byref(width),ctypes.byref(height),None)
        if rc!=0 or not(0<width.value<=4096 and 0<height.value<=4096):raise RuntimeError('native_geometry_failed')
        size=width.value*height.value*4;geometry=[width.value,height.value];pixels=(ctypes.c_ubyte*size)()
        rc=self.lib.nemu_capture_display(self.handle,display,size,ctypes.byref(width),ctypes.byref(height),pixels)
        if rc!=0 or [width.value,height.value]!=geometry:raise RuntimeError('native_capture_failed_or_geometry_changed')
        return bytes(pixels),geometry,display
    def close(self):
        if self.closed:return
        self.closed=True
        try:
            if self.handle>0:self.lib.nemu_disconnect(self.handle);self.handle=0
        finally:
            if self.directory:self.directory.close();self.directory=None


def decode_adb_raw(data):
    """Observed Android 12/16-byte headers, tightly packed RGBA/RGBX only."""
    import numpy as np
    if len(data) < 12:
        raise ValueError('Incomplete raw screenshot header')
    width,height,format_id=struct.unpack('<III',data[:12])
    if not 0 < width <= 4096 or not 0 < height <= 4096 or format_id not in (1,2):
        raise ValueError('Unsupported raw screenshot geometry or pixel format')
    header=len(data)-width*height*4
    if header not in (12,16):
        raise ValueError('Unsupported raw screenshot stride/header')
    return np.frombuffer(data,dtype=np.uint8,offset=header).reshape(height,width,4)[:,:,:3].copy()


class NativeMuMuCapture:
    def __init__(self,install,instance=0,lifecycle=None,loader=None):
        self.install=Path(install).resolve();self.instance=instance
        self.lifecycle=lifecycle or MuMuLifecycle(install,instance)
        self.loader=loader or ctypes.CDLL
        self.handle=0;self.lib=None;self.closed=False;self.dll_directory=None
        self.disconnect_count=0;self.last_guard=0;self.identity=None

    def connect(self):
        if self.closed or self.handle:raise RuntimeError('Capture instance cannot be reopened')
        info=self.lifecycle.connect();self.guard()
        try:
            self.lib,self.dll_directory,meta=load_capture_sdk(self.install,self.loader)
            self.dll_path=Path(meta['dll']);self.dll_sha256=meta['dll_sha256'];ci=ctypes.c_int
            self.handle=self.lib.nemu_connect(str(self.install),self.instance)
            if not self.handle:raise RuntimeError('Native MuMu connection failed')
            self.display=self.lib.nemu_get_display_id(self.handle,PACKAGE.encode('utf-8'),0)
            if self.display < 0:raise RuntimeError('FGO JP native display not found')
            self.width=ci(0);self.height=ci(0)
            result=self.lib.nemu_capture_display(self.handle,self.display,0,ctypes.byref(self.width),ctypes.byref(self.height),None)
            if result or not (0 < self.width.value <= 4096 and 0 < self.height.value <= 4096):
                raise RuntimeError('Native display geometry unavailable')
            self.size=self.width.value*self.height.value*4
            self.pixels=(ctypes.c_ubyte*self.size)();self.geometry=(self.width.value,self.height.value)
            self.identity=info
            return self.metadata()
        except Exception:
            self.close();raise

    def guard(self):
        state=self.lifecycle.state()
        if not state.get('pids') or state.get('foreground_package')!=PACKAGE:
            raise RuntimeError('FGO JP left foreground; capture stopped without navigation')
        self.last_guard=time.monotonic()
        return state

    def capture(self):
        import numpy as np
        if self.closed or not self.handle:raise RuntimeError('Capture source is closed')
        if time.monotonic()-self.last_guard>=1:self.guard()
        result=self.lib.nemu_capture_display(self.handle,self.display,self.size,ctypes.byref(self.width),ctypes.byref(self.height),self.pixels)
        if result or (self.width.value,self.height.value)!=self.geometry:
            raise RuntimeError('Native capture failed or display geometry changed')
        # Observed BBC conversion reverses rows and selects [2,1,0] for BGR.
        # This independent vision process uses contiguous RGB for PIL/YOLO.
        return np.frombuffer(self.pixels,dtype=np.uint8).reshape(self.height.value,self.width.value,4)[::-1,:,:3].copy()

    def metadata(self):
        return dict(backend='mumu_native_readonly',instance=self.instance,package=PACKAGE,
                    display_id=getattr(self,'display',None),resolution=list(getattr(self,'geometry',())),
                    dll=str(getattr(self,'dll_path','')),dll_sha256=getattr(self,'dll_sha256',None),
                    native_disconnected=self.closed,disconnect_count=self.disconnect_count)

    def close(self):
        if self.closed:return
        self.closed=True
        try:
            if self.handle:
                handle=self.handle;self.handle=0;self.disconnect_count+=1
                self.lib.nemu_disconnect(handle)
        finally:
            if self.dll_directory:self.dll_directory.close();self.dll_directory=None


class RawAdbCapture:
    def __init__(self,install,instance=0):
        self.lifecycle=MuMuLifecycle(install,instance);self.closed=False
    def connect(self):
        self.lifecycle.connect();self.guard();return self.metadata()
    def guard(self):
        state=self.lifecycle.state()
        if state['foreground_package']!=PACKAGE or not state['pids']:raise RuntimeError('FGO JP left foreground')
    def capture(self):
        if self.closed:raise RuntimeError('Capture source is closed')
        self.guard()
        a=self.lifecycle
        return decode_adb_raw(a.runner([a.adb,'-s',a.serial,'exec-out','screencap']))
    def metadata(self):return dict(backend='adb_raw_readonly',package=PACKAGE,native_disconnected=self.closed)
    def close(self):self.closed=True
