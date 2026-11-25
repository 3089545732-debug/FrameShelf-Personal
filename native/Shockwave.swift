import SwiftUI
import AppKit
import Metal
import MetalKit
import QuartzCore

// The effect captures only the current workspace and never captures other windows.
// Its Metal renderer is active for one second, then releases the captured texture.
struct ShockwaveHost:NSViewRepresentable {
 let trigger:Date
 let enabled:Bool
 let onFinished:()->Void
 @Environment(\.colorScheme) private var colorScheme
 @Environment(\.accessibilityReduceMotion) private var reduceMotion
 func makeNSView(context:Context)->ShockwaveView { ShockwaveView() }
 func updateNSView(_ view:ShockwaveView,context:Context) {
  view.configure(trigger:trigger,enabled:enabled,dark:colorScheme == .dark,reduced:reduceMotion,onFinished:onFinished)
 }
 static func dismantleNSView(_ view:ShockwaveView,coordinator:()) { view.cancel() }
}

final class ShockwaveView:MTKView,MTKViewDelegate {
 private var queue:MTLCommandQueue?
 private var effectPipeline:MTLRenderPipelineState?
 private var texture:MTLTexture?
 private var startTime:CFTimeInterval=0
 private var lastTrigger=Date.distantPast
 private var currentTrigger=Date.distantPast
 private var shouldRun=false
 private var dark=false
 private var reduced=false
 private var monitor:Any?
 private var ending=false
 private var fallbackLayer:CALayer?
 private var effectActive=false
 private var onFinished:(()->Void)?

 init() {
  let gpu=MTLCreateSystemDefaultDevice()
  super.init(frame:.zero,device:gpu)
  isPaused=true;enableSetNeedsDisplay=false;preferredFramesPerSecond=40;framebufferOnly=true
  colorPixelFormat = .bgra8Unorm;clearColor=MTLClearColorMake(0,0,0,0)
  wantsLayer=true;layer?.isOpaque=false;isHidden=true;delegate=self
  guard let gpu else { return }
  DispatchQueue.global(qos:.userInitiated).async { [weak self] in
   do {
    let library=try gpu.makeLibrary(source:Self.metalSource,options:nil)
    let descriptor=MTLRenderPipelineDescriptor()
    descriptor.vertexFunction=library.makeFunction(name:"wave_vertex")
    descriptor.fragmentFunction=library.makeFunction(name:"wave_fragment")
    descriptor.colorAttachments[0].pixelFormat = .bgra8Unorm
    let pipeline=try gpu.makeRenderPipelineState(descriptor:descriptor)
    let commandQueue=gpu.makeCommandQueue()
    DispatchQueue.main.async { self?.effectPipeline=pipeline;self?.queue=commandQueue }
   } catch { NSLog("FrameShelf wave shader unavailable: %@",String(describing:error)) }
  }
 }
 required init(coder:NSCoder) { fatalError("init(coder:) is not supported") }
 override func hitTest(_ point:NSPoint)->NSView? { nil }
 override var isOpaque:Bool { false }

 func configure(trigger:Date,enabled:Bool,dark:Bool,reduced:Bool,onFinished:@escaping()->Void) {
  self.dark=dark;self.reduced=reduced;self.onFinished=onFinished;shouldRun=enabled;currentTrigger=trigger
  if !enabled { cancel();return }
  guard trigger != lastTrigger else { return }
  lastTrigger=trigger
  DispatchQueue.main.async { [weak self] in
   guard let self,self.shouldRun,self.currentTrigger==trigger else { return }
   self.begin()
  }
 }
 private func begin() {
  cancel();effectActive=true;shouldRun=true;ending=false
  // Respect Reduce Motion without moving or distorting the workspace.
  if reduced { showFallback(reduced:true);return }
  guard let root=window?.contentView,effectPipeline != nil,queue != nil,let device,bounds.width>50,bounds.height>50 else { showFallback(reduced:false);return }
  let area=convert(bounds,to:root).intersection(root.bounds)
  guard abs(area.width-bounds.width)<2,abs(area.height-bounds.height)<2,
        let bitmap=root.bitmapImageRepForCachingDisplay(in:area) else { showFallback(reduced:false);return }
  root.cacheDisplay(in:area,to:bitmap)
  guard let captured=bitmap.cgImage else { showFallback(reduced:false);return }
  // Keep the screenshot in its original color space throughout the effect.
  if let metalLayer=layer as? CAMetalLayer { metalLayer.colorspace=captured.colorSpace ?? CGColorSpace(name:CGColorSpace.sRGB) }
  do {
   let loader=MTKTextureLoader(device:device)
   texture=try loader.newTexture(cgImage:captured,options:[.origin:MTKTextureLoader.Origin.topLeft,.SRGB:false])
  } catch { showFallback(reduced:false);return }
  startTime=CACurrentMediaTime();alphaValue=1;isHidden=false;isPaused=false
  monitor=NSEvent.addLocalMonitorForEvents(matching:[.scrollWheel,.leftMouseDown,.rightMouseDown,.keyDown]) { [weak self] event in
   self?.finish();return event
  }
 }
 func cancel() { stop(notify:false) }
 func finish() { stop(notify:true) }
 private func stop(notify:Bool) {
  let wasActive=effectActive;effectActive=false
  isPaused=true;isHidden=true;texture=nil;fallbackLayer?.removeFromSuperlayer();fallbackLayer=nil
  if let monitor { NSEvent.removeMonitor(monitor);self.monitor=nil }
  if notify && wasActive { onFinished?() }
 }
 private func showFallback(reduced:Bool) {
  guard let parent=layer else { finish();return }
  let gradient=CAGradientLayer();gradient.frame=bounds;gradient.type = .radial
  gradient.startPoint=CGPoint(x:0.5,y:0);gradient.endPoint=CGPoint(x:1,y:1)
  gradient.colors=[NSColor.systemPink.withAlphaComponent(0.16).cgColor,NSColor.systemPurple.withAlphaComponent(0.10).cgColor,NSColor.clear.cgColor]
  parent.addSublayer(gradient);fallbackLayer=gradient;isHidden=false
  let opacity=CAKeyframeAnimation(keyPath:"opacity");opacity.values=[0,0.7,0];opacity.keyTimes=[0,0.2,1];opacity.duration=reduced ? 0.6 : 1.0
  gradient.add(opacity,forKey:"fade")
  DispatchQueue.main.asyncAfter(deadline:.now()+opacity.duration) { [weak self,weak gradient] in
   guard let self,self.fallbackLayer === gradient else { return };self.finish()
  }
 }
 func mtkView(_ view:MTKView,drawableSizeWillChange size:CGSize) {}
 func draw(in view:MTKView) {
  let elapsed=CACurrentMediaTime()-startTime
  if elapsed>=1.0 {
   if !ending { ending=true;DispatchQueue.main.async { [weak self] in self?.finish() } }
   return
  }
  guard let drawable=currentDrawable,let descriptor=currentRenderPassDescriptor,let texture,let queue,let pipeline=effectPipeline,
        let command=queue.makeCommandBuffer(),let encoder=command.makeRenderCommandEncoder(descriptor:descriptor) else { return }
  let parameters:[Float]=[Float(bounds.width),Float(bounds.height),Float(max(0,elapsed)),dark ? 1 : 0]
  encoder.setRenderPipelineState(pipeline);encoder.setFragmentTexture(texture,index:0)
  parameters.withUnsafeBytes { bytes in if let base=bytes.baseAddress { encoder.setFragmentBytes(base,length:bytes.count,index:0) } }
  encoder.drawPrimitives(type:.triangleStrip,vertexStart:0,vertexCount:4);encoder.endEncoding()
  command.present(drawable);command.commit()
  // The underlying interface remains interactive and is exposed smoothly at the end.
  alphaValue = elapsed>0.82 ? max(0,CGFloat((1-elapsed)/0.18)) : 1
 }

 private static let metalSource = #"""
#include <metal_stdlib>
using namespace metal;
struct WaveVertex { float4 position [[position]]; float2 uv; };
struct WaveParams { float width; float height; float time; float dark; };
vertex WaveVertex wave_vertex(uint id [[vertex_id]]) {
  const float2 positions[4]={float2(-1,-1),float2(1,-1),float2(-1,1),float2(1,1)};
  const float2 coords[4]={float2(0,1),float2(1,1),float2(0,0),float2(1,0)};
  WaveVertex v;v.position=float4(positions[id],0,1);v.uv=coords[id];return v;
}
fragment float4 wave_fragment(WaveVertex in [[stage_in]],texture2d<float> image [[texture(0)]],constant WaveParams &params [[buffer(0)]]) {
  constexpr sampler linearSampler(coord::normalized,address::clamp_to_edge,filter::linear);
  float2 size=float2(params.width,params.height), point=in.uv*size;
  float t=clamp(params.time,0.0,1.0);
  float offset=min(size.y*0.65,650.0);
  float2 origin=float2(size.x*0.5,size.y+offset);
  float maxRadius=length(float2(size.x*0.5,size.y+offset))+60.0;
  float ease=(1.0-pow(2.0,-9.0*t))/(1.0-pow(2.0,-9.0));
  float radius=offset+(maxRadius-offset)*ease;
  float2 delta=point-origin;float distance=max(length(delta),0.001);float2 direction=delta/distance;
  float x=(distance-radius)/110.0,z=x*0.75;
  float strength=min(1.0,t/0.03)*(1.0-pow(t,2.2));
  float ringAlpha=strength*exp(-1.1*pow(x/2.0,2.0));
  float edge=min(min(point.x,size.x-point.x),min(point.y,size.y-point.y));
  float edgeFade=clamp(edge/56.0,0.0,1.0);
  float2 push=direction*(7.0*2.33*z*exp(-z*z))*strength*edgeFade;
  // Subtle refraction stretches the last 60 points inward without moving the window frame.
  float bevel=22.0*strength*ringAlpha;
  float dl=clamp(1.0-point.x/60.0,0.0,1.0),dr=clamp(1.0-(size.x-point.x)/60.0,0.0,1.0);
  float db=clamp(1.0-(size.y-point.y)/60.0,0.0,1.0);
  float2 refract=float2(bevel*(dl*dl-dr*dr),-bevel*db*db);
  float2 source=(point+refract-push)/size;
  float4 base=image.sample(linearSampler,source);
  float red=image.sample(linearSampler,(point+refract-push*1.08)/size).r;
  float blue=image.sample(linearSampler,(point+refract-push*0.92)/size).b;
  float3 original=float3(red,base.g,blue);
  float4 weights=exp(-pow((float4(x)-float4(-1.5,-0.5,0.5,1.5))/0.8,2.0));
  float total=max(dot(weights,float4(1)),0.0001);
  float3 a=params.dark>0.5 ? float3(80,140,255)/255.0 : float3(110,150,255)/255.0;
  float3 b=params.dark>0.5 ? float3(160,110,255)/255.0 : float3(180,130,255)/255.0;
  float3 c=params.dark>0.5 ? float3(255,110,180)/255.0 : float3(255,130,190)/255.0;
  float3 d=params.dark>0.5 ? float3(255,190,140)/255.0 : float3(255,180,120)/255.0;
  float3 tint=(a*weights.x+b*weights.y+c*weights.z+d*weights.w)/total;
  // Limit the tint to near-neutral interface surfaces; vivid media keeps its color.
  float chroma=max(original.r,max(original.g,original.b))-min(original.r,min(original.g,original.b));
  float neutral=1.0-smoothstep(0.025,0.14,chroma);
  float3 shaded=params.dark>0.5 ? 1.0-(1.0-original)*(1.0-tint*ringAlpha*0.18) : mix(original,tint,ringAlpha*0.11)+tint*ringAlpha*0.018;
  float3 colored=mix(original,shaded,neutral);
  // Glints stay on the workspace perimeter and bottom separator, away from text.
  float side=min(min(point.x,size.x-point.x),size.y-point.y);
  float border=exp(-side/7.0)*ringAlpha*0.13;
  float footer=exp(-abs(point.y-(size.y-45.0))/1.2)*ringAlpha*0.07;
  colored=mix(colored,mix(tint,float3(1.0),0.45),clamp(border+footer,0.0,0.25));
  return float4(clamp(colored,0.0,1.0),base.a);
}
"""#
}
