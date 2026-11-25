"""Optional full-track audio analysis, with resumable overlapping windows."""
import hashlib,json,os,queue,subprocess,sys,tempfile,threading,time,wave
from pathlib import Path
from .core import Cancelled,run,tool

RATE=16000
WINDOW=10
HOP=8
MODEL='ast-audioset-quantized-2fe67046-v1' if os.name=='nt' else 'qwen2-audio-4bit-v1'
LABELS={'speech':'人声说话','bird':'鸟叫','bird_vocalization':'鸟叫','bird_chirp_tweet':'鸟鸣','bird_squawk':'鸟叫','bird_flapping':'鸟拍翅','dog_bark':'狗叫','cat_meow':'猫叫','music':'音乐','applause':'掌声','glass_breaking':'玻璃破碎声','glass_clink':'玻璃碰撞声','rain':'雨声','raindrop':'雨滴声','thunder':'雷声','wind':'风声','wind_rustling_leaves':'风吹树叶声','water':'水声','water_stream':'流水声','waterfall':'瀑布声','water_tap_faucet':'水龙头声','fire':'火声','footsteps':'脚步声','keyboard_typing':'键盘敲击声','typing':'打字声','mouse_click':'鼠标点击声','door':'门声','door_open_close':'开关门声','car':'汽车声','engine':'发动机声','traffic_noise':'交通声','insect':'虫鸣','bee_buzz':'蜜蜂嗡鸣','laughter':'笑声','cough':'咳嗽声','sneeze':'喷嚏声','breathing':'呼吸声','siren':'警笛声','alarm':'警报声','bell':'铃声','beep':'提示音','knock':'敲击声','clapping':'拍手声','silence':'安静'}

def windows(samples,rate=RATE,window=WINDOW,hop=HOP):
 if samples<0 or not 0<hop<=window:raise ValueError('无效的声音分析窗口')
 start=0
 while start<samples:
  end=min(samples,start+window*rate)
  yield start,end
  if end==samples:break
  start+=hop*rate

def signature(row):
 value=[row['path'],row['size'],row['mtime'],MODEL,RATE,WINDOW,HOP]
 return hashlib.sha256(json.dumps(value,ensure_ascii=False).encode()).hexdigest()

def runtime_paths(store):
 python=store.root/'audio-runtime'/'bin'/'python3'
 model=store.root/'audio-model-qwen2-4bit'
 if getattr(sys,'frozen',False):worker=Path(sys.executable).resolve().parent.parent/'Resources'/'audio-worker.py'
 else:worker=Path(__file__).with_name('audio_worker.py')
 if not python.is_file() or not worker.is_file() or not (model/'weights.safetensors').is_file():
  raise RuntimeError('声音分析组件或模型尚未安装；请先安装本机声音模型')
 return python,worker,model

class AudioWorker:
 def __init__(self,store,pipeline):
  self.store=store;self.pipeline=pipeline;self.process=None;self.lines=queue.Queue();self.log=None
 def start(self):
  if self.process:return
  python,worker,model=runtime_paths(self.store)
  self.log=open(self.store.root/'audio-worker.log','a',encoding='utf-8')
  env=dict(os.environ,HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',TOKENIZERS_PARALLELISM='false')
  self.process=subprocess.Popen([str(python),str(worker),str(model)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,text=True,bufsize=1,env=env)
  def read():
   try:
    for line in self.process.stdout:self.lines.put(line)
   finally:self.lines.put(None)
  threading.Thread(target=read,daemon=True,name='FrameShelf audio output').start()
  reply=self.receive()
  if not reply.get('ready'):raise RuntimeError(reply.get('error') or '声音模型启动失败')
 def receive(self,timeout=300):
  deadline=time.monotonic()+timeout
  while True:
   try:
    before=time.monotonic();self.pipeline.gate();deadline+=time.monotonic()-before
   except BaseException:self.close();raise
   if time.monotonic()>deadline:self.close();raise TimeoutError('声音模型响应超时，已保存的声音片段可以继续使用')
   try:line=self.lines.get(timeout=.2)
   except queue.Empty:
    if self.process and self.process.poll() is not None:raise RuntimeError('声音模型意外退出，请检查内存或模型安装')
    continue
   if line is None:raise RuntimeError('声音模型意外退出，请检查本地日志')
   try:reply=json.loads(line)
   except ValueError:continue
   if reply.get('error'):raise RuntimeError(reply['error'])
   return reply
 def analyze(self,wav,start,end):
  self.start();self.pipeline.gate()
  try:
   self.process.stdin.write(json.dumps(dict(wav=str(wav),start=start,end=end))+'\n');self.process.stdin.flush()
  except (OSError,BrokenPipeError) as error:raise RuntimeError('声音模型连接中断') from error
  return str(self.receive().get('text') or '').strip()
 def close(self):
  if self.process:
   try:self.process.terminate();self.process.wait(timeout=2)
   except (OSError,subprocess.TimeoutExpired):
    try:self.process.kill();self.process.wait(timeout=2)
    except (OSError,subprocess.TimeoutExpired):pass
   self.process=None
  if self.log:self.log.close();self.log=None

def classifier_path(store):
 if getattr(sys,'frozen',False):path=Path(sys.executable).resolve().parent.parent/'Resources'/'FrameShelfSoundClassifier'
 else:path=store.root/'FrameShelfSoundClassifier'
 return path if path.is_file() and os.access(path,os.X_OK) else None

def classify(wav,store,gate):
 executable=classifier_path(store)
 if not executable:return []
 try:
  data=json.loads(run([executable,wav],timeout=3600,gate=gate))
  return data if isinstance(data,list) else []
 except Cancelled:raise
 except (ValueError,OSError,RuntimeError,subprocess.TimeoutExpired):return []

def verified_labels(items,start,end):
 found=[];possible=[]
 for item in items:
  try:a=float(item['start']);b=a+float(item['duration'])
  except (KeyError,ValueError,TypeError):continue
  if a>=end or b<=start:continue
  for label in item.get('labels',[]):
   name=label.get('label','');confidence=label.get('confidence',0)
   if name.startswith('audioset:'):LABELS.setdefault(name,name[9:])
   if name not in LABELS or not isinstance(confidence,(int,float)):continue
   if confidence>=.65 and LABELS[name] not in found:found.append(LABELS[name])
   # Keep weaker bird calls searchable as candidates instead of silently
   # dropping a potentially brief or distant sound.
   elif name in ('bird','bird_vocalization','bird_chirp_tweet','bird_squawk') and confidence>=.35 and '疑似鸟叫' not in possible:possible.append('疑似鸟叫')
 if any('鸟' in label for label in found):possible=[x for x in possible if '鸟' not in x]
 return (found+possible)[:8]

def timed_events(items,start,end,track):
 result=[]
 for item in items:
  try:at=float(item['start']);length=float(item['duration'])
  except (KeyError,ValueError,TypeError):continue
  if at>=end or at+length<=start:continue
  labels=verified_labels([item],at,at+length)
  if labels:result.append(dict(time=at,end=at+length,track=track,text='、'.join(labels),labels=labels))
 return result

def analyze_audio(store,row,pipeline,worker,progress=lambda done,total,start:None):
 meta=json.loads(row.get('meta') or '{}');streams=meta.get('ffprobe',{}).get('streams',[])
 tracks=[s for s in streams if s.get('codec_type')=='audio']
 if row.get('kind')!='video' or not tracks:
  store.update(row['id'],audio_status='none',audio_error='',audio_summary='没有可分析的音轨',audio_description='[]');return 0
 ffmpeg=tool('ffmpeg')
 if not ffmpeg:raise RuntimeError('无法找到音频解码工具')
 sign=signature(row);all_segments=[];total_done=0
 with tempfile.TemporaryDirectory(prefix='frameshelf-audio-') as directory:
  for track in range(len(tracks)):
   pipeline.gate();wav=Path(directory)/('track-'+str(track)+'.wav')
   args=[ffmpeg,'-v','error','-nostdin','-i',row['path'],'-map',f'0:a:{track}','-vn','-af','aresample=async=1:first_pts=0','-ac','1','-ar',str(RATE),'-c:a','pcm_s16le','-y',str(wav)]
   run(args,timeout=3600,gate=pipeline.gate)
   with wave.open(str(wav),'rb') as audio:
    if audio.getframerate()!=RATE or audio.getnchannels()!=1 or audio.getsampwidth()!=2:raise RuntimeError('解码后的音轨格式不正确')
    count=audio.getnframes()
   timeline=list(windows(count));labels=worker.classify(wav,pipeline.gate) if hasattr(worker,'classify') else classify(wav,store,pipeline.gate)
   if count and (not timeline or timeline[0][0]!=0 or timeline[-1][1]!=count):raise RuntimeError('音轨覆盖范围不完整')
   for index,(start,end) in enumerate(timeline):
    pipeline.gate();progress(index+1,len(timeline),start/RATE)
    with store.connect() as c:old=c.execute('SELECT end_sample,text FROM audio_checkpoints WHERE asset_id=? AND signature=? AND track=? AND start_sample=?',(row['id'],sign,track,start)).fetchone()
    if old and old['end_sample']==end:entry=json.loads(old['text'])
    else:
     candidate=worker.analyze(wav,start,end)
     if not candidate:raise RuntimeError('声音模型没有返回内容')
     confirmed=verified_labels(labels,start/RATE,end/RATE)
     visible=('、'.join(confirmed) if confirmed else ('数字静音' if candidate=='数字静音' else '待确认：'+candidate))
     entry=dict(time=start/RATE,end=end/RATE,track=track,text=visible,candidate=candidate,labels=confirmed,events=timed_events(labels,start/RATE,end/RATE,track))
     with store.connect() as c:c.execute('INSERT OR REPLACE INTO audio_checkpoints VALUES(?,?,?,?,?,?)',(row['id'],sign,track,start,end,json.dumps(entry,ensure_ascii=False)))
    all_segments.append(entry);total_done+=1
 searchable=[];seen=set()
 for segment in all_segments:
  items=segment.get('events') or [segment]
  for event in items:
   event=dict(event,candidate=segment.get('candidate',''))
   key=(event['track'],event['time'],event['text'])
   if key not in seen:seen.add(key);searchable.append(event)
 searchable.sort(key=lambda item:(item['time'],item['track']))
 unique=list(dict.fromkeys(s['text'] for s in searchable if s['text']))
 summary='；'.join(unique[:3]) if unique else '音轨为空'
 store.update(row['id'],audio_status='ready',audio_error='',audio_summary=summary,audio_description=json.dumps(searchable,ensure_ascii=False),vector=None,vector_model='')
 with store.connect() as c:c.execute('DELETE FROM audio_checkpoints WHERE asset_id=?',(row['id'],))
 return total_done

if os.name=='nt':
 from .windows_audio import WindowsAudioWorker as AudioWorker
