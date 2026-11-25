"""Crisp, resolution-independent Fluent-inspired symbols for the Windows shell."""
from PySide6.QtCore import Qt,QRectF,QPointF
from PySide6.QtGui import QColor,QIcon,QLinearGradient,QPainter,QPainterPath,QPen,QPixmap,QBrush

def icon(name,color='#27313e',size=20):
 result=QIcon()
 for scale in (1.,1.5,2.,3.):
  pix=QPixmap(round(size*scale),round(size*scale));pix.setDevicePixelRatio(scale);pix.fill(Qt.GlobalColor.transparent)
  p=QPainter(pix);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.scale(size/24,size/24)
  if color=='siri':
   gradient=QLinearGradient(2,2,22,22)
   for stop,value in ((0,'#38a8ff'),(.35,'#6e67ff'),(.7,'#d953df'),(1,'#ff856e')):gradient.setColorAt(stop,QColor(value))
   brush=QBrush(gradient)
  else:brush=QBrush(QColor(color))
  p.setPen(QPen(brush,1.65,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin));p.setBrush(Qt.BrushStyle.NoBrush)
  if name=='search':p.drawEllipse(QRectF(3.8,3.8,12,12));p.drawLine(QPointF(14.4,14.4),QPointF(20.6,20.6))
  elif name=='grid':
   for x,y in ((3.5,3.5),(13.5,3.5),(3.5,13.5),(13.5,13.5)):p.drawRoundedRect(QRectF(x,y,7,7),1.7,1.7)
  elif name=='list':
   for y in (6,12,18):p.drawPoint(QPointF(4.5,y));p.drawLine(QPointF(8.5,y),QPointF(20.5,y))
  elif name in ('folder','folder_add'):
   path=QPainterPath();path.moveTo(3,7);path.quadTo(3,5.5,4.5,5.5);path.lineTo(9,5.5);path.lineTo(11,8);path.lineTo(19.5,8);path.quadTo(21,8,21,9.5);path.lineTo(21,18);path.quadTo(21,19.5,19.5,19.5);path.lineTo(4.5,19.5);path.quadTo(3,19.5,3,18);path.closeSubpath();p.drawPath(path)
   if name=='folder_add':p.setPen(QPen(brush,1.8,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap));p.drawLine(QPointF(18.7,1.8),QPointF(18.7,6.6));p.drawLine(QPointF(16.3,4.2),QPointF(21.1,4.2))
  elif name=='heart':
   path=QPainterPath();path.moveTo(12,20);path.cubicTo(10.5,18.8,3.2,14.2,3.2,9.2);path.cubicTo(3.2,4.3,9.2,3.4,12,7.2);path.cubicTo(14.8,3.4,20.8,4.3,20.8,9.2);path.cubicTo(20.8,14.2,13.5,18.8,12,20);p.drawPath(path)
  elif name=='sparkle':
   path=QPainterPath();path.moveTo(11,3);path.cubicTo(11.8,8.2,13.4,9.8,18.5,10.8);path.cubicTo(13.4,11.8,11.8,13.8,11,19);path.cubicTo(10.2,13.8,8.5,11.8,3.5,10.8);path.cubicTo(8.5,9.8,10.2,8.2,11,3);path.closeSubpath();p.setBrush(brush);p.setPen(Qt.PenStyle.NoPen);p.drawPath(path);p.drawEllipse(QRectF(18,3,2,2));p.drawEllipse(QRectF(18.5,16.5,1.5,1.5))
  elif name=='info':p.drawEllipse(QRectF(3.3,3.3,17.4,17.4));p.drawLine(QPointF(12,10.5),QPointF(12,16.4));p.drawPoint(QPointF(12,7.4))
  elif name=='chip':
   p.drawRoundedRect(QRectF(6,6,12,12),2,2);p.drawRoundedRect(QRectF(9,9,6,6),.8,.8)
   for t in (8,12,16):p.drawLine(QPointF(t,3.5),QPointF(t,6));p.drawLine(QPointF(t,18),QPointF(t,20.5));p.drawLine(QPointF(3.5,t),QPointF(6,t));p.drawLine(QPointF(18,t),QPointF(20.5,t))
  elif name=='network':
   p.drawRoundedRect(QRectF(3.5,5,17,6),1.5,1.5);p.drawRoundedRect(QRectF(3.5,13,17,6),1.5,1.5);p.drawPoint(QPointF(7,8));p.drawPoint(QPointF(7,16));p.drawLine(QPointF(11,8),QPointF(17,8));p.drawLine(QPointF(11,16),QPointF(17,16))
  elif name=='settings':
   for y,x in ((5.5,9),(12,15.5),(18.5,8)):
    p.drawLine(QPointF(3,y),QPointF(21,y));p.setBrush(brush);p.drawEllipse(QPointF(x,y),2.2,2.2);p.setBrush(Qt.BrushStyle.NoBrush)
  elif name=='sidebar_right':p.drawRoundedRect(QRectF(3,4.5,18,15),2.5,2.5);p.drawLine(QPointF(15,4.5),QPointF(15,19.5))
  elif name=='scan':
   path=QPainterPath();path.moveTo(18.6,8);path.arcTo(QRectF(4,4,16,16),30,145);p.drawPath(path);p.drawLine(QPointF(5.2,4.9),QPointF(5.2,8.7));p.drawLine(QPointF(5.2,8.7),QPointF(8.9,8.7))
   path=QPainterPath();path.moveTo(5.4,16);path.arcTo(QRectF(4,4,16,16),210,145);p.drawPath(path);p.drawLine(QPointF(18.8,19.1),QPointF(18.8,15.3));p.drawLine(QPointF(18.8,15.3),QPointF(15.1,15.3))
  elif name=='minimize':p.drawLine(QPointF(6,12),QPointF(18,12))
  elif name=='maximize':p.drawRect(QRectF(6,6,12,12))
  elif name=='restore':p.drawRect(QRectF(5,8,10,10));p.drawLine(QPointF(9,5),QPointF(19,5));p.drawLine(QPointF(19,5),QPointF(19,15))
  elif name=='close':p.drawLine(QPointF(6.5,6.5),QPointF(17.5,17.5));p.drawLine(QPointF(17.5,6.5),QPointF(6.5,17.5))
  p.end();result.addPixmap(pix)
 return result
