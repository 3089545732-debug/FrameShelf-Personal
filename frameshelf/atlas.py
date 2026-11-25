"""Bounded thumbnail atlases for client-local skimming. Originals remain read-only."""
import base64, io, json, math, sqlite3, threading, time, uuid
from PIL import Image
from collections import OrderedDict
from pathlib import Path
from .indexed_preview import IndexedPreview as AtlasDecoder
from .disk_cache import DiskAtlasCache

class AtlasCache:
    def __init__(self,previews,budget=64*1024*1024):
        self.previews=previews;self.budget=budget;self.records=OrderedDict();self.bytes=0
        self.disk=DiskAtlasCache(previews.store.root,int(previews.store.setting('preview_cache_mb','2048'))*1024**2);self.background=[]
        self.condition=threading.Condition();self.focus=None;self.generation=-1;self.released_generation=-1;self.stopping=False;self.decoder=None
        self.worker=threading.Thread(target=self.work,daemon=True,name='FrameShelf thumbnail atlas');self.worker.start()
    def starter_frames(self,ident):
        # Only read our existing derived images. Never create a proxy or re-open the source here.
        with self.previews.store.connect() as c:
            if int(ident)<0:
                entry=c.execute('SELECT payload FROM resolve_entries WHERE id=?',(-int(ident),)).fetchone()
                path=json.loads(entry[0]).get('path','') if entry else ''
                row=c.execute('SELECT frames FROM assets WHERE path=?',(str(Path(path).resolve()),)).fetchone() if path else None
            else:row=c.execute('SELECT frames FROM assets WHERE id=?',(int(ident),)).fetchone()
        result=[];root=(self.previews.store.root/'cache').resolve()
        for index,frame in enumerate(json.loads(row[0])[:3] if row else []):
            try:
                path=Path(frame['path']).resolve()
                if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size>2*1024*1024:continue
                with Image.open(path) as image:
                    image=image.convert('RGB');image.thumbnail((384,216));buffer=io.BytesIO();image.save(buffer,format='JPEG',quality=79)
                result.append({'key':-index-1,'seconds':float(frame['time']),'jpeg':base64.b64encode(buffer.getvalue()).decode()})
            except (OSError,ValueError,KeyError,TypeError):continue
        return result
    def request(self,ident,after=0,generation=0,seconds=None):
        after=int(after);generation=int(generation)
        if after<0 or after>10000 or generation<0:raise ValueError('无效预览请求')
        path,duration=self.previews.source(ident)
        if not math.isfinite(duration) or duration<=0:raise ValueError('视频时长尚未读取，请稍后重试')
        priority=max(0,min(duration-0.001,float(seconds or 0)))
        if not math.isfinite(priority):raise ValueError('无效预览位置')
        st=Path(path).stat();signature=(path,st.st_size,st.st_mtime_ns)
        with self.condition:
            if generation<=self.released_generation:raise ValueError('预览请求已结束')
            if generation<self.generation:raise ValueError('预览请求已过期')
            if generation==self.generation and self.focus not in (None,signature):raise ValueError('预览请求已过期')
            self.generation=generation;self.focus=signature
            record=self.record(signature,duration,ident)
            if record['error'] and time.monotonic()>=record['retry_at']:record['error']=''
            record['priority']=priority
            self.records.move_to_end(signature);self.condition.notify_all();self.evict()
            # Progressive batches are transferred once, not once per mouse position.
            if after>len(record['frames']):after=0
            batch=record['frames'][after:after+24]
            return {'posters':record['posters'] if after==0 else [],'version':record['version'],'duration':duration,'step':1/record['rate'],'coarse':record['coarse'],'frames':[{'key':key,'seconds':pos,'jpeg':base64.b64encode(data).decode()} for key,pos,data in batch], 'next':after+len(batch),'complete':record['complete'] and after+len(batch)>=len(record['frames']),'error':record['error']}
    def record(self,signature,duration,ident):
        record=self.records.get(signature)
        if record is not None:return record
        precise=duration<=20;rate=min(24,240/duration) if precise else min(6,160/duration)
        record={'posters':self.starter_frames(ident),'version':uuid.uuid4().hex,'frames':[],'indices':set(),'duration':duration,'rate':rate,'coarse':not precise,'complete':False,'error':'','retry_at':0,'building':False,'bytes':0,'start':0.0,'disk_done':False,'persisted':False}
        try:cached=self.disk.load(signature)
        except (sqlite3.Error,OSError):cached=None
        if cached:
            meta,frames=cached;record.update(meta,frames=frames,indices={f[0] for f in frames},complete=True,disk_done=True,persisted=True,bytes=sum(len(f[2]) for f in frames))
            self.bytes+=record['bytes']
        self.records[signature]=record;return record
    def prepare(self,ident,cancelled,allowed=lambda:True):
        path,duration=self.previews.source(ident)
        if duration<=0:raise ValueError('视频时长尚未读取')
        st=Path(path).stat();signature=(path,st.st_size,st.st_mtime_ns)
        try:
            while not cancelled.is_set() and not self.stopping:
                with self.condition:
                    record=self.record(signature,duration,ident)
                    if record['complete'] and record['disk_done']:
                        if not record['persisted']:raise ValueError('预览已生成，但缓存写入失败，请检查本地剩余空间')
                        return
                    if record['error']:raise ValueError(record['error'])
                    if allowed():
                        if signature not in self.background:self.background.append(signature)
                    elif signature in self.background:self.background.remove(signature)
                    self.condition.notify_all()
                cancelled.wait(.1)
            raise RuntimeError('预览缓存已停止')
        finally:
            with self.condition:
                if signature in self.background:self.background.remove(signature)
                self.condition.notify_all()
    def select_work(self):
        for signature in [self.focus]+self.background:
            record=self.records.get(signature)
            if record and not record['complete'] and not record['building'] and time.monotonic()>=record['retry_at']:return signature
        return None
    def foreground_pending(self,signature):
        record=self.records.get(self.focus)
        return self.focus!=signature and record and not record['complete']
    def clear(self):
        with self.condition:
            if self.background or any(r['building'] for r in self.records.values()):raise ValueError('请先停止预览缓存并移开预览，再清理缓存')
            self.records.clear();self.bytes=0;self.disk.clear()
    def release(self,generation):
        with self.condition:
            if int(generation)!=self.generation:return False
            self.released_generation=int(generation);self.focus=None;self.condition.notify_all();return True
    def evict(self):
        while (len(self.records)>12 or self.bytes>self.budget) and len(self.records)>1:
            victim=next((key for key in self.records if key!=self.focus and key not in self.background),None)
            if victim is None:break
            record=self.records.pop(victim);self.bytes-=record['bytes']
    def put(self,signature,record,data,position):
        with self.condition:
            if self.records.get(signature) is not record:return
            key=round(position*1_000_000)
            if key in record['indices']:return
            record['indices'].add(key);record['frames'].append((key,position,data));record['bytes']+=len(data);self.bytes+=len(data)
            record['start']=position+1/record['rate'];self.evict()
    def work(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda:self.stopping or self.select_work() is not None,timeout=.1)
                if self.stopping:return
                signature=self.select_work();record=self.records.get(signature)
                if record is None or record['complete'] or record['building'] or time.monotonic()<record['retry_at']:continue
                record['building']=True;start=0.0
            decoder=None;interrupted=False
            try:
                decoder=AtlasDecoder(signature[0],start,realtime=False,window=max(.1,record['duration']-start),frame_rate=record['rate'],width=384,height=216,keyframes_only=record['coarse'],priority=record.get('priority',0),known=list(record['indices']),on_frame=lambda frame,pos,sig=signature,rec=record:self.put(sig,rec,frame,pos))
                self.decoder=decoder;began=time.monotonic();last_count=0;last_progress=began
                while not decoder.done.wait(.02):
                    with self.condition:
                        if self.stopping or (signature!=self.focus and (signature not in self.background or self.foreground_pending(signature))):interrupted=True;break
                        count=len(record['frames'])
                    if count!=last_count:last_count=count;last_progress=time.monotonic()
                    if time.monotonic()-last_progress>8:raise TimeoutError('读取原文件超时，请检查外接硬盘连接及系统访问提示')
                if not interrupted:
                    with self.condition:
                        if decoder.error:raise ValueError(decoder.error)
                        if not record['frames']:raise ValueError('此素材无法生成预览，请使用系统播放器打开')
                        record['complete']=True;record['error']=''
                    try:record['persisted']=self.disk.save(signature,record)
                    except (sqlite3.Error,OSError):record['persisted']=False
                    finally:record['disk_done']=True
            except (ValueError,OSError,TimeoutError) as error:
                with self.condition:record['error']=str(error);record['retry_at']=time.monotonic()+5
            finally:
                if decoder:decoder.close()
                with self.condition:record['building']=False;self.decoder=None;self.condition.notify_all()
    def close(self):
        with self.condition:self.stopping=True;self.condition.notify_all()
        if self.decoder:self.decoder.close()
