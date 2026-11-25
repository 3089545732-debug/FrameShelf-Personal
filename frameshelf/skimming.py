"""Qt adapter for the same bounded atlas cache and persistent decoder used by the editor panel."""
import base64,time,threading
from PySide6.QtCore import Qt,QRectF,QPointF,QThread,Signal,QObject,QTimer
from PySide6.QtGui import QPixmap,QPainter,QPen,QColor,QPainterPath
from PySide6.QtWidgets import QListWidget
from .app import MediaGrid
from .design import draw_cover,continuous_path

class SkimGrid(MediaGrid):
 skim=Signal(object,float);skim_left=Signal()
 def __init__(self):
  super().__init__();self.setMouseTracking(True);self.viewport().setMouseTracking(True);self.skim_id=None;self.skim_ratio=0.;self.skim_pixmap=None
 def thumb_rect(self,index):
  r=QRectF(self.visualRect(index)).adjusted(6,5,-6,-5);listing=self.viewMode()==QListWidget.ViewMode.ListMode
  return QRectF(r.left()+6,r.top()+6,92 if listing else r.width()-12,56 if listing else (r.width()-12)*.5625)
 def clear_skim(self):
  if self.skim_id is not None:self.skim_id=None;self.skim_pixmap=None;self.viewport().update();self.skim_left.emit()
 def mouseMoveEvent(self,event):
  super().mouseMoveEvent(event)
  if event.buttons()!=Qt.MouseButton.NoButton:return self.clear_skim()
  index=self.indexAt(event.position().toPoint());row=index.data(Qt.ItemDataRole.UserRole) if index.isValid() else None
  if not row or row['kind']!='video':return self.clear_skim()
  rect=self.thumb_rect(index)
  if not rect.contains(event.position()):return self.clear_skim()
  if self.skim_id!=row['id']:self.skim_pixmap=None
  self.skim_id=row['id'];self.skim_ratio=max(0,min(.999,(event.position().x()-rect.left())/rect.width()));self.skim.emit(row,self.skim_ratio);self.viewport().update()
 def leaveEvent(self,event):self.clear_skim();super().leaveEvent(event)
 def scrollContentsBy(self,dx,dy):self.clear_skim();super().scrollContentsBy(dx,dy)
 def startDrag(self,actions):self.clear_skim();super().startDrag(actions)
 def paintEvent(self,event):
  super().paintEvent(event)
  if self.skim_id is None:return
  item=next((self.item(i) for i in range(self.count()) if self.item(i).data(Qt.ItemDataRole.UserRole)['id']==self.skim_id),None)
  if item is None:return
  rect=self.thumb_rect(self.indexFromItem(item));p=QPainter(self.viewport());p.setRenderHint(QPainter.RenderHint.Antialiasing);clip=continuous_path(rect,8);p.setClipPath(clip)
  if self.skim_pixmap and not self.skim_pixmap.isNull():
   draw_cover(p,rect,self.skim_pixmap)
  x=rect.left()+rect.width()*self.skim_ratio;p.setPen(QPen(QColor(0,0,0,140),3));p.drawLine(QPointF(x,rect.top()),QPointF(x,rect.bottom()));p.setPen(QPen(QColor('#ffffff'),1.3));p.drawLine(QPointF(x,rect.top()),QPointF(x,rect.bottom()));p.fillRect(QRectF(x-3,rect.top(),6,3),QColor('#ffffff'))

class AtlasFeed(QThread):
 batch=Signal(int,object);failed=Signal(int,str)
 def __init__(self,store):super().__init__();self.store=store;self.condition=threading.Condition();self.target=None;self.stopping=False;self.atlas=None;self.runtime_ready=threading.Event()
 def request(self,ident,generation,seconds):
  with self.condition:self.target=(ident,generation,seconds);self.condition.notify_all()
 def release(self):
  with self.condition:self.target=None;self.condition.notify_all()
 def run(self):
  from .atlas import AtlasCache
  from .preview import Previews
  from .indexed_preview import warm_decoder
  active=None;after=0;version=None
  try:
   self.atlas=AtlasCache(Previews(self.store));warm_decoder();self.runtime_ready.set()
   while True:
    with self.condition:
     self.condition.wait_for(lambda:self.target is not None or self.stopping)
     if self.stopping:break
     target=self.target
    ident,generation,seconds=target
    if active!=(ident,generation):
     if active:self.atlas.release(active[1])
     active=(ident,generation);after=0;version=None
    try:
     response=self.atlas.request(ident,after,generation,seconds)
     if version and version!=response['version']:after=0;version=None;continue
     version=response['version'];after=response['next']
     if response['frames'] or response['posters']:self.batch.emit(generation,response)
    except Exception as error:
     self.failed.emit(generation,str(error))
     with self.condition:
      if self.target==target:self.target=None
    with self.condition:
     self.condition.wait(.09)
     if self.target is None and active:self.atlas.release(active[1]);active=None
  finally:
   if self.atlas:self.atlas.close()
 def close(self):
  with self.condition:self.stopping=True;self.condition.notify_all()
  if self.atlas:self.atlas.close()
  return self.wait(1500)

class DesktopSkimmer(QObject):
 inspector_frame=Signal(object,float)
 def __init__(self,grid,store,parent=None):
  super().__init__(parent);self.grid=grid;self.feed=AtlasFeed(store);self.feed.batch.connect(self.receive);self.feed.failed.connect(self.failure);self.ident=None;self.destination='';self.generation=0;self.seconds=0;self.frames={};self.last_frame=None;self.last_error=''
  self.throttle=QTimer(self);self.throttle.setInterval(55);self.throttle.setSingleShot(True);self.throttle.timeout.connect(self.submit)
 def warm(self):
  if not self.feed.isRunning():self.feed.start()
 def hover(self,row,ratio):self.focus(row,ratio*self.duration(row),'grid')
 @staticmethod
 def duration(row):
  import json
  try:return float(json.loads(row['meta']).get('ffprobe',{}).get('format',{}).get('duration',0) or 0)
  except (ValueError,TypeError):return 0
 def focus(self,row,seconds,destination):
  if self.duration(row)<=0:return
  if self.ident!=row['id'] or self.destination!=destination:
   self.generation+=1;self.ident=row['id'];self.destination=destination;self.frames={};self.last_frame=None;self.last_error=''
  self.seconds=max(0,min(self.duration(row)-.001,seconds));self.draw()
  if not self.throttle.isActive():self.throttle.start()
 def seek(self,row,seconds):self.grid.clear_skim();self.focus(row,seconds,'inspector')
 def submit(self):
  if self.ident is None:return
  if not self.feed.isRunning():self.feed.start()
  self.feed.request(self.ident,self.generation,self.seconds)
 def receive(self,generation,response):
  if generation!=self.generation or self.ident is None:return
  for frame in response['posters']+response['frames']:
   pix=QPixmap();pix.loadFromData(base64.b64decode(frame['jpeg']));self.frames[float(frame['seconds'])]=pix
  self.draw()
 def draw(self):
  if not self.frames:return
  key=min(self.frames,key=lambda value:abs(value-self.seconds))
  if key==self.last_frame:return
  self.last_frame=key;pix=self.frames[key]
  if self.destination=='grid' and self.grid.skim_id==self.ident:self.grid.skim_pixmap=pix;self.grid.viewport().update()
  elif self.destination=='inspector':self.inspector_frame.emit(pix,self.seconds)
 def failure(self,generation,error):
  if generation==self.generation:self.last_error=error
 def leave(self):
  if self.destination=='grid':self.cancel()
 def cancel(self):
  self.ident=None;self.generation+=1;self.frames={};self.last_frame=None;self.throttle.stop();self.feed.release();self.grid.skim_id=None;self.grid.skim_pixmap=None;self.grid.viewport().update()
 def close(self):
  self.throttle.stop()
  if not self.feed.close():return False
  from .indexed_preview import shutdown_decoder
  shutdown_decoder();return True
