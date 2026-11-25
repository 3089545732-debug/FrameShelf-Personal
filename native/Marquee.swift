import SwiftUI
import AppKit
import QuartzCore

// Core Animation moves only two narrow edge layers, without re-rendering the grid.
struct MarqueeHost:NSViewRepresentable {
 var active:Bool
 var paused:Bool
 @Environment(\.accessibilityReduceMotion) private var reduceMotion
 func makeNSView(context:Context)->MarqueeView { MarqueeView() }
 func updateNSView(_ view:MarqueeView,context:Context) { view.configure(active:active,paused:paused || reduceMotion) }
 static func dismantleNSView(_ view:MarqueeView,coordinator:()) { view.stopImmediately() }
}

final class MarqueeView:NSView {
 private let broad=CALayer(),fine=CALayer()
 private let broadGradient=CAGradientLayer(),fineGradient=CAGradientLayer()
 private let broadMask=CAShapeLayer(),fineMask=CAShapeLayer()
 private var showing=false
 private var paused=false
 private var transition=0
 override var isOpaque:Bool { false }
 override var isFlipped:Bool { true }
 override func hitTest(_ point:NSPoint)->NSView? { nil }
 override init(frame:NSRect) {
  super.init(frame:frame)
  wantsLayer=true;layer?.isOpaque=false;layer?.backgroundColor=NSColor.clear.cgColor;layer?.opacity=0;isHidden=true
  for gradient in [broadGradient,fineGradient] {
   gradient.type = .conic;gradient.startPoint=CGPoint(x:0.5,y:0.5);gradient.endPoint=CGPoint(x:1,y:0.5)
   gradient.colors=[NSColor.clear.cgColor,NSColor.systemBlue.withAlphaComponent(0.06).cgColor,NSColor.systemCyan.withAlphaComponent(0.8).cgColor,NSColor.systemBlue.cgColor,NSColor.systemPurple.cgColor,NSColor.systemPink.cgColor,NSColor.systemOrange.withAlphaComponent(0.8).cgColor,NSColor.clear.cgColor,NSColor.clear.cgColor]
   gradient.locations=[0,0.28,0.45,0.54,0.64,0.73,0.82,0.94,1]
  }
  for shape in [broadMask,fineMask] { shape.fillColor=NSColor.clear.cgColor;shape.strokeColor=NSColor.white.cgColor;shape.lineCap = .round }
  broadMask.lineWidth=8;fineMask.lineWidth=2.5
  broad.opacity=0.22;broad.addSublayer(broadGradient);broad.mask=broadMask
  fine.opacity=0.9;fine.addSublayer(fineGradient);fine.mask=fineMask
  layer?.addSublayer(broad);layer?.addSublayer(fine)
 }
 required init?(coder:NSCoder) { fatalError("init(coder:) is not supported") }
 override func layout() {
  super.layout();CATransaction.begin();CATransaction.setDisableActions(true)
  broad.frame=bounds;fine.frame=bounds;broadMask.frame=bounds;fineMask.frame=bounds
  let outline=RoundedRectangle(cornerRadius:16,style:.continuous).path(in:bounds.insetBy(dx:5,dy:5)).cgPath
  broadMask.path=outline;fineMask.path=outline
  let side=hypot(bounds.width,bounds.height)+32
  for gradient in [broadGradient,fineGradient] { gradient.bounds=CGRect(x:0,y:0,width:side,height:side);gradient.position=CGPoint(x:bounds.midX,y:bounds.midY) }
  CATransaction.commit()
 }
 func configure(active:Bool,paused:Bool) {
  if showing != active {
   showing=active;transition+=1;let token=transition
   if active {
    isHidden=false;self.paused=false;needsLayout=true;layoutSubtreeIfNeeded()
    for gradient in [broadGradient,fineGradient] {
     gradient.speed=1;gradient.timeOffset=0;gradient.beginTime=0
     let spin=CABasicAnimation(keyPath:"transform.rotation.z");spin.fromValue=0;spin.toValue=Double.pi*2;spin.duration=5.4;spin.repeatCount = .infinity;spin.timingFunction=CAMediaTimingFunction(name:.linear)
     gradient.add(spin,forKey:"marquee")
    }
    fade(to:1,duration:0.40)
   } else {
    fade(to:0,duration:0.40)
    DispatchQueue.main.asyncAfter(deadline:.now()+0.43) { [weak self] in
     guard let self,!self.showing,self.transition==token else { return }
     self.stopImmediately()
    }
   }
  }
  if active && self.paused != paused {
   self.paused=paused
   for gradient in [broadGradient,fineGradient] { setPaused(paused,layer:gradient) }
  }
 }
 private func fade(to value:Float,duration:CFTimeInterval) {
  guard let root=layer else { return }
  let animation=CABasicAnimation(keyPath:"opacity");animation.fromValue=root.presentation()?.opacity ?? root.opacity;animation.toValue=value;animation.duration=duration;animation.timingFunction=CAMediaTimingFunction(name:.easeInEaseOut)
  CATransaction.begin();CATransaction.setDisableActions(true);root.opacity=value;CATransaction.commit();root.add(animation,forKey:"fade")
 }
 private func setPaused(_ value:Bool,layer:CALayer) {
  if value {
   let moment=layer.convertTime(CACurrentMediaTime(),from:nil);layer.speed=0;layer.timeOffset=moment
  } else if layer.speed==0 {
   let moment=layer.timeOffset;layer.speed=1;layer.timeOffset=0;layer.beginTime=0
   layer.beginTime=layer.convertTime(CACurrentMediaTime(),from:nil)-moment
  }
 }
 func stopImmediately() {
  showing=false;paused=false;isHidden=true
  layer?.removeAllAnimations();layer?.opacity=0
  for gradient in [broadGradient,fineGradient] { gradient.removeAllAnimations();gradient.speed=1;gradient.timeOffset=0;gradient.beginTime=0 }
 }
}
