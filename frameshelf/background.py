"""Opt-in warmup and idle policy. No directory discovery or model downloads here."""
import json,math,threading,time
from pathlib import Path

class Activity:
    def __init__(self,sync):self.sync=sync;self.lock=threading.Lock();self.last_seen=0;self.idle=0;self.last_motion=time.monotonic();self.last_head=None;self.resolve_running=True
    def update(self,data):
        idle=float(data.get('idle_seconds',0))
        if not math.isfinite(idle) or not 0<=idle<=7*86400:raise ValueError('无效空闲时间')
        with self.lock:self.idle=idle;self.resolve_running=bool(data.get('resolve_running',True));self.last_seen=time.monotonic()
    def connected(self):
        with self.lock:return time.monotonic()-self.last_seen<=8
    def allowed(self,seconds=60):
        now=time.monotonic()
        with self.sync.lock:state=dict(self.sync.state)
        usage=state.get('usage',{});head=(state.get('project_key'),usage.get('timeline_id'),usage.get('playhead'))
        with self.lock:
            if head!=self.last_head:self.last_motion=now;self.last_head=head
            if now-self.last_seen>8:return False,'等待助手连接'
            if self.idle<seconds:return False,'等待空闲'
            if not state.get('connected') and self.resolve_running:return False,'等待达芬奇状态'
            if state.get('connected'):
                if time.time()-state.get('updated',0)>12:return False,'等待达芬奇状态更新'
                if usage.get('rendering') is not False:return False,'等待达芬奇停止渲染'
                if usage.get('available'):
                    if usage.get('playhead') is None or now-self.last_motion<10:return False,'等待时间线停稳'
            return True,'空闲中'

class Sources:
    def __init__(self,store,sync):self.store=store;self.sync=sync
    def folders(self):
        with self.store.connect() as c:return [r[0] for r in c.execute('SELECT path FROM libraries ORDER BY path')]
    def rows(self,data):
        scope=data.get('scope','results')
        if scope in ('current','favorites'):
            rows=self.sync.rows()
            if scope=='favorites':rows=[r for r in rows if r.get('favorite')]
        elif scope=='folder':
            folder=str(Path(data.get('folder','')).resolve())
            if folder not in self.folders():raise ValueError('请先选择已导入的素材文件夹')
            rows=[r for r in self.store.rows() if Path(r['path']).is_relative_to(folder)]
        elif scope=='results':
            ids=data.get('ids',[])
            if not isinstance(ids,list) or len(ids)>100 or any(type(i) is not int for i in ids):raise ValueError('请从当前结果选择最多 100 个素材')
            wanted=set(ids);rows=[r for r in self.sync.rows() if r.get('_entry_id') in wanted]+[r for r in self.store.rows() if r['id'] in wanted]
        else:raise ValueError('未知素材范围')
        found={}
        for row in rows:
            if row.get('id') and Path(row['path']).is_file():found[row['path']]=row
        return list(found.values())

class Warmup:
    def __init__(self,store,sync,atlases,activity):
        self.store=store;self.sources=Sources(store,sync);self.atlases=atlases;self.activity=activity;self.lock=threading.Lock();self.cancelled=threading.Event();self.paused=threading.Event();self.thread=None
        self.status={'running':False,'paused':False,'done':0,'total':0,'errors':0,'message':'选择素材，生成预览缓存','idle_only':True};self.ids=[];self.cursor=0
        try:
            saved=json.loads(store.setting('warmup_checkpoint','{}'))
            if saved.get('ids'):
                self.ids=saved['ids'];self.cursor=int(saved.get('cursor',0));self.status.update(total=len(self.ids),done=self.cursor,paused=True,message='有未完成的缓存任务',idle_only=saved.get('idle_only',True))
        except (ValueError,TypeError):pass
    def state(self):
        with self.lock:return dict(self.status)
    def checkpoint(self):self.store.set_setting('warmup_checkpoint',json.dumps({'ids':self.ids,'cursor':self.cursor,'idle_only':self.status['idle_only']}))
    def allowed(self):
        if not self.activity.connected():self.status['message']='等待助手连接';return False
        ok=not self.paused.is_set()
        if self.status['idle_only']:
            idle,reason=self.activity.allowed(int(self.store.setting('idle_seconds','60')));ok=ok and idle
            if not self.paused.is_set():self.status['message']=reason if not idle else '正在生成缓存'
        return ok and not self.cancelled.is_set()
    def command(self,data):
        action=data.get('action','start')
        if action=='clear':
            if self.status['running']:raise ValueError('请先停止缓存任务')
            self.atlases.clear();return {'ok':True}
        if action=='start':
            if self.atlases.disk.stats().get('warning'):raise ValueError(self.atlases.disk.stats()['warning'])
            if self.status['running']:raise ValueError('正在生成预览缓存')
            rows=self.sources.rows(data);self.ids=[r['id'] for r in rows if r['kind']=='video' and r['status']=='ready'];self.cursor=0
            if not self.ids:raise ValueError('所选范围没有可生成缓存的视频，请先导入并生成封面')
            self.status.update(done=0,total=len(self.ids),errors=0,idle_only=bool(data.get('idle_only',True)))
        elif action=='pause':self.paused.set();self.status.update(paused=True,message='已暂停');self.checkpoint();return {'ok':True}
        elif action=='stop':self.cancelled.set();self.status['message']='正在停止';return {'ok':True}
        elif action!='resume':raise ValueError('未知预览缓存操作')
        if action=='resume' and self.status['running']:self.paused.clear();self.status['paused']=False;return {'ok':True}
        if not self.ids:raise ValueError('没有可继续的缓存任务')
        self.cancelled.clear();self.paused.clear();self.status.update(running=True,paused=False,message='正在准备');self.checkpoint()
        def run():
            try:
                while self.cursor<len(self.ids) and not self.cancelled.is_set():
                    if not self.allowed():self.cancelled.wait(.25);continue
                    ident=self.ids[self.cursor]
                    try:self.atlases.prepare(ident,self.cancelled,self.allowed)
                    except Exception as error:
                        if self.cancelled.is_set():break
                        self.status['errors']+=1;self.status['message']='已跳过：'+str(error)[:120]
                    self.cursor+=1;self.status['done']=self.cursor;self.checkpoint()
                self.status['message']='已停止，可继续' if self.cancelled.is_set() else '预览缓存已就绪'
                if self.cursor>=len(self.ids):self.ids=[];self.cursor=0;self.checkpoint()
            finally:
                self.status['running']=False
                self.status['paused']=bool(self.ids and self.cursor<len(self.ids))
        self.thread=threading.Thread(target=run,daemon=True,name='FrameShelf warmup');self.thread.start();return {'ok':True}
    def close(self):self.cancelled.set()
