"""Conservative, reference-independent precheck for long talking-head clips."""
import json, math, statistics

MIN_DURATION=120.0
SAMPLE_POSITIONS=(.08,.20,.34,.50,.66,.80,.92)

def eligible(row):
 if row.get('kind')!='video':return False
 try:
  probe=json.loads(row.get('meta') or '{}').get('ffprobe',{})
  duration=float(probe.get('format',{}).get('duration') or 0)
  streams=probe.get('streams',[])
  return math.isfinite(duration) and duration>=MIN_DURATION and any(s.get('codec_type')=='audio' for s in streams)
 except (ValueError,TypeError,AttributeError):return False

def is_talking_samples(samples):
 """Require a prominent face and speech at several points in a stable shot.

 No reference identity or selected vision model is used. A false or incomplete
 result must leave the original precision unchanged.
 """
 if len(samples)!=len(SAMPLE_POSITIONS):return False
 faces=[];voiced=[]
 for sample in samples:
  boxes=sample.get('boxes',[]) if isinstance(sample,dict) else []
  candidates=[b for b in boxes if isinstance(b,dict) and all(isinstance(b.get(k),(int,float)) for k in ('x','y','w','h')) and b['w']>=.045 and b['h']>=.08]
  if not candidates:continue
  box=max(candidates,key=lambda b:b['w']*b['h']);faces.append(box)
  ratio=sample.get('speech_ratio')
  if isinstance(ratio,(int,float)) and math.isfinite(ratio) and ratio>=.30:voiced.append(box)
 if len(faces)<6 or len(voiced)<5:return False
 mx=statistics.median(b['x']+b['w']/2 for b in voiced)
 my=statistics.median(b['y']+b['h']/2 for b in voiced)
 mh=statistics.median(b['h'] for b in voiced)
 stable=sum(abs((b['x']+b['w']/2)-mx)<=.22 and abs((b['y']+b['h']/2)-my)<=.18 and .45*mh<=b['h']<=2.2*mh for b in voiced)
 return stable>=5

def inspect(row,worker,ffmpeg,run,gate):
 if not eligible(row) or worker is None or getattr(worker,'closed',False):return False
 duration=float(json.loads(row['meta'])['ffprobe']['format']['duration'])
 samples=[];face_failures=0
 for fraction in SAMPLE_POSITIONS:
  gate();t=round(duration*fraction,3)
  image=run([ffmpeg,'-v','error','-nostdin','-ss',str(t),'-threads','1','-i',row['path'],'-frames:v','1','-vf','scale=768:768:force_original_aspect_ratio=decrease','-f','image2pipe','-vcodec','mjpeg','-'],90,gate=gate)
  audio=run([ffmpeg,'-v','error','-nostdin','-ss',str(max(0,t-1.5)),'-i',row['path'],'-t','3','-vn','-threads','1','-ac','1','-ar','16000','-f','s16le','-'],90,gate=gate)
  if not image or len(audio)<19200:raise RuntimeError('口播预判画面或音频不足')
  result=worker.inspect_talking_sample(image,audio);samples.append(result)
  if not any(isinstance(b,dict) and b.get('w',0)>=.045 and b.get('h',0)>=.08 for b in result.get('boxes',[])):face_failures+=1
  if face_failures>1:return False
 return is_talking_samples(samples)
