"""Read-only Windows process identity checks; never use os.kill(pid, 0)."""
import os,sys
from pathlib import Path

def belongs_to_install(pid):
 if os.name!='nt' or not isinstance(pid,int) or pid<=0:return False
 import ctypes
 from ctypes import wintypes
 kernel=ctypes.WinDLL('kernel32',use_last_error=True)
 kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
 kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL
 kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)];kernel.GetExitCodeProcess.restype=wintypes.BOOL
 kernel.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)];kernel.QueryFullProcessImageNameW.restype=wintypes.BOOL
 handle=kernel.OpenProcess(0x1000,False,pid)
 if not handle:return ctypes.get_last_error()==5
 try:
  code=wintypes.DWORD()
  if not kernel.GetExitCodeProcess(handle,ctypes.byref(code)):return True
  if code.value!=259:return False
  buffer=ctypes.create_unicode_buffer(32768);size=wintypes.DWORD(len(buffer))
  if not kernel.QueryFullProcessImageNameW(handle,0,buffer,ctypes.byref(size)):return True
  image=Path(buffer.value).resolve();own=Path(sys.executable).resolve()
  return image.parent==own.parent and image.name.lower() in ('python.exe','pythonw.exe',own.name.lower())
 finally:kernel.CloseHandle(handle)
