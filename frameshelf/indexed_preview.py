"""Reusable, isolated FFmpeg-library decoder; all source files are opened read-only."""
import io,json,os,subprocess,sys,threading,time,uuid
from pathlib import Path

class DecoderPool:
    def __init__(self,command=None):
        self.command=command;self.lock=threading.RLock();self.jobs={};self.process=None;self.epoch=0;self.stopped=False;self.ready=threading.Event()
        self._start()
    def _start(self):
        self.epoch+=1;epoch=self.epoch;self.ready.clear()
        command=self.command or ([sys.executable,'--atlas-worker','--persistent'] if getattr(sys,'frozen',False) else [sys.executable,'-m','frameshelf.indexed_preview','--persistent'])
        env=dict(os.environ)
        if not getattr(sys,'frozen',False):env['PYTHONPATH']=str(Path(__file__).resolve().parent.parent)+os.pathsep+env.get('PYTHONPATH','')
        process=subprocess.Popen(command,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        self.process=process
        threading.Thread(target=self._read,args=(process,epoch),daemon=True).start()
        threading.Thread(target=self._drain_errors,args=(process,),daemon=True).start()
    def _drain_errors(self,process):
        try:
            while process.stderr.read(4096):pass
        finally:process.stderr.close()
    def _retire(self,process):
        if not process:return
        if process.poll() is None:
            try:process.kill()
            except OSError:pass
        try:process.stdin.close()
        except OSError:pass
        threading.Thread(target=process.wait,daemon=True).start()
    def _send(self,message):
        self.process.stdin.write(json.dumps(message).encode()+b'\n');self.process.stdin.flush()
    def submit(self,job):
        with self.lock:
            if self.stopped:raise ValueError('预览组件已关闭')
            if self.process.poll() is not None:self._restart()
            self.jobs[job.key]=job
            try:self._send({'op':'job','id':job.key,'config':job.config})
            except (OSError,BrokenPipeError):self._restart()
    def cancel(self,job):
        with self.lock:
            if job.key not in self.jobs:return
            epoch=self.epoch
            try:self._send({'op':'cancel','id':job.key})
            except OSError:pass
        # An unresponsive file open must not hold up the next clip.
        def recover():
            with self.lock:
                if not self.stopped and epoch==self.epoch and job.key in self.jobs:self._restart()
        timer=threading.Timer(.35,recover);timer.daemon=True;timer.start()
    def _restart(self):
        old=self.process
        self.jobs={key:job for key,job in self.jobs.items() if not job.closed.is_set()}
        self._start()
        self._retire(old)
        for job in list(self.jobs.values()):self._send({'op':'job','id':job.key,'config':job.config})
    def _read(self,process,epoch):
        try:
            while header:=process.stdout.readline(4096):
                meta=json.loads(header);size=int(meta.get('size',0))
                if size<0 or size>2*1024*1024:raise ValueError('预览帧大小无效')
                data=process.stdout.read(size) if size else None
                if data is not None and len(data)!=size:raise ValueError('预览帧不完整')
                with self.lock:
                    if epoch!=self.epoch:return
                    if meta.get('ready'):self.ready.set();continue
                    job=self.jobs.get(meta.get('id'))
                    if not job:continue
                    if meta.get('error'):job.error=meta['error']
                    if data and not job.closed.is_set():
                        job.latest=data
                        if job.on_frame:job.on_frame(data,float(meta['seconds']))
                    if meta.get('end'):job.done.set();self.jobs.pop(job.key,None)
        except (ValueError,OSError,KeyError):pass
        finally:
            with self.lock:
                if epoch==self.epoch:
                    for job in self.jobs.values():
                        if not job.closed.is_set():job.error=job.error or '预览组件已断开，请重新悬停'
                        job.done.set()
                    self.jobs.clear()
            process.stdout.close()
    def close(self):
        with self.lock:
            self.stopped=True;self.epoch+=1
            for job in self.jobs.values():job.done.set()
            self.jobs.clear();process=self.process
        self._retire(process)
        if process:
            try:process.wait(timeout=1)
            except subprocess.TimeoutExpired:pass

_pool=None
_pool_lock=threading.Lock()
def warm_decoder():
    global _pool
    with _pool_lock:
        if _pool is None or _pool.stopped:_pool=DecoderPool()
        return _pool
def shutdown_decoder():
    global _pool
    with _pool_lock:
        if _pool:_pool.close();_pool=None

class IndexedPreview:
    def __init__(self,path,seconds=0,*,window=60,frame_rate=12,width=384,height=216,keyframes_only=False,on_frame=None,priority=0,known=None,**ignored):
        self.latest=None;self.error='';self.done=threading.Event();self.closed=threading.Event();self.on_frame=on_frame;self.key=uuid.uuid4().hex
        self.config={'path':str(path),'start':seconds,'duration':seconds+window,'rate':frame_rate,'width':width,'height':height,'keyframes_only':keyframes_only,'priority':priority,'known':known or []}
        self.pool=warm_decoder();self.pool.submit(self)
    def close(self):
        if self.closed.is_set():return
        self.closed.set();self.pool.cancel(self);self.done.set()

def _decode(av,config,emit,cancelled,containers):
    path=config['path'];duration=float(config['duration']);start=float(config['start']);rate=float(config['rate']);width=int(config['width']);height=int(config['height'])
    if not Path(path).is_file() or duration<=0 or rate<=0:raise ValueError('无效预览素材')
    stat=Path(path).stat();signature=(path,stat.st_size,stat.st_mtime_ns)
    if signature not in containers:
        for previous in containers.values():previous.close()
        containers.clear();containers[signature]=av.open(path,mode='r',timeout=(5,5))
        stream=containers[signature].streams.video[0];stream.thread_type='SLICE';stream.codec_context.thread_count=min(4,max(2,(os.cpu_count() or 4)//2))
    container=containers[signature];stream=container.streams.video[0]
    stream.codec_context.skip_frame='NONKEY' if config['keyframes_only'] else 'DEFAULT'
    time_base=float(stream.time_base);offset=float((stream.start_time or 0)*stream.time_base);emitted=set(config.get('known',[]))
    def output(frame):
        if cancelled.is_set():return
        seconds=max(0,float(frame.time if frame.time is not None else frame.pts*stream.time_base)-offset);key=round(seconds*1_000_000)
        if key in emitted:return
        emitted.add(key);scale=min(width/frame.width,height/frame.height);w=max(2,int(frame.width*scale)//2*2);h=max(2,int(frame.height*scale)//2*2)
        image=frame.reformat(width=w,height=h,format='rgb24').to_image();rotation=float(getattr(frame,'rotation',0) or 0)
        if rotation:image=image.rotate(rotation,expand=True)
        buffer=io.BytesIO();image.save(buffer,format='JPEG',quality=79)
        if not cancelled.is_set():emit(buffer.getvalue(),seconds)
    if config['keyframes_only']:
        target=start;seen=set();targets=[max(start,min(duration-.001,float(config.get('priority',0))))]
        while target<duration:targets.append(target);target+=1/rate
        for target in targets:
            if cancelled.is_set():return
            container.seek(int((target+offset)/time_base),stream=stream,backward=True,any_frame=False)
            for packet in container.demux(stream):
                if cancelled.is_set():return
                if packet.pts is None or not packet.is_keyframe:continue
                if packet.pts in seen:break
                key=packet.pts;decoded=stream.codec_context.decode(packet)
                if not decoded:decoded=stream.codec_context.decode(None)
                if decoded:seen.add(key);output(decoded[0])
                break
    else:
        priority=float(config.get('priority',0))
        if priority>start:
            container.seek(int((priority+offset)/time_base),stream=stream,backward=True,any_frame=False)
            for frame in container.decode(stream):
                if cancelled.is_set():return
                if float(frame.time or 0)-offset+.0001>=priority:output(frame);break
        container.seek(int((start+offset)/time_base),stream=stream,backward=True,any_frame=False)
        next_time=start
        for frame in container.decode(stream):
            if cancelled.is_set():return
            seconds=float(frame.time if frame.time is not None else frame.pts*stream.time_base)-offset
            if seconds>=duration:break
            if seconds+.0001<next_time:continue
            output(frame);next_time=max(next_time+1/rate,seconds)

def run(persistent=False):
    out=os.fdopen(os.dup(1),'wb',buffering=0);input_stream=sys.stdin or os.fdopen(os.dup(0),'r',encoding='utf-8');io_lock=threading.Lock();containers={}
    def send(meta,data=b''):
        with io_lock:out.write(json.dumps(meta).encode()+b'\n');out.write(data)
    try:
        import av
        from PIL import Image # Warm image conversion alongside codec libraries.
        if not persistent:
            config=json.load(input_stream)
            try:_decode(av,config,lambda data,seconds:send({'seconds':seconds,'size':len(data)},data),threading.Event(),containers)
            except Exception as error:send({'error':str(error)[:300]})
            return
        condition=threading.Condition();state={'pending':None,'active':None,'closed':False};send({'ready':True})
        def control():
            try:
                for line in input_stream:
                    message=json.loads(line)
                    with condition:
                        if message['op']=='job':
                            if state['active']:state['active'][1].set()
                            if state['pending']:send({'id':state['pending']['id'],'end':True})
                            state['pending']=message;condition.notify_all()
                        elif message['op']=='cancel':
                            if state['active'] and state['active'][0]==message['id']:state['active'][1].set()
                            if state['pending'] and state['pending']['id']==message['id']:state['pending']=None;send({'id':message['id'],'end':True})
            finally:
                with condition:
                    state['closed']=True
                    if state['active']:state['active'][1].set()
                    condition.notify_all()
                os._exit(0) # Parent pipe closed: never leave a file reader orphaned.
        threading.Thread(target=control,daemon=True).start()
        while True:
            with condition:
                condition.wait_for(lambda:state['pending'] or state['closed'],timeout=2)
                if state['closed']:break
                message=state['pending'];state['pending']=None
                if message:cancelled=threading.Event();state['active']=(message['id'],cancelled)
            if message is None:
                for container in containers.values():container.close()
                containers.clear();continue
            try:_decode(av,message['config'],lambda data,seconds:send({'id':message['id'],'seconds':seconds,'size':len(data)},data),cancelled,containers)
            except Exception as error:
                if not cancelled.is_set():send({'id':message['id'],'error':str(error)[:300]})
                for container in containers.values():container.close()
                containers.clear()
            finally:
                send({'id':message['id'],'end':True})
                with condition:state['active']=None
    except (BrokenPipeError,ConnectionResetError):pass
    finally:
        for container in containers.values():container.close()
        out.close()
if __name__=='__main__':run(persistent='--persistent' in sys.argv)
