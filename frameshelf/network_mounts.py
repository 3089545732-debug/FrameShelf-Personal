"""Identify mounted network shares without storing passwords or modifying mounts."""
import ntpath,os,subprocess,sys,threading,time
from pathlib import Path

_lock=threading.Lock();_cache_at=0.;_cache=[]

def _public_source(source):
 source=source.strip()
 if source.startswith('//'):
  host,sep,path=source[2:].partition('/')
  host=host.rsplit('@',1)[-1].lower()
  return '//'+host+(sep+path if sep else '')
 return source

def parse_macos_mounts(output):
 mounts=[]
 for line in output.splitlines():
  try:
   descriptor,options=line.rsplit(' (',1);source,mountpoint=descriptor.split(' on ',1);kind=options.split(',',1)[0].rstrip(')')
  except ValueError:continue
  if kind.lower() in ('smbfs','nfs','afpfs','webdav'):
   mounts.append({'kind':kind.lower(),'mount':os.path.normpath(mountpoint),'source':_public_source(source)})
 return mounts

def _mac_mounts(fresh=False):
 global _cache_at,_cache
 with _lock:
  now=time.monotonic()
  if not fresh and now-_cache_at<2:return list(_cache)
  try:
   p=subprocess.run(['/sbin/mount'],capture_output=True,text=True,timeout=3,check=True);_cache=parse_macos_mounts(p.stdout);_cache_at=now
  except (OSError,subprocess.SubprocessError):return []
  return list(_cache)

def _windows_share(path):
 drive,_=ntpath.splitdrive(str(path))
 if drive.startswith('\\\\'):return drive.lower()
 if not drive:return None
 try:
  import ctypes
  from ctypes import wintypes
  remote=ctypes.create_unicode_buffer(2048);length=wintypes.DWORD(len(remote))
  if ctypes.windll.mpr.WNetGetConnectionW(drive,remote,ctypes.byref(length))==0:return remote.value.lower()
  if ctypes.windll.kernel32.GetDriveTypeW(drive+'\\')==4:return 'mapped:'+drive.lower()
 except (OSError,AttributeError,TypeError,ValueError):pass
 return None

def network_info(path,*,fresh=False):
 if os.name=='nt':
  share=_windows_share(path)
  if share:return {'kind':'smb','mount':ntpath.splitdrive(str(path))[0],'source':share}
 elif sys.platform=='darwin':
  candidate=os.path.normpath(os.path.abspath(str(path)));matches=[]
  for mount in _mac_mounts(fresh=fresh):
   try:
    if os.path.commonpath((candidate,mount['mount']))==mount['mount']:matches.append(mount)
   except ValueError:pass
  if matches:return max(matches,key=lambda m:len(m['mount']))
 return None

def still_same_share(root,*,fresh=False):
 if not root.get('network_kind'):return True
 current=network_info(root['path'],fresh=fresh)
 return bool(current and current['kind']==root['network_kind'] and current['source']==root.get('network_source'))
