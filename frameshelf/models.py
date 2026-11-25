"""Curated, publisher-verified model catalog and opt-in resumable downloads."""
import json,os,sys,platform,shutil,subprocess,threading,time,hashlib,urllib.request,concurrent.futures,http.client
from pathlib import Path
from .core import local_api,ensure_server,verify_model
from .secure_download import describe_error,verified_context

def entries():return json.loads(Path(__file__).with_name('model_catalog.json').read_text(encoding='utf-8'))
def hardware():
    ram=0
    if os.name=='nt':
        try:
            import ctypes
            class Memory(ctypes.Structure):_fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(k,ctypes.c_ulonglong) for k in ('physical','available','page','availpage','virtual','availvirtual','extra')]
            m=Memory();m.length=ctypes.sizeof(m);ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m));ram=m.physical
        except Exception:pass
    else:
        try:ram=os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES')
        except (ValueError,OSError):pass
    gpu='Apple Silicon 共享内存' if sys.platform=='darwin' and platform.machine()=='arm64' else '独显显存未检测，请结合 GPU 配置手选'
    vram=0
    if os.name=='nt':
        try:
            line=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total','--format=csv,noheader,nounits'],timeout=3,text=True,creationflags=subprocess.CREATE_NO_WINDOW).splitlines()[0];name,mb=line.rsplit(',',1);vram=float(mb)/1024;gpu=f'{name.strip()} · {vram:.0f}GB 显存'
        except Exception:pass
    return {'ram_gb':round(ram/1024**3),'platform':platform.system(),'architecture':platform.machine(),'gpu':gpu,'vram_gb':vram}

def recommend(hw):
    capacity=hw['ram_gb']
    if hw.get('vram_gb'):capacity=min(capacity,hw['vram_gb']*2)
    return 'qwen3vl-'+('2b' if capacity<16 else '4b' if capacity<32 else '8b' if capacity<96 else '32b')

class ModelManager:
    def __init__(self,store,on_status=None):
        self.store=store;self.lock=threading.RLock();self.cancel=threading.Event();self.running=False;self.on_status=on_status;self.last_publish=0.
        self.status={'revision':0,'state':'idle','message':'仅点击下载后联网获取模型，不自动下载','completed':0,'total':0,'phase_completed':0,'phase_total':0,'speed_mbps':0,'eta_seconds':None}
    def status_snapshot(self):
        with self.lock:return dict(self.status)
    def publish(self,force=False):
        with self.lock:
            now=time.monotonic()
            if not force and now-self.last_publish<.35:return
            self.last_publish=now;status=dict(self.status)
        if self.on_status:
            try:self.on_status(status)
            except Exception:pass
    def catalog(self):
        hw=hardware();preferred=recommend(hw)
        try:installed={m['name'] for m in local_api('tags')['models']};runtime=True
        except Exception:installed=set();runtime=False
        cards=[];minimum={2:8,4:16,8:24,32:64};uses={2:'轻量尝试，速度优先，细节识别较弱',4:'日常轻量整理，内存占用较低',8:'日常整理，兼顾中文描述与画面细节',32:'大内存质量档，分析更慢，保留给后台批处理'}
        for e in entries():
            card={k:v for k,v in e.items() if k!='files'};n=e['parameters_b'];card.update(recommended=e['id']==preferred,installed=e['tag'] in installed,selected=self.store.setting('vision_model')==e['tag'],resume_available=(self.store.root/'model-downloads'/e['id']).exists(),minimum_ram_gb=e.get('minimum_ram_gb',minimum.get(n,32)),use=e.get('use',uses.get(n,'本地视觉替代方案')),fits=hw['ram_gb']>=e.get('minimum_ram_gb',minimum.get(n,32)))
            cards.append(card)
        cards.sort(key=lambda c:(not c['recommended'],c['parameters_b']))
        return {'hardware':hw,'recommended':preferred,'models':cards,'runtime_ready':runtime,'disk_free_gb':round(shutil.disk_usage(self.store.root).free/1e9,1),'download':self.status_snapshot(),'note':'推荐是容量规划与已接通方案优先，不是厂商能力排行榜；不同模型识别效果尚未横评。按边剪辑边检索保留内存余量；内存门槛是规划建议，非实测最低要求。只有文件源连通与校验信息通过验证，不承诺所有硬件速度。'}
    def command(self,data):
        action=data.get('action');ident=data.get('id')
        if action=='cancel':
            self.cancel.set()
            with self.lock:self.status.update(revision=self.status.get('revision',0)+1,message='正在暂停，等待当前网络读取结束',cancel_requested=True)
            self.publish(force=True);return {'ok':True}
        model=next((m for m in entries() if m['id']==ident),None)
        if not model:raise ValueError('未知模型')
        if action=='select':
            if 'vision' not in verify_model(model['tag']).get('capabilities',[]):raise ValueError('模型未安装或不支持视觉')
            self.store.set_setting('vision_model',model['tag']);return {'ok':True}
        if action not in ('download','resume'):raise ValueError('未知操作')
        with self.lock:
            if self.running:raise ValueError('已有模型正在下载，请先暂停')
            # Conservative free-space check, without downloading anything yet.
            needed=model['size'] if model.get('ollama_pull') else sum(f['size'] for f in model['files'] if not (self.store.root/'models/blobs'/('sha256-'+f['sha256'])).exists())
            if shutil.disk_usage(self.store.root).free<needed+1024**3:raise ValueError('磁盘空间不足，请预留模型大小及额外 1GB')
            self.cancel.clear();self.running=True;self.status={'revision':self.status.get('revision',0)+1,'state':'downloading','model_id':ident,'message':'准备下载','completed':0,'total':model['size'],'phase_completed':0,'phase_total':0,'speed_mbps':0,'eta_seconds':None,'cancel_requested':False}
        self.publish(force=True)
        threading.Thread(target=self.run_registry if model.get('ollama_pull') else self.run,args=(model,),daemon=True).start();return {'ok':True}
    def check(self):
        if self.cancel.is_set():raise InterruptedError('下载已暂停，断点已保留')
    def run_registry(self,model):
        """Ollama verifies the registry blobs before making the model available."""
        began=time.monotonic();progress={};conn=None;success=False
        try:
            ensure_server();conn=http.client.HTTPConnection('127.0.0.1',int(os.environ.get('FRAMESHELF_OLLAMA_PORT','11435')),timeout=60)
            conn.request('POST','/api/pull',json.dumps({'model':model['tag'],'stream':True}),{'Content-Type':'application/json'})
            response=conn.getresponse()
            if response.status!=200:raise RuntimeError(response.read().decode(errors='replace')[:500])
            for line in response:
                self.check();event=json.loads(line)
                if event.get('error'):raise RuntimeError(event['error'])
                state=event.get('status','');digest=event.get('digest')
                if digest and event.get('total'):progress[digest]=(int(event.get('completed',0)),int(event['total']))
                done=sum(v[0] for v in progress.values());rate=done/max(.1,time.monotonic()-began)
                phase='verifying' if 'verif' in state else ('installing' if 'manifest' in state and done else 'downloading')
                if state=='success':phase='installing';success=True
                with self.lock:self.status.update(revision=self.status.get('revision',0)+1,state=phase,message={'downloading':'正在下载模型','verifying':'正在校验模型文件','installing':'正在注册模型'}[phase],completed=done,total=model['size'],phase_completed=0,phase_total=0,speed_mbps=round(rate/1e6,2))
                self.publish()
            self.check()
            if not success:raise RuntimeError('下载连接已中断，请继续下载')
            installed=next((x for x in local_api('tags').get('models',[]) if x.get('name')==model['tag']),None)
            allowed={model.get('manifest_sha256'),model.get('local_manifest_sha256')}
            if not installed or installed.get('digest') not in allowed:raise ValueError('模型版本校验不符，请更新软件后重试')
            if 'vision' not in verify_model(model['tag']).get('capabilities',[]):raise ValueError('模型已下载但未识别到视觉能力')
            with self.lock:self.status.update(revision=self.status.get('revision',0)+1,state='ready',message='安装完成，请选择此模型后再使用',completed=model['size'],total=model['size'])
            self.publish(force=True)
        except InterruptedError as error:
            with self.lock:self.status.update(revision=self.status.get('revision',0)+1,state='paused',message=str(error))
            self.publish(force=True)
        except Exception as error:
            with self.lock:self.status.update(revision=self.status.get('revision',0)+1,state='error',message='下载未完成：'+describe_error(error)[:220])
            self.publish(force=True)
        finally:
            if conn:conn.close()
            self.running=False
    def run(self,model):
        began=time.monotonic();transferred=0;completed=0;last_file='';inflight={}
        stage=self.store.root/'model-downloads'/model['id']
        def update(state='downloading',message=None,phase_completed=0,phase_total=0,force=False):
            elapsed=max(.1,time.monotonic()-began);rate=transferred/elapsed;current=min(model['size'],completed+sum(inflight.values()))
            with self.lock:self.status.update(revision=self.status.get('revision',0)+1,state=state,message=message or ('正在下载 '+last_file),completed=current,total=model['size'],phase_completed=phase_completed,phase_total=phase_total,speed_mbps=round(rate/1e6,2),eta_seconds=max(0,round((model['size']-current)/rate)) if rate and state=='downloading' else None)
            self.publish(force=force)
        try:
            stage.mkdir(parents=True,exist_ok=True)
            mapping={}
            for file in model['files']:
                self.check();last_file=file['name'];target=self.store.root/'models/blobs'/('sha256-'+file['sha256']);target.parent.mkdir(parents=True,exist_ok=True)
                part=stage/(file['name']+'.part');checkpoint=stage/(file['name']+'.json');chunk=8*1024*1024
                if target.exists():part_for_hash=target
                else:
                    done=set(json.loads(checkpoint.read_text()) if checkpoint.exists() and part.exists() else [])
                    done={i for i in done if isinstance(i,int) and 0<=i<(file['size']+chunk-1)//chunk}
                    completed+=sum(min(chunk,file['size']-i*chunk) for i in done)
                    with part.open('a+b') as out:out.truncate(file['size'])
                    filelock=threading.Lock()
                    update('downloading','正在下载 '+last_file,force=True)
                    def fetch(i):
                        nonlocal completed,transferred
                        if i in done:return
                        a=i*chunk;b=min(file['size']-1,a+chunk-1)
                        for attempt in range(6):
                            self.check();url=file['sources'][attempt%len(file['sources'])]
                            try:
                                req=urllib.request.Request(url,headers={'Range':f'bytes={a}-{b}','Accept-Encoding':'identity'})
                                with urllib.request.urlopen(req,timeout=20,context=verified_context()) as response:
                                    if response.status!=206 or response.headers.get('Content-Range')!=f'bytes {a}-{b}/{file["size"]}':raise ValueError('下载源未正确响应分段范围')
                                    blocks=[];received=0
                                    while received<b-a+1:
                                        self.check();read=getattr(response,'read1',response.read);block=read(min(256*1024,b-a+1-received))
                                        if not block:break
                                        received+=len(block);blocks.append(block)
                                        with filelock:
                                            inflight[i]=received;transferred+=len(block);update()
                                    data=b''.join(blocks)
                                self.check()
                                if len(data)!=b-a+1:raise ValueError('分段数据长度错误')
                                with filelock:
                                    with part.open('r+b') as out:out.seek(a);out.write(data)
                                    done.add(i);tmp=checkpoint.with_suffix('.tmp');tmp.write_text(json.dumps(sorted(done)),encoding='utf-8');tmp.replace(checkpoint)
                                    inflight.pop(i,None);completed+=len(data);update()
                                return
                            except InterruptedError:
                                with filelock:inflight.pop(i,None)
                                raise
                            except Exception:
                                with filelock:inflight.pop(i,None);update('downloading','下载连接较慢，正在重试或切换下载源',force=True)
                                if attempt==5:raise
                        raise RuntimeError('下载源暂不可用')
                    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(fetch,range((file['size']+chunk-1)//chunk)))
                    part_for_hash=part
                update('verifying','正在校验 '+file['name'],0,file['size'],True);h=hashlib.sha256();verified=0
                with part_for_hash.open('rb') as source:
                    for buf in iter(lambda:source.read(4*1024*1024),b''):
                        self.check();h.update(buf);verified+=len(buf);update('verifying','正在校验 '+file['name'],verified,file['size'])
                update('verifying','校验完成 '+file['name'],verified,file['size'],True)
                if h.hexdigest()!=file['sha256']:
                    if part_for_hash==part:part.unlink(missing_ok=True);checkpoint.unlink(missing_ok=True)
                    raise ValueError('SHA-256 校验失败，未安装；请重试')
                if part_for_hash==part:part.replace(target);checkpoint.unlink(missing_ok=True)
                else:completed+=file['size']
                mapping[file['name']]='sha256:'+file['sha256']
            self.check();update('installing','文件校验通过，正在注册本机模型',force=True);ensure_server()
            result=local_api('create',{'model':model['tag'],'files':mapping,'stream':False},timeout=180)
            if result.get('status')!='success':raise ValueError('模型注册失败：'+str(result))
            if 'vision' not in verify_model(model['tag']).get('capabilities',[]):raise ValueError('模型已导入但未识别到视觉能力')
            update('ready','安装完成，请选择此模型后再使用',force=True)
            try:stage.rmdir()
            except OSError:pass
        except InterruptedError as e:update('paused',str(e),force=True)
        except Exception as e:update('error','下载未完成：'+describe_error(e)[:220],force=True)
        finally:self.running=False
