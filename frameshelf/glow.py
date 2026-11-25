"""kubai-shockwave-glow adaptation: one-shot, local-only Qt GPU lens and search capsule."""
import math,struct,time,sys
from PySide6.QtCore import Qt,QTimer,QPointF,QRectF,QSize,QPropertyAnimation,QEasingCurve,QEvent
from PySide6.QtGui import QColor,QPainter,QPen,QRadialGradient,QLinearGradient,QSurfaceFormat,QVector2D,QVector3D,QConicalGradient,QShortcut,QKeySequence
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,QGraphicsOpacityEffect
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtOpenGL import QOpenGLShader,QOpenGLShaderProgram,QOpenGLTexture,QOpenGLBuffer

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

VERTEX='''attribute vec2 position; varying vec2 uv; void main(){uv=(position+1.0)*0.5;gl_Position=vec4(position,0.0,1.0);}'''
FRAGMENT='''
#ifdef GL_ES
precision highp float;
#endif
uniform sampler2D content;uniform sampler2D borders;uniform vec2 size;uniform vec2 origin;
uniform float progress;uniform float dark;varying vec2 uv;
void main(){
 vec2 p=vec2(uv.x,1.0-uv.y)*size;
 vec2 v=p-origin;float d=length(v);vec2 dir=v/max(1.0,d);
 float farthest=max(max(length(origin),length(origin-vec2(size.x,0.0))),max(length(origin-vec2(0.0,size.y)),length(origin-size)));
 float ease=(1.0-pow(2.0,-9.0*progress))/(1.0-pow(2.0,-9.0));float radius=20.0+(farthest+220.0)*ease;
 float strength=min(1.0,progress/0.03)*(1.0-pow(progress,2.2));
 float x=(d-radius)/110.0;float z=x*0.75;
 float edge=min(min(p.x,size.x-p.x),min(p.y,size.y-p.y));
 float push=7.0*2.33*z*exp(-z*z)*smoothstep(0.0,56.0,edge)*strength;
 vec2 offset=dir*push;
 float bevel=22.0*pow(max(0.0,1.0-edge/60.0),2.0)*strength*exp(-1.1*pow(x/2.0,2.0));
 vec2 inward=vec2(p.x<size.x*0.5 ? 1.0:-1.0,p.y<size.y*0.5 ? 1.0:-1.0);
 offset-=inward*bevel;
 vec2 sampleP=clamp(p-offset,vec2(0.5),size-0.5);
 vec2 sampleUV=vec2(sampleP.x/size.x,1.0-sampleP.y/size.y);
 vec2 redP=clamp(p-offset*1.08,vec2(0.5),size-0.5);vec2 blueP=clamp(p-offset*0.92,vec2(0.5),size-0.5);
 vec3 base=vec3(texture2D(content,vec2(redP.x/size.x,1.0-redP.y/size.y)).r,texture2D(content,sampleUV).g,texture2D(content,vec2(blueP.x/size.x,1.0-blueP.y/size.y)).b);
 vec3 c0=mix(vec3(110.,150.,255.),vec3(80.,140.,255.),dark)/255.;
 vec3 c1=mix(vec3(180.,130.,255.),vec3(160.,110.,255.),dark)/255.;
 vec3 c2=mix(vec3(255.,130.,190.),vec3(255.,110.,180.),dark)/255.;
 vec3 c3=mix(vec3(255.,180.,120.),vec3(255.,190.,140.),dark)/255.;
 float a=exp(-pow((x+1.5)/0.8,2.0)),b=exp(-pow((x+0.5)/0.8,2.0)),c=exp(-pow((x-0.5)/0.8,2.0)),e=exp(-pow((x-1.5)/0.8,2.0));
 vec3 ring=(c0*a+c1*b+c2*c+c3*e)/max(0.001,a+b+c+e);
 float alpha=strength*exp(-1.1*pow(x/2.0,2.0));
 vec3 light=mix(base,ring,alpha*0.24)+ring*alpha*0.048;
 vec3 bright=1.0-(1.0-base)*(1.0-ring*alpha*0.45);
 float line=texture2D(borders,sampleUV).r;
 vec3 color=mix(light,bright,dark)+mix(ring,vec3(1.0),0.2)*line*strength*exp(-1.4*pow(x/2.0,2.0))*mix(0.3,0.14,dark);
 color+=mix(ring,vec3(1.0),0.45)*exp(-edge/7.0)*alpha*0.1;
 gl_FragColor=vec4(color,1.0);
}'''

class Lens(QOpenGLWidget):
 def __init__(self,parent):
  super().__init__(parent);self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
  self.program=None;self.texture=None;self.mask=None;self.frame=None;self.lines=None;self.origin=QPointF();self.progress=0.;self.dark=True;self.failed=False
 def initializeGL(self):
  try:
   self.program=QOpenGLShaderProgram(self)
   if not self.program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex,VERTEX):raise RuntimeError(self.program.log())
   if not self.program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment,FRAGMENT):raise RuntimeError(self.program.log())
   self.program.bindAttributeLocation('position',0)
   if not self.program.link():raise RuntimeError(self.program.log())
   self.buffer=QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer);self.buffer.create();self.buffer.bind();data=struct.pack('12f',-1,-1,1,-1,-1,1,-1,1,1,-1,1,1);self.buffer.allocate(data,len(data));self.buffer.release()
  except Exception:self.failed=True
 def replace(self):
  if self.texture:self.texture.destroy()
  if self.mask:self.mask.destroy()
  self.texture=QOpenGLTexture(self.frame.mirrored());self.mask=QOpenGLTexture(self.lines.mirrored())
  for texture in (self.texture,self.mask):texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge);texture.setMinMagFilters(QOpenGLTexture.Filter.Linear,QOpenGLTexture.Filter.Linear)
 def paintGL(self):
  if self.failed or self.program is None or self.frame is None:return
  try:
   if getattr(self,'new_frame',False):self.replace();self.new_frame=False
   if self.texture is None:return
   p=self.program;p.bind();self.texture.bind(0);self.mask.bind(1);f=self.context().functions();f.glUniform1i(p.uniformLocation('content'),0);f.glUniform1i(p.uniformLocation('borders'),1);f.glUniform2f(p.uniformLocation('size'),float(self.width()),float(self.height()));f.glUniform2f(p.uniformLocation('origin'),float(self.origin.x()),float(self.origin.y()));f.glUniform1f(p.uniformLocation('progress'),float(self.progress));f.glUniform1f(p.uniformLocation('dark'),1. if self.dark else 0.)
   self.buffer.bind();p.enableAttributeArray(0);p.setAttributeBuffer(0,0x1406,0,2);self.context().functions().glDrawArrays(0x0004,0,6);p.disableAttributeArray(0);self.buffer.release();self.mask.release(1);self.texture.release(0);p.release()
  except Exception:self.failed=True;self.hide()
 def clear(self):
  if self.context() and self.isValid():
   self.makeCurrent()
   if self.texture:self.texture.destroy();self.texture=None
   if self.mask:self.mask.destroy();self.mask=None
   self.doneCurrent()
  self.frame=None;self.lines=None;self.hide()

class RingFallback(QWidget):
 def __init__(self,parent):super().__init__(parent);self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground);self.progress=0.;self.origin=QPointF();self.reduced=False;self.dark=True
 def paintEvent(self,event):
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
  t=self.progress;strength=min(1,t/.03)*(1-t**2.2)*(.5 if self.reduced else 1)
  if self.reduced:radius=min(self.width(),self.height())*.35
  else:radius=20+math.hypot(self.width(),self.height())*((1-2**(-9*t))/(1-2**(-9)))
  for i,color in enumerate(['#508cff','#a06eff','#ff6eb4','#ffbe8c'] if self.dark else ['#6e96ff','#b482ff','#ff82be','#ffb478']):
   c=QColor(color);c.setAlphaF(max(0,min(1,strength*.13)));p.setPen(QPen(c,45));p.drawEllipse(self.origin,radius+(i-1.5)*45,radius+(i-1.5)*45)
  p.end()

class HaloLayer:
 def __init__(self,content,dark):
  self.content=content;self.dark=dark;self.lens=Lens(content);self.lens.hide();self.rings=RingFallback(content);self.rings.hide();self.timer=QTimer(content);self.timer.timeout.connect(self.tick);self.running=False
 def trigger(self,source,reduced=False):
  if self.running:return False
  reduced=reduced or system_reduced_motion();self.running=True;self.reduced=reduced;self.began=time.monotonic();origin=source.mapTo(self.content,source.rect().center());rect=self.content.rect()
  self.rings.setGeometry(rect);self.rings.origin=QPointF(origin);self.rings.reduced=reduced;self.rings.dark=self.dark()
  if not reduced:
   self.lens.setGeometry(rect);self.lens.frame=self.content.grab().toImage();self.lens.origin=QPointF(origin);self.lens.dark=self.dark();self.lens.progress=0.;self.lens.new_frame=True
   from PySide6.QtGui import QImage
   mask=QImage(rect.size(),QImage.Format.Format_RGBA8888);mask.fill(Qt.GlobalColor.black);p=QPainter(mask);p.setPen(QPen(Qt.GlobalColor.white,1))
   # Border-only mask: no pictures, text or icons are included.
   for widget in self.content.findChildren(QWidget):
    if widget.isVisible() and (widget.inherits('QLineEdit') or widget.inherits('QComboBox') or widget.inherits('QGroupBox') or widget.inherits('QListWidget')):
     point=widget.mapTo(self.content,widget.rect().topLeft());p.drawRoundedRect(QRectF(point.x(),point.y(),widget.width()-1,widget.height()-1),7,7)
     if widget.inherits('QListWidget'):
      for i in range(widget.count()):
       r=widget.visualItemRect(widget.item(i))
       if not widget.viewport().rect().intersects(r):continue
       origin=widget.viewport().mapTo(self.content,r.topLeft());p.drawRoundedRect(QRectF(origin.x(),origin.y(),r.width()-1,r.height()-1),7,7)
   p.end();self.lens.lines=mask;self.lens.show();self.lens.raise_()
  else:self.rings.show();self.rings.raise_()
  self.timer.start(16);return True
 def tick(self):
  t=(time.monotonic()-self.began)/(.6 if self.reduced else 1.)
  if t>=1:self.stop();return
  if not self.reduced and not self.lens.failed and self.lens.context() is None and t<.2:self.lens.update();return
  if self.reduced or self.lens.failed or not self.lens.isValid():
   self.lens.hide();self.rings.progress=t;self.rings.show();self.rings.raise_();self.rings.update()
  else:self.lens.progress=t;self.lens.update()
 def stop(self):self.timer.stop();self.running=False;self.lens.clear();self.rings.hide()

class SearchCapsule(QWidget):
 def __init__(self,field,submit,parent=None,reduced=None):
  super().__init__(parent);self.reduced=reduced or system_reduced_motion;self.field=field;self.submit=submit;self.expanded=False;self.setFixedSize(300,44);self.anim=QTimer(self);self.anim.timeout.connect(self.animate);self.highlight=0.
  self.shortcut=QShortcut(QKeySequence('Meta+K' if sys.platform=='darwin' else 'Ctrl+K'),self);self.shortcut.activated.connect(self.expand)
  self.pill=QPushButton('✦  用 AI 搜索画面          '+('⌘ K' if sys.platform=='darwin' else 'Ctrl K'),self);self.pill.setGeometry(0,0,300,44);self.pill.setStyleSheet('border-radius:22px;');self.pill.clicked.connect(self.expand);self.field.textChanged.connect(lambda text:self.pill.setText("✦  "+(text[:24] or "用 AI 搜索画面")+"    "+("⌘ K" if sys.platform=="darwin" else "Ctrl K")))
  self.card=QWidget(self);self.card.setObjectName("capsuleCard");self.card.setStyleSheet("QWidget#capsuleCard {background:transparent;}");v=QVBoxLayout(self.card);v.setContentsMargins(16,9,16,8);self.field.setParent(self.card);self.field.setStyleSheet('border:0;background:transparent;padding:0;');v.addWidget(self.field)
  line=QHBoxLayout();label=QLabel('本地内容搜索');label.setObjectName('muted');line.addWidget(label);line.addStretch();go=QPushButton('查找');go.clicked.connect(submit);line.addWidget(go);close=QPushButton('收起');close.clicked.connect(self.collapse);line.addWidget(close);v.addLayout(line);self.card.setGeometry(0,0,460,100);self.fade=QGraphicsOpacityEffect(self.card);self.card.setGraphicsEffect(self.fade);self.card.hide()
 def expand(self):
  if self.expanded:return
  self.expanded=True;self.start=time.monotonic();self.pill.hide();self.card.show();self.field.setFocus();
  if self.reduced():self.setFixedSize(460,100);self.fade.setOpacity(1);return
  self.anim.start(16)
 def collapse(self):
  self.expanded=False;self.start=time.monotonic()
  if self.reduced():self.anim.stop();self.setFixedSize(300,44);self.card.hide();self.pill.show();return
  self.anim.start(16)
 def animate(self):
  elapsed=time.monotonic()-self.start
  if self.expanded:
   t=min(1.,elapsed/.58);progress=1-math.exp(-8*t)*math.cos(6*t);progress=max(0,min(1.02,progress));w=300+160*progress;h=44+56*progress;self.highlight=math.sin(math.pi*min(1,elapsed/.9))*.75;self.fade.setOpacity(max(0,min(1,(progress-.3)/.7)))
   if elapsed>=.9:self.anim.stop();self.setFixedSize(460,100);self.highlight=0
  else:
   t=min(1,elapsed/.32);progress=t*t*(3-2*t);w=460-160*progress;h=100-56*progress;self.highlight=0
   if t>=1:self.anim.stop();self.card.hide();self.pill.show();self.setFixedSize(300,44)
  if self.anim.isActive():self.setFixedSize(int(w),int(h))
  self.update()
 def paintEvent(self,event):
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);rect=QRectF(self.rect()).adjusted(.7,.7,-.7,-.7)
  dark=not hasattr(self.window(),'theme') or self.window().theme.currentIndex()==0
  gradient=QLinearGradient(rect.topLeft(),rect.bottomRight())
  for location,color in ([(0,'#4a4f57'),(.28,'#33373d'),(.5,'#555b64'),(1,'#33373d')] if dark else [(0,'#eef0f3'),(.28,'#c4cad2'),(.5,'#f1f3f5'),(1,'#bcbfc7')]):gradient.setColorAt(location,QColor(color))
  p.setPen(QPen(gradient,1));p.setBrush(QColor('#1e1e21' if dark else '#ffffff'));p.drawRoundedRect(rect,16 if self.expanded else 22,16 if self.expanded else 22)
  if self.highlight:
   light=QConicalGradient(rect.center(),-60+360*min(1,(time.monotonic()-self.start)/.9));color=QColor('white');color.setAlphaF(self.highlight*.8);light.setColorAt(0,QColor(255,255,255,0));light.setColorAt(.78,QColor(255,255,255,0));light.setColorAt(.91,color);light.setColorAt(1,QColor(255,255,255,0));p.setPen(QPen(light,1));p.setBrush(Qt.BrushStyle.NoBrush);p.drawRoundedRect(rect,16,16)
  p.end()
