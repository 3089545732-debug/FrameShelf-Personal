"""Conservative whole-batch estimates based on observed frame/window speeds."""
import json,math,time
from .core import TIMELINE_INTERVALS

class BatchEstimate:
 def __init__(self,rows,profile,include_audio=False,force=False,clock=time.monotonic):
  self.clock=clock;self.started=clock();self.last=None;self.rates={};self.remaining={}
  for row in rows:
   try:meta=json.loads(row.get('meta') or '{}');probe=meta.get('ffprobe',{});duration=max(0,float(probe.get('format',{}).get('duration') or 0))
   except (ValueError,TypeError,AttributeError):probe={};duration=0
   selected=row.get('analysis_override') or profile
   if not force and row.get('ai_status')=='ready':visual=0
   elif row.get('kind')!='video' or selected=='quick':visual=1
   elif selected in TIMELINE_INTERVALS:visual=max(1,math.ceil(duration/TIMELINE_INTERVALS[selected]))
   else:
    try:visual=max(1,len(json.loads(row.get('frames') or '[]')))
    except (ValueError,TypeError):visual=3
   streams=[s for s in probe.get('streams',[]) if s.get('codec_type')=='audio']
   if include_audio and row.get('kind')=='video' and row.get('audio_status') not in ('ready','none') and streams:
    audio=sum(max(1,math.ceil(max(0,duration-10)/8)+1) for _ in streams)
   else:audio=0
   self.remaining[(row['id'],'visual')]=visual;self.remaining[(row['id'],'audio')]=audio
 def reset_clock(self):self.last=None
 def progress(self,ident,kind,done,total):
  now=self.clock();key=(ident,kind)
  self.remaining[key]=max(0,int(total)-max(0,int(done)-1))
  if self.last and self.last[0]==key and done>self.last[1]:
   sample=(now-self.last[2])/(done-self.last[1])
   if 0<sample<1800:self.rates[kind]=sample if kind not in self.rates else self.rates[kind]*.7+sample*.3
  self.last=(key,int(done),now)
  return self.estimate()
 def finish(self,ident,kind):
  self.remaining[(ident,kind)]=0;self.reset_clock();return self.estimate()
 def estimate(self):
  pending={kind:sum(value for (ident,k),value in self.remaining.items() if k==kind) for kind in ('visual','audio')}
  if any(count and kind not in self.rates for kind,count in pending.items()):return None
  remaining=sum(count*self.rates.get(kind,0) for kind,count in pending.items())
  elapsed=max(0,self.clock()-self.started)
  return {'remaining':round(remaining),'total':round(elapsed+remaining)}
