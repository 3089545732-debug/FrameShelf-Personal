"""Portable presentation: content stays still; Aurora paints edges only, never captures UI."""
import json, math, time, sys
from pathlib import Path
from PySide6.QtCore import Qt,QSize,QRectF,QPointF,QTimer,QEvent,QObject
from PySide6.QtGui import QColor,QPainter,QPainterPath,QPen,QConicalGradient,QLinearGradient,QFont,QIcon,QPixmap,QPalette
from PySide6.QtWidgets import QWidget,QStyledItemDelegate,QStyle,QListWidget,QComboBox,QCheckBox,QProgressBar,QPlainTextEdit

def system_reduced_motion():
 try:
  import ctypes
  if sys.platform=='darwin':
   ctypes.CDLL('/System/Library/Frameworks/AppKit.framework/AppKit')
   objc=ctypes.CDLL('/usr/lib/libobjc.A.dylib');objc.objc_getClass.argtypes=[ctypes.c_char_p];objc.objc_getClass.restype=ctypes.c_void_p;objc.sel_registerName.argtypes=[ctypes.c_char_p];objc.sel_registerName.restype=ctypes.c_void_p
   pointer=ctypes.CFUNCTYPE(ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p)(('objc_msgSend',objc));boolean=ctypes.CFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p)(('objc_msgSend',objc))
   workspace=pointer(objc.objc_getClass(b'NSWorkspace'),objc.sel_registerName(b'sharedWorkspace'))
   return bool(boolean(workspace,objc.sel_registerName(b'accessibilityDisplayShouldReduceMotion')))
  if sys.platform=='win32':
   enabled=ctypes.c_int(1)
   if ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(enabled),0):return not enabled.value
 except Exception:pass
 return False

DARK=dict(bg='#17181c',surface='#202126',nav='#23262e',control='#30333c',text='#f3f4f8',muted='#9a9da9',line='#363940',accent='#6f9eff',selected='#303f5c',hover='#2b2e36')
LIGHT=dict(bg='#fafafa',surface='#ffffff',nav='#edf0f5',control='#ffffff',text='#20232a',muted='#777e8b',line='#dfe3eb',accent='#246cff',selected='#e1ebff',hover='#f0f3f8')
def colors(dark):return DARK if dark else LIGHT

def icon(name,color='#939bad',size=20):
 p=QPixmap(size,size);p.fill(Qt.GlobalColor.transparent);q=QPainter(p);q.setRenderHint(QPainter.RenderHint.Antialiasing);q.scale(size/24,size/24);q.setPen(QPen(QColor(color),1.7,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
 if name=='search':q.drawEllipse(QRectF(4,4,12,12));q.drawLine(14,14,20,20)
 elif name=='grid':
  for x,y in [(4,4),(14,4),(4,14),(14,14)]:q.drawRoundedRect(QRectF(x,y,6,6),1.5,1.5)
 elif name=='list':
  for y in [6,12,18]:q.drawLine(9,y,21,y);q.drawEllipse(QRectF(3,y-1,2,2))
 elif name in ('folder','folder_add'):
  path=QPainterPath();path.moveTo(3,7);path.lineTo(10,7);path.lineTo(12,9);path.lineTo(21,9);path.lineTo(21,19);path.lineTo(3,19);path.closeSubpath();q.drawPath(path);q.drawLine(3,7,3,5);q.drawLine(3,5,10,5)
  if name=='folder_add':q.drawLine(17,3,17,8);q.drawLine(14.5,5.5,19.5,5.5)
 elif name=='sidebar_right':
  q.drawRoundedRect(QRectF(3,4,18,16),3,3);q.drawLine(15,4,15,20)
 elif name=='heart':
  path=QPainterPath();path.moveTo(12,20);path.cubicTo(2,13,1,7,6,5);path.cubicTo(9,4,11,6,12,8);path.cubicTo(14,3,21,3,21,9);path.cubicTo(21,13,16,17,12,20);q.drawPath(path)
 elif name=='sparkle':
  path=QPainterPath();path.moveTo(12,2);path.quadTo(13,10,21,12);path.quadTo(13,13,12,22);path.quadTo(10,14,3,12);path.quadTo(10,10,12,2);q.drawPath(path);q.drawLine(20,2,20,6);q.drawLine(18,4,22,4)
 elif name=='clock':q.drawEllipse(QRectF(3,3,18,18));q.drawLine(12,6,12,12);q.drawLine(12,12,16,14)
 elif name=='scan':
  for x,y,dx,dy in [(3,3,1,1),(21,3,-1,1),(3,21,1,-1),(21,21,-1,-1)]:q.drawLine(x,y,x+5*dx,y);q.drawLine(x,y,x,y+5*dy)
  q.drawLine(6,12,18,12)
 elif name=='settings':
  for y,x in [(5,9),(12,16),(19,8)]:q.drawLine(3,y,21,y);q.setBrush(QColor(color));q.drawEllipse(QRectF(x-2,y-2,4,4));q.setBrush(Qt.BrushStyle.NoBrush)
 elif name=='play':
  path=QPainterPath();path.moveTo(8,4);path.lineTo(20,12);path.lineTo(8,20);path.closeSubpath();q.drawPath(path)
 elif name=='info':q.drawEllipse(QRectF(3,3,18,18));q.drawLine(12,11,12,17);q.drawPoint(12,7)
 elif name=='check':q.drawLine(5,12,10,17);q.drawLine(10,17,20,6)
 else:q.drawEllipse(QRectF(5,5,14,14));q.drawLine(12,8,12,13);q.drawPoint(12,17)
 q.end();return QIcon(p)

class Check(QCheckBox):
 def paintEvent(self,event):
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);dark=self.palette().color(QPalette.ColorRole.Window).lightness()<128;parent=self.parentWidget()
  while parent is not None:
   if hasattr(parent,'theme'):dark=parent.theme.currentIndex()==0;break
   parent=parent.parentWidget()
  c=colors(dark);r=QRectF(1,self.height()/2-7,14,14);p.setPen(QPen(QColor(c['accent'] if self.isChecked() else c['muted']),1));p.setBrush(QColor(c['accent'] if self.isChecked() else c['control']));p.drawRoundedRect(r,4,4)
  if self.isChecked():
   p.setPen(QPen(QColor('white'),1.6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap));p.drawLine(r.topLeft()+QPointF(3,7),r.topLeft()+QPointF(6,10));p.drawLine(r.topLeft()+QPointF(6,10),r.topLeft()+QPointF(11,4))
  p.setPen(QColor(c['text']));p.drawText(QRectF(24,0,self.width()-24,self.height()),Qt.AlignmentFlag.AlignVCenter,self.text())
  if self.hasFocus():p.setPen(QPen(QColor(c['accent']),1,Qt.PenStyle.DotLine));p.setBrush(Qt.BrushStyle.NoBrush);p.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),5,5)

class Choice(QComboBox):
 def paintEvent(self,event):
  super().paintEvent(event);p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setPen(QPen(self.palette().color(QPalette.ColorRole.Text),1.4,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap));x=self.width()-16;y=self.height()/2;p.drawLine(QPointF(x-3,y-1),QPointF(x,y+2));p.drawLine(QPointF(x,y+2),QPointF(x+3,y-1))

# Radius tokens: panel 16, inset 8, inner 8; pills retain a circular cap.
RADII=dict(panel=16,inset=8,inner=8)
def continuous_path(rect,radius):
 # Superellipse exponent 2.38 corresponds to 2**1.25 from the skill.
 path=QPainterPath();r=min(radius,rect.width()/2,rect.height()/2)
 centers=[(rect.right()-r,rect.bottom()-r),(rect.left()+r,rect.bottom()-r),(rect.left()+r,rect.top()+r),(rect.right()-r,rect.top()+r)]
 for quadrant,(cx,cy) in enumerate(centers):
  for step in range(17):
   a=(quadrant*90+step*90/16)*math.pi/180;co=math.cos(a);si=math.sin(a)
   point=QPointF(cx+r*math.copysign(abs(co)**(2/2.38),co),cy+r*math.copysign(abs(si)**(2/2.38),si))
   if quadrant==step==0:path.moveTo(point)
   else:path.lineTo(point)
 path.closeSubpath();return path

def draw_cover(p,rect,pixmap):
 if pixmap.isNull():return
 # Explicit physical source and logical destination rectangles avoid Retina DPR shrinkage.
 source=QRectF(pixmap.rect());scale=max(rect.width()/source.width(),rect.height()/source.height())
 width=rect.width()/scale;height=rect.height()/scale
 source=QRectF((source.width()-width)/2,(source.height()-height)/2,width,height)
 p.drawPixmap(rect,pixmap,source)

class TagEditor(QPlainTextEdit):
 def __init__(self):
  super().__init__();self.setFixedHeight(76);self.setTabChangesFocus(True)
 def text(self):return self.toPlainText()
 def setText(self,text):self.setPlainText(text)

class TaskProgress(QProgressBar):
 def __init__(self,dark):
  super().__init__();self.dark=dark;self.phase=0.;self.paused=False;self.setFixedSize(192,20);self.pulse=QTimer(self);self.pulse.setInterval(33);self.pulse.timeout.connect(self.advance);self.setRange(0,1)
 def advance(self):self.phase=(self.phase+.018)%1;self.update()
 def setPaused(self,value):
  self.paused=bool(value)
  if self.isVisible() and not self.paused:self.pulse.start()
  else:self.pulse.stop()
 def showEvent(self,event):
  super().showEvent(event)
  if not self.paused:self.pulse.start()
 def hideEvent(self,event):self.pulse.stop();super().hideEvent(event)
 def setRange(self,a,b):
  super().setRange(a,b)
  if hasattr(self,'pulse'):
   if self.isVisible() and not self.paused:self.pulse.start()
   else:self.pulse.stop()
 def paintEvent(self,event):
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);c=colors(self.dark());track=QRectF(0,6,self.width(),8);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(c['line']));p.drawRoundedRect(track,4,4)
  clip=QPainterPath();clip.addRoundedRect(track,4,4);p.setClipPath(clip)
  if self.maximum()==0:
   width=self.width()*.3;x=(self.phase*1.3-.3)*self.width()
  else:width=self.width()*self.value()/max(1,self.maximum());x=0
  gradient=QLinearGradient(0,0,self.width(),0)
  for t,col in [(0,'#38b6ff'),(.26,'#567eff'),(.52,'#a460fa'),(.76,'#f064c8'),(1,'#ff9975')]:gradient.setColorAt(t,QColor(col))
  p.setBrush(gradient);p.drawRoundedRect(QRectF(x,6,width,8),4,4)
  if self.maximum()>0 and not self.paused and width>0:
   highlight=QLinearGradient(0,0,self.width()*.25,0);highlight.setColorAt(0,QColor(255,255,255,0));highlight.setColorAt(.5,QColor(255,255,255,125));highlight.setColorAt(1,QColor(255,255,255,0))
   p.save();p.setClipRect(QRectF(0,6,width,8));p.translate(self.width()*(self.phase*1.3-.3),0);p.fillRect(QRectF(0,6,self.width()*.25,8),highlight);p.restore()

class MaterialSurface(QWidget):
 """Portable Qt shell; the Mac distribution uses native SwiftUI containers."""
 def __init__(self,dark,parent=None):super().__init__(parent);self.dark=dark
 def paintEvent(self,event):
  p=QPainter(self);r=QRectF(self.rect());g=QLinearGradient(r.topLeft(),r.bottomRight());dark=self.dark()
  g.setColorAt(0,QColor('#292c34' if dark else '#edf0f5'));g.setColorAt(1,QColor('#22252c' if dark else '#f4f5f8'));p.fillRect(r,g)

class MediaDelegate(QStyledItemDelegate):
 def __init__(self,grid,dark):super().__init__(grid);self.grid=grid;self.dark=dark
 def sizeHint(self,option,index):
  return QSize(self.grid.viewport().width(),78) if self.grid.viewMode()==QListWidget.ViewMode.ListMode else self.grid.gridSize()
 def paint(self,p,option,index):
  row=index.data(Qt.ItemDataRole.UserRole)
  if not row:return
  c=colors(self.dark());p.save();p.setRenderHint(QPainter.RenderHint.Antialiasing)
  r=QRectF(option.rect).adjusted(6,5,-6,-5);selected=bool(option.state & QStyle.StateFlag.State_Selected);hover=bool(option.state & QStyle.StateFlag.State_MouseOver)
  p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(c['selected'] if selected else c['hover'] if hover else c['bg']));p.drawPath(continuous_path(r,16))
  listing=self.grid.viewMode()==QListWidget.ViewMode.ListMode
  thumb=QRectF(r.left()+6,r.top()+6,92 if listing else r.width()-12,56 if listing else (r.width()-12)*.5625)
  clip=continuous_path(thumb,8);p.save();p.setClipPath(clip);p.fillRect(thumb,QColor('#101114'))
  image=index.data(Qt.ItemDataRole.DecorationRole)
  if isinstance(image,QIcon) and not image.isNull():
   pix=image.pixmap(QSize(500,300));draw_cover(p,thumb,pix)
  else:
   p.setPen(QColor('#737986'));p.drawText(thumb,Qt.AlignmentFlag.AlignCenter,'暂无封面')
  p.restore()
  meta=json.loads(row.get('meta') or '{}');duration=float(meta.get('ffprobe',{}).get('format',{}).get('duration',0) or 0)
  if row['kind']=='video':
   text=f'{int(duration)//60:02}:{int(duration)%60:02}';font=QFont(option.font);font.setPointSize(10);font.setWeight(QFont.Weight.DemiBold);p.setFont(font);w=p.fontMetrics().horizontalAdvance(text)+12;badge=QRectF(thumb.right()-w-6,thumb.bottom()-24,w,19);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(0,0,0,175));p.drawRoundedRect(badge,5,5);p.setPen(QColor('white'));p.drawText(badge,Qt.AlignmentFlag.AlignCenter,text)
  x=thumb.right()+14 if listing else r.left()+8;y=r.top()+12 if listing else thumb.bottom()+10;width=r.right()-x-10
  font=QFont(option.font);font.setPointSize(11);font.setWeight(QFont.Weight.DemiBold);p.setFont(font);p.setPen(QColor(c['text']));p.drawText(QRectF(x,y,width,21),Qt.AlignmentFlag.AlignVCenter,p.fontMetrics().elidedText(Path(row['path']).name,Qt.TextElideMode.ElideMiddle,int(width)))
  tags=json.loads(row.get('user_tags') or '[]')+json.loads(row.get('ai_tags') or '[]');text=' · '.join(dict.fromkeys(tags)) or ('等待 AI 识别' if row['ai_status']!='ready' else '已识别')
  font.setPointSize(10);font.setWeight(QFont.Weight.Normal);p.setFont(font);p.setPen(QColor(c['muted']));p.drawText(QRectF(x,y+23,width,18),Qt.AlignmentFlag.AlignVCenter,p.fontMetrics().elidedText(text,Qt.TextElideMode.ElideRight,int(width)))
  if row.get('favorite'):icon('heart',c['accent'],14).paint(p,QRectF(thumb.left()+6,thumb.top()+6,14,14).toRect())
  if selected:p.setPen(QPen(QColor(c['accent']),1.4));p.setBrush(Qt.BrushStyle.NoBrush);p.drawPath(continuous_path(r.adjusted(1,1,-1,-1),15))
  p.restore()

class AnalysisEdges(QWidget):
 """Job-lifetime edge overlay. No screenshots, texture copies, or hit testing."""
 def __init__(self,grid,dark):
  super().__init__(grid.viewport());self.grid=grid;self.dark=dark;self.running=False;self.active={};self.fade_at=None;self.reduced=False;self.started=0.
  self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground);self.hide();self.timer=QTimer(self);self.timer.setInterval(33);self.timer.timeout.connect(self.tick);grid.viewport().installEventFilter(self)
 def eventFilter(self,obj,event):
  if event.type()==QEvent.Type.Resize:self.setGeometry(self.parentWidget().rect())
  return False
 def trigger(self,source=None,reduced=False):
  if self.running:return False
  self.running=True;self.reduced=reduced;self.started=time.monotonic();self.fade_at=None;self.active={};self.setGeometry(self.parentWidget().rect());self.show();self.raise_();self.timer.start();return True
 def asset(self,asset_id,phase):
  if phase=='started':self.active[asset_id]=None
  elif asset_id in self.active:self.active[asset_id]=time.monotonic()
  self.update()
 def finish(self):
  if not self.running:return
  self.fade_at=time.monotonic()
  for key in self.active:self.active[key]=self.fade_at
 def stop(self):self.running=False;self.timer.stop();self.active.clear();self.hide()
 def tick(self):
  now=time.monotonic()
  self.active={k:v for k,v in self.active.items() if v is None or now-v<.65}
  if self.fade_at is not None and now-self.fade_at>=.65:self.stop();return
  self.update()
 def edge(self,p,rect,strength,phase,radius):
  if strength<=0:return
  gradient=QConicalGradient(rect.center(),phase)
  palette=['#508cff','#a06eff','#ff6eb4','#ffbe8c','#508cff'] if self.dark() else ['#6e96ff','#b482ff','#ff82be','#ffb478','#6e96ff']
  for i,value in enumerate(palette):gradient.setColorAt(i/4,QColor(value))
  path=continuous_path(rect,radius)
  for width,alpha in [(10,.04),(6,.08),(3,.28),(1.7,.8)]:p.setOpacity(strength*alpha);p.setPen(QPen(gradient,width));p.drawPath(path)
  p.setOpacity(1)
 def paintEvent(self,event):
  if not self.running:return
  now=time.monotonic();elapsed=now-self.started;gain=min(1,elapsed/.3)*(max(0,1-(now-self.fade_at)/.65) if self.fade_at is not None else 1);phase=0 if self.reduced else (elapsed*70)%360
  if self.reduced:gain*=.5
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setBrush(Qt.BrushStyle.NoBrush)
  if elapsed<1 and not self.reduced:
   p.save();p.setClipRect(self.rect());radius=(1-2**(-9*elapsed))*math.hypot(self.width(),self.height());origin=QPointF(self.width()/2,self.height());gradient=QConicalGradient(origin,phase)
   for t,col in [(0,'#508cff'),(.33,'#a06eff'),(.66,'#ff82be'),(1,'#ffbe8c')]:gradient.setColorAt(t,QColor(col))
   p.setOpacity(.16*(1-elapsed));p.setPen(QPen(gradient,48));p.drawEllipse(origin,radius,radius);p.restore()
  self.edge(p,QRectF(self.rect()).adjusted(4,4,-4,-4),gain*.6,phase,16)
  for i in range(self.grid.count()):
   item=self.grid.item(i);row=item.data(Qt.ItemDataRole.UserRole);key=row['id']
   if key not in self.active:continue
   r=self.grid.visualItemRect(item)
   if not r.intersects(self.rect()):continue
   fade=self.active[key];strength=gain*(max(0,1-(now-fade)/.65) if fade is not None else 1)
   self.edge(p,QRectF(r).adjusted(7,6,-7,-6),strength,phase,12)

def stylesheet(dark):
 c=colors(dark)
 return f'''
 QWidget {{ color:{c['text']}; font-family:'.AppleSystemUIFont','Segoe UI'; font-size:13px; background:transparent; }}
 QMainWindow,QDialog {{ background:{c['bg']}; }}
 QLabel#brand {{font-size:19px;font-weight:700;letter-spacing:-.5px;}}
 QLabel#heading {{font-size:24px;font-weight:700;letter-spacing:-.5px;}}
 QLabel#section {{font-size:14px;font-weight:650;}}
 QLabel#muted,QLabel#count {{color:{c['muted']};font-size:12px;}}
 QLabel#empty {{color:{c['muted']};font-size:15px;line-height:1.5;}}
 QWidget#top {{border-bottom:1px solid {c['line']};}}
 QWidget#card {{background:{c['surface']};border:1px solid {c['line']};border-radius:16px;}}
 QWidget#inspector {{border-left:1px solid {c['line']};}}
 QLabel#preview {{background:#101114;border-radius:8px;color:#9298a5;}}
 QLineEdit,QComboBox,QTextEdit,QPlainTextEdit {{background:{c['control']};border:1px solid {c['line']};border-radius:8px;padding:8px 12px;selection-background-color:#427dff;}}
 QLineEdit:focus,QComboBox:focus,QTextEdit:focus,QPlainTextEdit:focus {{border-color:{c['accent']};}}
 QLineEdit#search {{border-radius:20px;padding:11px 18px 11px 34px;font-size:14px;}}
 QPushButton {{background:{c['control']};border:1px solid {c['line']};border-radius:8px;padding:8px 12px;font-weight:500;}}
 QPushButton:hover {{background:{c['hover']};border-color:{c['muted']};}}
 QPushButton:pressed {{background:{c['selected']};}}
 QPushButton#primary {{background:#2d72f4;color:#ffffff;border:1px solid #4285ff;font-weight:650;}}
 QPushButton#primary:hover {{background:#4285ff;}}
 QPushButton#quiet {{background:transparent;border-color:transparent;}}
 QPushButton#quiet:hover {{background:{c['hover']};}}
 QPushButton:disabled {{color:{c['muted']};background:{c['bg']};border-color:{c['line']};}}
 QComboBox {{padding-right:28px;min-height:20px;}} QComboBox::drop-down {{border:0;width:24px;}} QComboBox::down-arrow {{image:none;}}
 QComboBox QAbstractItemView {{background:{c['surface']};border:1px solid {c['line']};padding:6px;outline:0;selection-background-color:{c['selected']};}}
 QListWidget {{background:transparent;border:0;outline:0;}} QListWidget#nav::item {{padding:10px 12px;margin:2px 0;border-radius:8px;}}
 QListWidget#nav::item:selected {{background:{c['selected']};color:{c['text']};font-weight:600;}} QListWidget#nav::item:hover {{background:{c['hover']};}}
 QListWidget#roots::item {{background:{c['surface']};padding:18px;margin:0 0 10px;border:1px solid {c['line']};border-radius:8px;}}
 QListWidget#roots::item:selected {{background:{c['selected']};}}
 QSplitter::handle {{width:1px;background:{c['line']};}}
 QScrollBar:vertical {{background:transparent;width:8px;margin:4px 0;}} QScrollBar::handle:vertical {{background:{c['line']};border-radius:4px;min-height:32px;}} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}} QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent;}}
 QSlider::groove:horizontal {{height:3px;background:{c['line']};border-radius:1px;}} QSlider::sub-page:horizontal {{background:{c['accent']};}} QSlider::handle:horizontal {{width:10px;margin:-4px 0;background:{c['accent']};border-radius:5px;}}
 QProgressBar {{background:{c['line']};border:0;border-radius:3px;max-height:5px;color:transparent;}} QProgressBar::chunk {{background:{c['accent']};border-radius:3px;}}
 QGroupBox {{border:1px solid {c['line']};border-radius:16px;margin-top:22px;padding:22px;background:{c['surface']};}} QGroupBox::title {{subcontrol-origin:margin;left:18px;padding:0 6px;font-weight:600;}}
 QToolTip {{background:{c['surface']};color:{c['text']};border:1px solid {c['line']};padding:8px;border-radius:8px;}}
 QComboBox QFrame {{background:{c['surface']};border:0;}} QCheckBox {{spacing:7px;}} QMenu {{background:{c['surface']};border:1px solid {c['line']};border-radius:8px;padding:8px;}} QMenu::item {{padding:8px 20px;}} QMenu::item:selected {{background:{c['selected']};border-radius:5px;}}
 '''
