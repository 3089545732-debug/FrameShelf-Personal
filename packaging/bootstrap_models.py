"""Download only public, pinned models used by the installers."""
from pathlib import Path
import argparse,hashlib,json,urllib.request
root=Path(__file__).resolve().parents[1];parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=root);args=parser.parse_args()
def download(url,dest,size,digest):
 dest.parent.mkdir(parents=True,exist_ok=True)
 def valid(p):
  if not p.is_file() or (size and p.stat().st_size!=size):return False
  with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==digest
 if valid(dest):return
 part=dest.with_suffix(dest.suffix+'.part')
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'FrameShelf-Personal-build'}),timeout=90) as response,part.open('wb') as out:
  while chunk:=response.read(1024*1024):out.write(chunk)
 if not valid(part):raise ValueError('Dependency hash mismatch: '+dest.name)
 part.replace(dest)
manifest_path=root/'native/search_model/manifests/registry.ollama.ai/quentinz/bge-small-zh-v1.5/latest';raw=manifest_path.read_bytes();assert hashlib.sha256(raw).hexdigest()=='976eea5bfde64a54d1f7db5fa952a797c8e2219bfdfd608caed719d2bcc9f07b'
manifest=json.loads(raw)
for item in [manifest['config'],*manifest['layers']]:
 sha=item['digest'].removeprefix('sha256:');download('https://registry.ollama.ai/v2/quentinz/bge-small-zh-v1.5/blobs/'+item['digest'],args.output/'native/search_model/blobs'/('sha256-'+sha),item['size'],sha)
dest=args.output/'native/search_model'/manifest_path.relative_to(root/'native/search_model');dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
for item in json.loads((root/'packaging/dependency-manifest.json').read_text()):
 url=item['url']
 if 'ast-finetuned-audioset' in url:download(url,args.output/'sound_model'/item['file'],item['size'],item['sha256'])
 elif item['file']=='silero_vad.onnx':download(url,args.output/'face_models/silero_vad.onnx',item['size'],item['sha256'])
print('Public search, sound and VAD models verified.')
