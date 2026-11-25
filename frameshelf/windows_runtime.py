"""Verified, opt-in local Ollama runtime for Windows ARM64 and x64."""
import hashlib,json,os,platform,shutil,threading,urllib.request,zipfile
from pathlib import Path,PurePosixPath
from PySide6.QtCore import QThread,Signal
from .core import default_data
from .secure_download import describe_error,verified_context

VERSION='0.40.16'
ARCH='arm64' if platform.machine().lower() in ('arm64','aarch64') else 'amd64'
SIZE=386918926 if ARCH=='arm64' else 1618244995
SHA256='86d2b329cae3125684ff29b506623710b68e1393f679594f1c6aa267beac31c2' if ARCH=='arm64' else '50fcf5ad54277f2fa5d173ebfc93bcb017adbc0c9ef2314daabc96ca9e6aa64e'
URL=f'https://github.com/ollama/ollama/releases/download/v{VERSION}/ollama-windows-{ARCH}.zip'
MIRROR='https://ghproxy.net/'+URL

def runtime_executable(root):
 root=Path(root).resolve()
 try:
  data=json.loads((root/'installed.json').read_text(encoding='utf-8'))
  if data.get('archive_sha256')!=SHA256:return None
  path=(root/data['relative']).resolve()
  return path if path.is_relative_to(root) and path.name.lower()=='ollama.exe' and path.is_file() else None
 except (OSError,ValueError,TypeError,KeyError):return None

def safe_extract(archive,destination):
 root=Path(destination).resolve();root.mkdir(parents=True,exist_ok=True)
 with zipfile.ZipFile(archive) as z:
  for entry in z.infolist():
   part=PurePosixPath(entry.filename.replace('\\','/'))
   if part.is_absolute() or '..' in part.parts or any(':' in p for p in part.parts):raise ValueError('运行环境压缩包含无效路径')
   mode=(entry.external_attr>>16)&0o170000
   if mode==0o120000:raise ValueError('运行环境压缩包含不支持的链接')
   target=(root/Path(*part.parts)).resolve()
   if not target.is_relative_to(root):raise ValueError('运行环境压缩包路径越界')
  z.extractall(root)

class RuntimeDownload(QThread):
 progress=Signal(int,int);message=Signal(str);completed=Signal(bool,str)
 def __init__(self,parent=None):super().__init__(parent);self.cancelled=threading.Event()
 def cancel(self):self.cancelled.set()
 def run(self):
  root=default_data()/'runtime';root.mkdir(parents=True,exist_ok=True);archive=root/f'ollama-{ARCH}-download.zip.part';stage=root/('.extract-'+VERSION+'-'+ARCH);target=root/('ollama-'+VERSION+'-'+ARCH)
  try:
   if runtime_executable(root):self.completed.emit(True,'本地运行环境已安装');return
   if shutil.disk_usage(root).free<SIZE+3_000_000_000:raise RuntimeError(f'空间不足，请至少预留约 {(SIZE+3_000_000_000)/1e9:.1f} GB')
   error=None
   for url in (URL,MIRROR):
    try:
     self.message.emit('正在下载本地 AI 运行环境')
     req=urllib.request.Request(url,headers={'User-Agent':'FrameShelf/0.26','Accept':'application/octet-stream'})
     h=hashlib.sha256();done=0
     with urllib.request.urlopen(req,timeout=30,context=verified_context()) as response,archive.open('wb') as out:
      while True:
       if self.cancelled.is_set():raise InterruptedError('下载已取消')
       chunk=response.read(1024*1024)
       if not chunk:break
       done+=len(chunk)
       if done>SIZE:raise ValueError('下载文件大小异常')
       out.write(chunk);h.update(chunk);self.progress.emit(done,SIZE)
     if done!=SIZE or h.hexdigest()!=SHA256:raise ValueError('运行环境校验未通过')
     error=None;break
    except InterruptedError:raise
    except Exception as e:error=e
   if error:raise RuntimeError('下载运行环境失败：'+str(error))
   self.message.emit('正在安装已校验的运行环境')
   if stage.exists():shutil.rmtree(stage)
   if target.exists():raise RuntimeError('运行环境目录已存在，请先检查其内容')
   safe_extract(archive,stage)
   candidates=list(stage.rglob('ollama.exe'))
   if len(candidates)!=1:raise ValueError('运行环境内容不完整')
   relative=candidates[0].relative_to(stage);stage.rename(target)
   marker=root/'installed.json';temp=root/'installed.json.tmp';temp.write_text(json.dumps({'relative':str(Path(target.name)/relative),'archive_sha256':SHA256},ensure_ascii=False),encoding='utf-8');os.replace(temp,marker)
   self.completed.emit(True,'本地运行环境已安装')
  except InterruptedError:self.completed.emit(False,'下载已取消')
  except Exception as e:self.completed.emit(False,describe_error(e))
  finally:
   try:archive.unlink(missing_ok=True)
   except OSError:pass
   if stage.exists():shutil.rmtree(stage,ignore_errors=True)
