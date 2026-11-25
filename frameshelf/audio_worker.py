"""Isolated, offline Qwen audio worker; one model load per analysis queue."""
import contextlib,json,os,sys,wave
from pathlib import Path

os.environ['HF_HUB_OFFLINE']='1'
os.environ['TRANSFORMERS_OFFLINE']='1'
os.environ['TOKENIZERS_PARALLELISM']='false'
PROMPT='请根据音频简短描述能听到的声音。有人说话时只说明有人说话，听不清的内容不要猜测。不要推测没有听到的声音。'

def send(value):
 print(json.dumps(value,ensure_ascii=False),flush=True)

def main():
 try:
  model_path=Path(sys.argv[1]).resolve()
  weights=model_path/'weights.safetensors'
  if not weights.is_file() or weights.stat().st_size!=6562540479:raise RuntimeError('声音模型文件不完整，请重新安装模型')
  with contextlib.redirect_stdout(sys.stderr):
   from mlx_audio.stt.utils import load_model
   import numpy as np
   model=load_model(model_path,strict=True)
  send({'ready':True})
 except Exception as error:
  send({'error':'声音模型无法加载：'+str(error)[:300]});return 1
 for line in sys.stdin:
  try:
   item=json.loads(line)
   if item.get('op')=='close':return 0
   start=int(item['start']);end=int(item['end'])
   with wave.open(item['wav'],'rb') as wav:
    if wav.getnchannels()!=1 or wav.getframerate()!=16000 or wav.getsampwidth()!=2:raise ValueError('解码后的声音格式不正确')
    if start<0 or end<=start or end>wav.getnframes():raise ValueError('声音分析范围不正确')
    wav.setpos(start);samples=np.frombuffer(wav.readframes(end-start),dtype='<i2').astype(np.float32)/32768.0
   if len(samples)!=end-start:raise ValueError('声音片段读取不完整')
   with contextlib.redirect_stdout(sys.stderr):
    result=model.generate(samples,prompt=PROMPT,max_tokens=96,temperature=0)
   text=str(getattr(result,'text','') or '').strip()
   if not text:raise ValueError('声音模型没有返回内容')
   if not np.any(samples):text='数字静音'
   send({'text':text[:600]})
  except Exception as error:send({'error':str(error)[:300]})
 return 0

if __name__=='__main__':raise SystemExit(main())
