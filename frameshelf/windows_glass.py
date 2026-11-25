"""Windows 11 DWM backdrop and lightweight, non-interactive analysis lighting.

The materials follow the separate rounded-panel approach in Atrium Desktop and
LiquidGlassForPC; no desktop capture, system modification, or code from those
projects is installed. The Qt edge effect only repaints a narrow perimeter.
"""
import math,os,time
from PySide6.QtCore import Qt,QEvent,QObject,QRectF,QPointF,QTimer,Signal
from PySide6.QtGui import QColor,QConicalGradient,QLinearGradient,QPainter,QPen,QRegion,QPainterPath
from PySide6.QtWidgets import QWidget

def set_backdrop(window,dark=False):
 if os.name!='nt':return False
 try:
  import ctypes
  hwnd=int(window.winId());dwm=ctypes.windll.dwmapi
  class Margins(ctypes.Structure):_fields_=[('left',ctypes.c_int),('right',ctypes.c_int),('top',ctypes.c_int),('bottom',ctypes.c_int)]
  margins=Margins(-1,-1,-1,-1);dwm.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd),ctypes.byref(margins))
  def attr(index,value):
   v=ctypes.c_int(value);return dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd),ctypes.c_uint(index),ctypes.byref(v),ctypes.sizeof(v))==0
  attr(20,1 if dark else 0)  # DWMWA_USE_IMMERSIVE_DARK_MODE
  attr(33,2)                 # DWMWA_WINDOW_CORNER_PREFERENCE
  return attr(38,3)          # DWMSBT_TRANSIENTWINDOW / Desktop Acrylic
 except (AttributeError,OSError,TypeError,ValueError):return False

def configure_window(window):
 """Keep resize/maximize support after moving the caption into the client area."""
 if os.name!='nt':return
 try:
  import ctypes
  hwnd=ctypes.c_void_p(int(window.winId()));user=ctypes.windll.user32
  style=user.GetWindowLongW(hwnd,-16);user.SetWindowLongW(hwnd,-16,style|0x00040000|0x00020000|0x00010000|0x00080000)
  user.SetWindowPos(hwnd,None,0,0,0,0,0x0001|0x0002|0x0004|0x0010|0x0020)
 except (AttributeError,OSError,TypeError,ValueError):pass

def hit_test(window,message):
 if os.name!='nt':return None
 try:
  import ctypes
  from ctypes import wintypes
  msg=wintypes.MSG.from_address(int(message))
  if msg.message!=0x0084:return None
  rect=wintypes.RECT();ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(int(window.winId())),ctypes.byref(rect))
  x=ctypes.c_short(msg.lParam & 0xffff).value;y=ctypes.c_short((msg.lParam>>16)&0xffff).value
  edge=max(6,round(7*window.devicePixelRatioF()));left=x<rect.left+edge;right=x>=rect.right-edge;top=y<rect.top+edge;bottom=y>=rect.bottom-edge
  if not window.isMaximized():
   if top and left:return 13
   if top and right:return 14
   if bottom and left:return 16
   if bottom and right:return 17
   if left:return 10
   if right:return 11
   if top:return 12
   if bottom:return 15
  if 0<=x-rect.left<window.sidebar.width()*window.devicePixelRatioF() and 0<=y-rect.top<52*window.devicePixelRatioF():return 2
 except (AttributeError,OSError,TypeError,ValueError,OverflowError):pass
 return None

class SearchSpinner(QWidget):
 def __init__(self,parent=None):
  super().__init__(parent);self.setFixedSize(60,60);self.angle=0.;self.timer=QTimer(self);self.timer.setInterval(34);self.timer.timeout.connect(self.step)
 def showEvent(self,event):super().showEvent(event);self.timer.start()
 def hideEvent(self,event):self.timer.stop();super().hideEvent(event)
 def step(self):self.angle=(self.angle+4.5)%360;self.update()
 def paintEvent(self,event):
  from .windows_icons import icon
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);rect=QRectF(6,6,48,48);p.setPen(QPen(QColor(120,135,160,35),4));p.drawEllipse(rect)
  grad=QConicalGradient(rect.center(),-self.angle)
  for stop,value in ((0,'#36a5ff'),(.25,'#6e67ff'),(.52,'#cf56e8'),(.78,'#ff7f91'),(1,'#36a5ff')):grad.setColorAt(stop,QColor(value))
  p.setPen(QPen(grad,4,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap));p.drawArc(rect,int(self.angle*16),int(270*16));icon('sparkle','siri',23).paint(p,19,19,23,23);p.end()

class AnalysisLight(QWidget):
 completed=Signal()
 def __init__(self,parent):
  super().__init__(parent);self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,True);self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground,True)
  self.phase='idle';self.started=0.;self.pause_at=None;self.phase_offset=0.;self.fade_started=0.;self.timer=QTimer(self);self.timer.setInterval(34);self.timer.timeout.connect(self.tick);parent.installEventFilter(self);self.hide()
 def eventFilter(self,obj,event):
  if obj is self.parentWidget() and event.type()==QEvent.Type.Resize:self.setGeometry(self.parentWidget().rect())
  return False
 def begin(self):
  self.phase='wave';self.started=time.monotonic();self.pause_at=None;self.phase_offset=0;self.setGeometry(self.parentWidget().rect());self.show();self.raise_();self.timer.start();self.update()
 def set_paused(self,value):
  if value and self.pause_at is None:self.pause_at=time.monotonic()
  elif not value and self.pause_at is not None:self.phase_offset+=time.monotonic()-self.pause_at;self.pause_at=None
 def finish(self):
  if self.phase in ('idle','fading'):return
  self.phase='fading';self.fade_started=time.monotonic();self.pause_at=None;self.timer.start()
 def tick(self):
  if self.phase=='fading' and time.monotonic()-self.fade_started>=.32:
   self.phase='idle';self.timer.stop();self.hide();return
  if self.phase=='wave' and time.monotonic()-self.started>=1.0:
   self.phase='running';self.started=time.monotonic();self.phase_offset=0;self.completed.emit()
  if self.phase=='wave':self.update()
  elif self.phase in ('running','fading'):
   r=self.rect();edge=QRegion(r.left(),r.top(),r.width(),14).united(QRegion(r.left(),r.bottom()-13,r.width(),14)).united(QRegion(r.left(),r.top(),14,r.height())).united(QRegion(r.right()-13,r.top(),14,r.height()));self.update(edge)
 def paintEvent(self,event):
  if self.phase=='idle':return
  now=self.pause_at if self.pause_at is not None else time.monotonic();elapsed=max(0,now-self.started-self.phase_offset)
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setClipRegion(event.region())
  rect=QRectF(self.rect()).adjusted(5,5,-5,-5)
  if self.phase=='wave':
   t=min(1.,elapsed);ease=(1-2**(-9*t))/(1-2**-9);offset=min(rect.height()*.65,650);radius=offset+(math.hypot(rect.width()/2,rect.height()+offset)+60-offset)*ease
   gradient=QLinearGradient(0,0,rect.width(),rect.height())
   for stop,color in [(0,QColor(90,150,255,32)),(.38,QColor(170,110,255,32)),(.7,QColor(255,110,180,32)),(1,QColor(255,180,120,32))]:gradient.setColorAt(stop,color)
   p.setPen(QPen(gradient,42));p.setBrush(Qt.BrushStyle.NoBrush);p.setOpacity(max(0,(1-t)**.8));p.drawEllipse(QPointF(rect.center().x(),rect.bottom()+offset),radius,radius)
  else:
   p.setOpacity(max(0.,1-(time.monotonic()-self.fade_started)/.32) if self.phase=='fading' else min(1.,elapsed/.4))
   grad=QConicalGradient(rect.center(),-(elapsed*70)%360)
   for stop,color in [(0,QColor(0,0,0,0)),(.32,QColor(50,160,255,20)),(.48,QColor(90,140,255,190)),(.60,QColor(160,110,255,220)),(.72,QColor(255,110,180,220)),(.84,QColor(255,180,120,175)),(.96,QColor(0,0,0,0)),(1,QColor(0,0,0,0))]:grad.setColorAt(stop,color)
   p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(grad,3));p.drawRoundedRect(rect,16,16)
  p.end()
