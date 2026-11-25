"""Install only public, pinned sound weights; retain resumable partial downloads."""
import argparse,hashlib,json,os,shutil,urllib.request,ssl
from pathlib import Path
parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--verified-source',type=Path);args=parser.parse_args()
info=json.loads(Path(__file__).with_name('model-manifest.json').read_text());target=args.root/'audio-model-qwen2-4bit';target.mkdir(parents=True,exist_ok=True)
import truststore
context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
for item in info['files']:
 dest=target/item['name'];expected=item['sha256']
 def valid(path):
  if not path.is_file() or path.stat().st_size!=item['size']:return False
  with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==expected
 if valid(dest):print('已校验 '+item['name'],flush=True);continue
 if args.verified_source:
  source=args.verified_source/item['name']
  if not valid(source):raise RuntimeError('本地模型校验失败')
  import subprocess
  subprocess.run(['/bin/cp','-c',str(source),str(dest)],check=True)
 else:
  part=dest.with_suffix(dest.suffix+'.part');offset=part.stat().st_size if part.exists() else 0
  if offset>item['size']:raise RuntimeError('断点文件大小异常，请检查 '+str(part))
  if offset==item['size']:
   if valid(part):os.replace(part,dest);continue
   raise RuntimeError('已下载文件校验不通过，请删除对应 .part 文件后重新下载')
  url=f"https://huggingface.co/{info['repo']}/resolve/{info['revision']}/{item['name']}"
  request=urllib.request.Request(url,headers={'User-Agent':'FrameShelf-Personal-sound-setup','Range':f'bytes={offset}-'} if offset else {'User-Agent':'FrameShelf-Personal-sound-setup'})
  print('正在下载 '+item['name']+'；中断后再次打开可继续。',flush=True)
  with urllib.request.urlopen(request,timeout=90,context=context) as response:
   if offset and (response.status!=206 or not response.headers.get('Content-Range','').startswith(f'bytes {offset}-')):raise RuntimeError('下载站点未响应断点，已保留现有文件，请稍后继续')
   with part.open('ab' if offset else 'wb') as output:
    while chunk:=response.read(4*1024*1024):
     output.write(chunk);offset+=len(chunk)
     if offset>item['size']:raise RuntimeError('模型下载大小异常')
     print(f'\r{offset/1e9:.2f} / {item["size"]/1e9:.2f} GB',end='',flush=True)
  if not valid(part):raise RuntimeError('模型校验不通过；请删除对应 .part 文件后重新下载')
  os.replace(part,dest);print(flush=True)
print('声音模型已安装，重新打开 FrameShelf 个人版后勾选“分析声音”。',flush=True)
