"""Latest-position skimming using the existing bounded, persistent thumbnail atlas."""
import threading
from .atlas import AtlasCache
from .preview import Previews

class NativeSkimmer:
 def __init__(self,store,emit):
  self.atlas=AtlasCache(Previews(store));self.emit=emit;self.condition=threading.Condition();self.target=None;self.stopping=False
  self.thread=threading.Thread(target=self.work,daemon=True,name='FrameShelf native skim');self.thread.start()
 def request(self,ident,key,seconds):
  with self.condition:self.target=(int(ident),str(key),float(seconds));self.condition.notify_all()
 def release(self):
  with self.condition:self.target=None;self.condition.notify_all()
 def close(self):
  with self.condition:self.stopping=True;self.target=None;self.condition.notify_all()
  self.atlas.close()
 def work(self):
  active=None;generation=0;after=0;frames={};last=None
  while True:
   with self.condition:
    self.condition.wait_for(lambda:self.stopping or self.target is not None or active is not None)
    if self.stopping:return
    target=self.target
   if target is None:
    if active:self.atlas.release(generation)
    active=None;after=0;frames={};last=None
    continue
   ident,key,seconds=target
   if active!=(ident,key):
    if active:self.atlas.release(generation)
    generation+=1;active=(ident,key);after=0;frames={};last=None
   try:
    response=self.atlas.request(ident,after,generation,seconds)
    after=response['next']
    for item in response['posters']+response['frames']:frames[item['key']]=item
    with self.condition:latest=self.target
    if latest and latest[:2]==active and frames:
     nearest=min(frames.values(),key=lambda x:abs(x['seconds']-latest[2]))
     if nearest['key']!=last:
      last=nearest['key'];self.emit('frame',id=ident,key=key,jpeg=nearest['jpeg'],seconds=nearest['seconds'])
   except (ValueError,OSError):pass
   with self.condition:self.condition.wait(.055)
