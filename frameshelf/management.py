import threading,json
from .core import Pipeline,local_api,verify_model,Cancelled
from .background import Activity,Sources,Warmup
import time
class Management:
    def __init__(self,store,sync,atlases=None,activity=None):
        self.store=store;self.sync=sync;self.lock=threading.Lock();self.pipeline=None;self.running=False;self.pending_ai=False;self.task_project_key='';self.message='就绪';self.logs=[]
        self.activity=activity or Activity(sync);self.sources=Sources(store,sync);self.warmup=Warmup(store,sync,atlases,self.activity) if atlases else None;self.automatic=False;self.waiting_idle=False;self.idle_retry_after=0
    def idle_gate(self):
        while self.pipeline and not self.pipeline.cancelled.is_set():
            if self.store.setting('idle_ai','0')!='1':raise Cancelled()
            allowed,reason=self.activity.allowed(int(self.store.setting('idle_seconds','60')))
            if allowed:
                if self.waiting_idle:self.progress('继续自动分析')
                self.waiting_idle=False;return
            if not self.waiting_idle:self.progress(reason+'，当前画面完成后暂停')
            self.waiting_idle=True;self.pipeline.cancelled.wait(.25)
        raise Cancelled()
    def progress(self,text):
        with self.lock:self.message=text;self.logs=(self.logs+[text])[-200:]
    def state(self):
        with self.sync.lock:sync=dict(self.sync.state)
        keys=[('vision_model',''),('embedding_model',''),('resolve_sync','1'),('auto_metadata','1'),('analysis_profile','detail'),('idle_ai','0'),('idle_seconds','60'),('idle_scope','current'),('idle_folder',''),('preview_cache_mb','2048')]
        allowed,reason=self.activity.allowed(int(self.store.setting('idle_seconds','60')))
        return {'sync':sync,'task':{'running':self.running,'paused':bool(self.pipeline and self.pipeline.paused.is_set()),'automatic':self.automatic,'waiting_idle':self.waiting_idle,'message':self.message,'logs':self.logs[-50:]},'settings':{k:self.store.setting(k,d) for k,d in keys},'warmup':self.warmup.state() if self.warmup else {},'cache':self.warmup.atlases.disk.stats() if self.warmup else {},'folders':self.sources.folders(),'idle':{'allowed':allowed,'message':reason}}
    def start(self,folder=None,ai=True,automatic=False,paths_override=None):
        with self.lock:
            if self.running:
                if ai:
                    self.pending_ai=True;self.message='AI 分析已排队，等待当前画面完成'
                    if self.automatic and not automatic:self.pipeline.cancelled.set()
                return
            self.task_project_key=self.store.setting('resolve_project_key') if not folder else '';self.running=True;self.automatic=automatic;self.waiting_idle=False;self.pipeline=Pipeline(self.store,self.idle_gate if automatic else None)
        def work():
            try:
                if ai:self.progress('正在准备本机模型')
                from .core import ensure_server
                if ai:
                    ensure_server()
                    model=self.store.setting('vision_model')
                    if not model:raise ValueError('尚未选择内容模型，未执行 AI 分析；请在 AI 分析页选择已安装的视觉模型')
                    if 'vision' not in verify_model(model).get('capabilities',[]):raise ValueError('所选模型不支持图像理解')
                paths=paths_override if paths_override is not None else [r['path'] for r in self.sync.rows() if r['id'] and r['path']]
                result=self.pipeline.execute(folder=folder,asset_paths=None if folder else set(paths),model=self.store.setting('vision_model') if ai else '',embedding_model=self.store.setting('embedding_model') if ai else '',progress=self.progress,analysis_profile='quick' if automatic else self.store.setting('analysis_profile','detail'))
                self.progress(f'已完成 · 读取信息 {result["metadata"]} 项 · AI 识别 {result["ai"]} 项 · 失败 {result["errors"]} 项')
            except Cancelled:self.progress('已停止')
            except Exception as e:self.idle_retry_after=time.monotonic()+300;self.progress('任务结束：'+str(e))
            finally:
                self.running=False;self.waiting_idle=False
                if self.pending_ai:self.pending_ai=False;self.start(ai=True)
        threading.Thread(target=work,daemon=True).start()
    def tick(self):
        if self.running and self.task_project_key and self.task_project_key!=self.store.setting('resolve_project_key'):
            self.pending_ai=False;self.pipeline.cancelled.set()
        if self.running and self.automatic and self.store.setting('idle_ai','0')!='1':self.pipeline.cancelled.set()
        if self.store.setting('auto_metadata','1')=='1' and not self.running:
            if any(r['id'] and r.get('status')=='pending' for r in self.sync.rows()):self.start(ai=False)
        if not self.running and self.store.setting('idle_ai','0')=='1' and time.monotonic()>=self.idle_retry_after and self.store.setting('vision_model'):
            allowed,_=self.activity.allowed(int(self.store.setting('idle_seconds','60')))
            if allowed:
                try:
                    rows=self.sources.rows({'scope':self.store.setting('idle_scope','current'),'folder':self.store.setting('idle_folder')})
                    paths={r['path'] for r in rows if r['status']=='ready' and r['ai_status']=='pending'}
                    if paths:self.start(automatic=True,paths_override=paths)
                except Exception:self.idle_retry_after=time.monotonic()+60
    def command(self,route,data):
        if route=='warmup':
            if not self.warmup:raise ValueError('预览缓存组件尚未就绪')
            return self.warmup.command(data)
        if route=='sync':self.sync.trigger.set();return {'ok':True}
        if route=='task':
            action=data.get('action')
            if action in ('start','retry'):
                if not self.store.setting('vision_model'):raise ValueError('尚未选择内容模型，未启动分析；请先在 AI 分析页选择本地视觉模型')
                self.start()
            elif self.pipeline:
                if action=='pause':self.pipeline.paused.set()
                elif action=='resume':self.pipeline.paused.clear()
                elif action=='stop':self.pipeline.cancelled.set()
            return {'ok':True}
        if route=='folder':self.start(folder=data['path'],ai=False);return {'ok':True}
        if route=='settings':
            for k,v in data.items():
                if k not in ('vision_model','embedding_model','resolve_sync','auto_metadata','analysis_profile','idle_ai','idle_seconds','idle_scope','idle_folder','preview_cache_mb'):raise ValueError('未知设置')
                if k=='idle_scope' and v not in ('current','favorites','folder'):raise ValueError('未知闲时素材范围')
                if k=='idle_folder' and v and str(v) not in self.sources.folders():raise ValueError('请先导入该文件夹')
                if k=='idle_seconds' and str(v) not in ('30','60','180','300'):raise ValueError('未知空闲间隔')
                if k=='preview_cache_mb':
                    if str(v) not in ('512','2048','8192'):raise ValueError('未知缓存容量')
                    if self.warmup:self.warmup.atlases.disk.set_budget(int(v)*1024**2)
                if k=='analysis_profile' and v not in ('quick','detail'):raise ValueError('未知分析方式')
                if k.endswith('_model') and v:verify_model(v)
                if k in ('resolve_sync','auto_metadata','idle_ai') and v not in ('0','1'):raise ValueError('无效设置')
                self.store.set_setting(k,str(v))
            return {'ok':True}
        if route=='pool':
            import subprocess,sys
            key=data.get('project_key')
            if not key or key!=self.store.setting('resolve_project_key'):raise ValueError('当前项目已改变，请等待同步')
            payload={'project_key':key,'action':data.get('action'),'paths':data.get('paths')}
            if payload['action']=='remove':
                with self.store.connect() as c:row=c.execute('SELECT project_key,media_id FROM resolve_entries WHERE id=?',(-int(data['id']),)).fetchone()
                if not row or row['project_key']!=key:raise ValueError('素材已不在当前项目')
                payload['media_id']=row['media_id']
            cmd=[sys.executable,'--resolve-pool'] if getattr(sys,'frozen',False) else [sys.executable,'-m','frameshelf.pool_cli']
            try:
                result=subprocess.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=30)
                if result.returncode:raise ValueError(result.stderr.decode(errors='replace')[-250:])
                return json.loads(result.stdout.decode().strip().splitlines()[-1])
            finally:self.sync.trigger.set()
        if route in ('locate','source'):
            import subprocess,sys
            ident=int(data['id'])
            with self.store.connect() as c:r=c.execute('SELECT project_key,media_id FROM resolve_entries WHERE id=?',(-ident,)).fetchone()
            if not r or r['project_key']!=self.store.setting('resolve_project_key'):raise ValueError('找不到当前工程中的条目')
            payload={'project_key':r['project_key'],'media_id':r['media_id'],'source':route=='source'}
            if route=='source':
                cmd=[sys.executable,'--resolve-locate'] if getattr(sys,'frozen',False) else [sys.executable,'-m','frameshelf.locate']
                result=subprocess.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=20)
                if result.returncode:raise ValueError(result.stderr.decode(errors='replace')[-250:])
                return json.loads(result.stdout.decode().strip().splitlines()[-1])
            def locate():
                cmd=[sys.executable,'--resolve-locate'] if getattr(sys,'frozen',False) else [sys.executable,'-m','frameshelf.locate']
                try:
                    result=subprocess.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=20)
                    if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace')[-250:])
                    self.progress('达芬奇定位请求已完成')
                except Exception as e:self.progress('定位失败：'+str(e))
            threading.Thread(target=locate,daemon=True).start();return {'ok':True}
        if route=='range':
            import subprocess,sys
            ident=int(data['id'])
            with self.store.connect() as c:r=c.execute('SELECT * FROM resolve_entries WHERE id=?',(-ident,)).fetchone()
            if not r or r['project_key']!=self.store.setting('resolve_project_key'):raise ValueError('工程已切换或素材条目不存在')
            entry=json.loads(r['payload']);action=data.get('action','read')
            if action not in ('read','set','clear','append'):raise ValueError('未知范围操作')
            payload={'project_key':r['project_key'],'media_id':r['media_id'],'action':action,'mark_in':data.get('mark_in'),'mark_out':data.get('mark_out'),'expected':data.get('expected')}
            cmd=[sys.executable,'--resolve-range'] if getattr(sys,'frozen',False) else [sys.executable,'-m','frameshelf.range_bridge']
            result=subprocess.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=20)
            if result.returncode:raise ValueError(result.stderr.decode(errors='replace')[-300:])
            response=json.loads(result.stdout.decode().split('FRAMESHELF_RANGE:')[-1])
            with self.store.connect() as c:
                current=c.execute('SELECT payload FROM resolve_entries WHERE id=?',(-ident,)).fetchone()
                if current:
                    entry=json.loads(current[0]);entry['marks']=response.get('marks',{})
                    c.execute('UPDATE resolve_entries SET payload=? WHERE id=?',(json.dumps(entry,ensure_ascii=False),-ident))
            self.sync.trigger.set();return response
        if route=='asset':
            if self.running and 'ai_tags' in data:raise ValueError('请先停止分析任务再编辑 AI 标签，避免覆盖')
            ident=int(data['id']);fields={k:json.dumps(data[k],ensure_ascii=False) for k in ('ai_tags','user_tags') if k in data}
            fields.update({k:data[k] for k in ('category','favorite') if k in data});fields.update(vector=None,vector_model='')
            self.store.update(ident,**fields);return {'ok':True}
        raise ValueError('未知操作')
