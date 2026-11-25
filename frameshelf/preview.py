"""Cross-platform FFmpeg preview. JPEG frames are memory-only, never proxy files."""
import subprocess,threading,uuid,time,os
from pathlib import Path
from .core import tool
class Preview:
    def __init__(self,path,seconds=0,once=False,*,realtime=True,window=60,frame_rate=12,width=640,height=None,keyframes_only=False,on_frame=None):
        exe=tool('ffmpeg')
        if not exe:raise ValueError('缺少 FFmpeg 预览组件，请安装对应平台的 FFmpeg')
        if not Path(path).is_file():raise ValueError('原文件离线或无法访问')
        self.lock=threading.Lock();self.latest=None;self.index=-1;self.position=seconds;self.start=seconds;self.error='';self.process=None;self.closed=threading.Event();self.touched=time.monotonic();self.started=self.touched;self.done=threading.Event();self.frame_rate=frame_rate;self.on_frame=on_frame
        args=[exe,'-hide_banner','-loglevel','error','-re','-ss',str(max(0,seconds)),'-threads',str(min(8,max(2,(os.cpu_count() or 4)//2))),'-i',str(path),'-an','-t',str(window),'-vf',f'fps={frame_rate},scale={width}:-2','-threads','1','-c:v','mjpeg','-q:v','3','-f','image2pipe','pipe:1']
        if height:args[args.index('-vf')+1]=f'fps={frame_rate},scale={width}:{height}:force_original_aspect_ratio=decrease'
        if keyframes_only:args[args.index('-i'):args.index('-i')]=['-skip_frame','nokey']
        if not realtime or once:args.remove('-re')
        if once:
            args[args.index('-vf')+1]=f'scale={width}:-2';args[-1:-1]=['-frames:v','1']
        self.process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        threading.Thread(target=self.read,daemon=True).start();threading.Thread(target=self.read_errors,daemon=True).start()
    def read_errors(self):
        raw=self.process.stderr.read(2048)
        if raw:self.error=raw.decode(errors='replace')[:500]
    def read(self):
        buffer=bytearray()
        try:
            while not self.closed.is_set():
                chunk=self.process.stdout.read(4096)
                if not chunk:break
                buffer.extend(chunk)
                while True:
                    a=buffer.find(b'\xff\xd8');b=buffer.find(b'\xff\xd9',max(0,a+2))
                    if a<0 or b<0:break
                    frame=bytes(buffer[a:b+2]);del buffer[:b+2]
                    with self.lock:self.index+=1;self.latest=frame;self.position=self.start+self.index/self.frame_rate
                    if self.on_frame:self.on_frame(frame,self.position)
                if len(buffer)>8*1024*1024:self.error='解码帧过大';break
        except (OSError,ValueError):pass
        finally:self.done.set()
    def frame(self):
        self.touched=time.monotonic()
        if self.latest is None and self.touched-self.started>8:self.error='读取原文件超时，请检查外接硬盘连接及系统的文件访问提示'
        with self.lock:return self.latest,self.position,self.index,self.error
    def close(self):
        self.closed.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:self.process.kill()
class Skims:
    """Decode neighborhoods once, reuse frames across hover sessions and both clients.

    Approximate thumbnail browsing only; not a replacement for a source or edit timecode.
    One latest-wins worker, at most 64 MiB of JPEGs. No on-disk proxy, source writes or
    eager whole-project decoding. Source size/mtime invalidate old cache keys.
    """
    rate=18
    def __init__(self,previews,budget=64*1024*1024):
        from collections import OrderedDict
        self.previews=previews;self.cache=OrderedDict();self.bytes=0;self.budget=budget
        self.condition=threading.Condition();self.pending=None;self.active=None;self.decoder=None;self.stopping=False;self.failures={}
        threading.Thread(target=self.work,daemon=True,name='FrameShelf skim cache').start()
    def request(self,ident,seconds):
        import math
        seconds=float(seconds)
        if not math.isfinite(seconds) or seconds<0:raise ValueError('无效预览位置')
        path,duration=self.previews.source(ident);stat=Path(path).stat()
        if duration>0:seconds=min(seconds,max(0,duration-1/self.rate))
        signature=(path,stat.st_size,stat.st_mtime_ns);index=round(seconds*self.rate)
        with self.condition:
            failure=self.failures.get(signature)
            if failure and time.monotonic()-failure[0]<5:return {'jpeg':None,'position':seconds,'frame_key':'','pending':False,'error':failure[1]}
            candidates=[(abs(value[1]-seconds),key,value) for i in (index-1,index,index+1) if (key:=(signature,i)) in self.cache for value in [self.cache[key]]]
            nearest=min(candidates,key=lambda x:x[0]) if candidates else None
            hit=nearest is not None and nearest[0]<=1.1/self.rate
            if hit:self.cache.move_to_end(nearest[1])
            covered=self.active and self.active[0]==signature and self.active[1]<=seconds<self.active[1]+1.8
            if not hit and not covered:
                self.pending=(signature,max(0,seconds-0.12));self.condition.notify()
            return {'jpeg':__import__('base64').b64encode(nearest[2][0]).decode() if hit else None,'position':nearest[2][1] if hit else seconds,'frame_key':str(nearest[1][1]) if hit else '', 'pending':not hit}
    def put(self,signature,frame,position):
        key=(signature,round(position*self.rate))
        with self.condition:
            old=self.cache.pop(key,None)
            if old:self.bytes-=len(old[0])
            self.cache[key]=(frame,position);self.bytes+=len(frame)
            while self.bytes>self.budget and self.cache:
                _,old=self.cache.popitem(last=False);self.bytes-=len(old[0])
    def work(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda:self.pending is not None or self.stopping)
                if self.stopping:return
                signature,start=self.pending;self.pending=None;self.active=(signature,start)
            decoder=None
            try:
                decoder=Preview(signature[0],start,realtime=False,window=1.8,frame_rate=self.rate,width=480,on_frame=lambda data,pos,sig=signature:self.put(sig,data,pos))
                self.decoder=decoder
                started=time.monotonic()
                while not decoder.done.wait(.03):
                    if time.monotonic()-started>8:
                        with self.condition:self.failures[signature]=(time.monotonic(),'读取原文件超时，请检查外接硬盘连接及系统的文件访问提示')
                        break
                    with self.condition:
                        if self.stopping or (self.pending and (self.pending[0]!=signature or abs(self.pending[1]-start)>2.5)):break
                if decoder.latest is None and decoder.done.is_set():
                    with self.condition:self.failures[signature]=(time.monotonic(),'此素材暂时无法预览，请用系统播放器打开')
            except (ValueError,OSError):
                with self.condition:self.failures[signature]=(time.monotonic(),'此素材暂时无法预览，请用系统播放器打开')
            finally:
                if decoder:decoder.close()
                with self.condition:
                    self.active=None;self.decoder=None
                    if len(self.failures)>32:self.failures.pop(next(iter(self.failures)))
    def close(self):
        with self.condition:self.stopping=True;self.condition.notify_all()
        if self.decoder:self.decoder.close()

class Previews:
    def __init__(self,store):self.store=store;self.sessions={};self.generations={};self.lock=threading.RLock()
    def source(self,ident):
        import json
        with self.store.connect() as c:
            if int(ident)<0:
                row=c.execute('SELECT payload FROM resolve_entries WHERE id=?',(-int(ident),)).fetchone();path=json.loads(row[0]).get('path','') if row else ''
                row=c.execute('SELECT meta FROM assets WHERE path=?',(str(Path(path).resolve()),)).fetchone() if path else None
            else:
                row=c.execute('SELECT path,meta FROM assets WHERE id=?',(int(ident),)).fetchone();path=row['path'] if row else ''
        if not path or not Path(path).is_file():raise ValueError('原文件离线或无法访问')
        duration=float(json.loads(row['meta']).get('ffprobe',{}).get('format',{}).get('duration',0) or 0) if row else 0
        return path,duration
    def start(self,ident,seconds=0,previous=None,client=None,generation=0,once=False):
        seconds=float(seconds)
        if not __import__('math').isfinite(seconds) or seconds<0:raise ValueError('无效预览位置')
        with self.lock:
            self.cleanup()
            if client:
                if client not in ('overlay','qt'):raise ValueError('未知预览客户端')
                if int(generation)<self.generations.get(client,-1):raise ValueError('预览请求已过期')
                self.generations[client]=int(generation)
                for old,session in list(self.sessions.items()):
                    if getattr(session,'client',None)==client:self.stop(old)
            if previous:self.stop(previous)
            if len(self.sessions)>=2:raise ValueError('同时最多预览两个素材')
            with self.store.connect() as c:
                if int(ident)<0:
                    import json
                    row=c.execute('SELECT payload FROM resolve_entries WHERE id=?',(-int(ident),)).fetchone();path=json.loads(row[0])['path'] if row else ''
                else:
                    row=c.execute('SELECT path FROM assets WHERE id=?',(int(ident),)).fetchone();path=row[0] if row else ''
            session=Preview(path,seconds,once=bool(once));session.client=client;key=uuid.uuid4().hex;self.sessions[key]=session;return {'session':key}
    def stop(self,key):
        with self.lock:
            session=self.sessions.pop(key,None)
            if session:session.close()
    def cleanup(self):
        for key,session in list(self.sessions.items()):
            if time.monotonic()-session.touched>15:self.stop(key)
