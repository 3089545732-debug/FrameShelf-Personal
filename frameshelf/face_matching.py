"""Manage the optional bundled local reference-face matching worker."""
import json, os, queue, subprocess, sys, threading, time
from pathlib import Path

class FaceMatcher:
 def __init__(self,executable,references,gate=lambda:None,allow_empty=False):
  self.gate=gate;self.replies=queue.Queue();self.closed=False
  env=dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT='1')
  self.process=subprocess.Popen(([str(x) for x in executable] if isinstance(executable,(list,tuple)) else [str(executable)]),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1,env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
  threading.Thread(target=self._read,daemon=True,name='FrameShelfFaceResults').start()
  try:reply=self._request({'op':'init','references':references},90)
  except BaseException:self.close();raise
  if not reply.get('ready') or (not reply.get('references') and not allow_empty):self.close();raise RuntimeError('参考照片中未找到清晰的单人脸')
  self.reference_count=reply.get('references',0)
 def _read(self):
  for line in self.process.stdout:self.replies.put(line)
  self.replies.put(None)
 def _request(self,data,timeout=20):
  if self.closed or self.process.poll() is not None:raise RuntimeError('人物参考比对组件已退出')
  self.process.stdin.write(json.dumps(data,ensure_ascii=False)+'\n');self.process.stdin.flush();deadline=time.monotonic()+timeout
  while True:
   before=time.monotonic();self.gate();deadline+=time.monotonic()-before
   if time.monotonic()>=deadline:raise RuntimeError('人物参考比对超时')
   try:line=self.replies.get(timeout=.1)
   except queue.Empty:continue
   if line is None:raise RuntimeError('人物参考比对组件已退出')
   reply=json.loads(line)
   if reply.get('error'):raise RuntimeError(reply['error'])
   return reply
 def match(self,image):
  if not self.reference_count:return {}
  import base64
  reply=self._request({'op':'match','image':base64.b64encode(image).decode('ascii')})
  return {x['name']:x['score'] for x in reply.get('matches',[]) if isinstance(x,dict) and isinstance(x.get('name'),str) and isinstance(x.get('score'),(int,float))}
 def inspect_talking_sample(self,image,audio):
  import base64
  return self._request({'op':'inspect_talking_sample','image':base64.b64encode(image).decode('ascii'),'audio':base64.b64encode(audio).decode('ascii')})
 def close(self):
  if self.closed:return
  self.closed=True
  try:self.process.stdin.write('{"op":"close"}\n');self.process.stdin.flush()
  except (BrokenPipeError,OSError,ValueError):pass
  try:self.process.wait(timeout=2)
  except subprocess.TimeoutExpired:self.process.terminate()

def start_face_matcher(references,gate=lambda:None,progress=lambda message:None,allow_empty=False):
 if not references and not allow_empty:return None
 root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))
 executable=root/'face_worker'/('FrameShelfFaceWorker.exe' if os.name=='nt' else 'FrameShelfFaceWorker')
 if not executable.is_file():
  if os.name=='nt' and (root/'face_worker.py').is_file():executable=[sys.executable,root/'face_worker.py']
  else:return None
 try:
  matcher=FaceMatcher(executable,references,gate,allow_empty=allow_empty)
  if references and not matcher.reference_count:progress('人物参考没有可比对的人脸；口播判断仍可继续')
  return matcher
 except Exception as error:
  gate()
  progress('本地人物参考比对暂不可用，改由视觉模型识别：'+str(error));return None
