"""Versioned loopback search API shared by desktop, overlay and future plugins."""
from __future__ import annotations
import base64, concurrent.futures, hmac, io, json, os, secrets, threading, time
from PIL import Image
from pathlib import Path
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from .preview import Previews, Skims
from .atlas import AtlasCache
from .indexed_preview import warm_decoder,shutdown_decoder
from .core import Store, search, ensure_server, local_api, verify_model
from .sync import ResolveSync
from .management import Management
from .background import Activity
from .moments import hits as moment_hits
from .models import ModelManager
API_VERSION=1

def serialize(row,cache_root=None):
    meta=json.loads(row['meta']); probe=meta.get('ffprobe',{}); duration=float(probe.get('format',{}).get('duration',0) or 0)
    exif=meta.get('exiftool',{});video=next((x for x in probe.get('streams',[]) if x.get('codec_type')=='video'),{});size=meta.get('image_size',[video.get('width','未知'),video.get('height','未知')])
    facts={'分辨率':str(size[0])+' × '+str(size[1]),'编码':video.get('codec_name','未知'),'帧率':video.get('avg_frame_rate','未知') if row.get('kind')=='video' else '—','设备':exif.get('Model','未知'),'拍摄时间':exif.get('DateTimeOriginal') or exif.get('CreateDate') or probe.get('format',{}).get('tags',{}).get('creation_time','未知'),'GPS':str(exif.get('GPSLatitude','未知'))+', '+str(exif.get('GPSLongitude','未知'))}
    try:fps=float(Fraction(str(video.get('avg_frame_rate') or row.get('_fps') or '0')))
    except (ValueError,ZeroDivisionError):fps=0
    try:frame_count=int(row.get('_frames') or video.get('nb_frames') or 0)
    except (ValueError,TypeError):frame_count=0
    thumb=None
    if row['thumb']:
        p=Path(row['thumb'])
        if p.is_file() and p.stat().st_size<300000: thumb=base64.b64encode(p.read_bytes()).decode()
    if cache_root is not None and row.get('_moment_hits'):
        target=row['_moment_hits'][0]['seconds']
        for frame in json.loads(row.get('frames','[]')):
            try:
                if abs(float(frame['time'])-target)>0.001:continue
                path=Path(frame['path']).resolve()
                if not path.is_relative_to(Path(cache_root).resolve()) or not path.is_file() or path.stat().st_size>4*1024*1024:continue
                with Image.open(path) as image:
                    image=image.convert('RGB');image.thumbnail((480,270));buffer=io.BytesIO();image.save(buffer,format='JPEG',quality=80);thumb=base64.b64encode(buffer.getvalue()).decode()
                break
            except (OSError,KeyError,TypeError,ValueError):continue
    return {'id':row.get('_entry_id',row['id']),'asset_id':row.get('_asset_id',row['id']),'name':row.get('_name',Path(row['path']).name),'bin':row.get('_bin',''),'source_type':row.get('_type',''),'facts':facts,'match_moments':row.get('_moment_hits',[]),'usage_known':row.get('_usage_known',False),'usage_count':row.get('_usage_count'),'marks':row.get('_marks',{}),'fps':fps,'frame_count':frame_count,'software_preview':video.get('codec_name')=='h264' and video.get('pix_fmt','') not in ('yuv420p','nv12','yuvj420p'),'meta':row['meta'],'description':row['description'],'audio_status':row.get('audio_status','pending'),'audio_summary':row.get('audio_summary',''),'audio_description':json.loads(row.get('audio_description') or '[]'),'ai_tags':json.loads(row['ai_tags']),'user_tags':json.loads(row['user_tags']),'category':row['category'],'file_url':Path(row['path']).as_uri() if row['path'] else '','path':row['path'],'kind':row['kind'],'duration':duration,'tags':list(dict.fromkeys(json.loads(row['user_tags'])+json.loads(row['ai_tags']))),'favorite':bool(row['favorite']),'thumbnail':thumb,'available':bool(row['path']) and Path(row['path']).is_file(),'ai_status':row['ai_status']}

class SearchAPI:
    def __init__(self,store):
        self.store=store;self.sync=ResolveSync(store);self.models=ModelManager(store);self.previews=Previews(store);self.skims=Skims(self.previews);self.atlases=AtlasCache(self.previews);self.activity=Activity(self.sync);self.management=Management(store,self.sync,self.atlases,self.activity)
        self.jobs={};self.lock=threading.Lock();self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1);self.lexical_pool=concurrent.futures.ThreadPoolExecutor(max_workers=2)
    def query(self,data):
        rows=[dict(r,_asset_id=r['id'],id=r['_entry_id']) for r in self.sync.rows()] if data.get('scope','resolve')=='resolve' else self.store.rows(); kind=data.get('kind','all'); query=str(data.get('query',''))[:1500]
        # Source membership remains complete; the browsing grid contains visual, accessible media only.
        rows=[r for r in rows if r.get('kind') in ('video','image')]
        if not data.get('include_unavailable'):rows=[r for r in rows if Path(r['path']).is_file() and r.get('status')!='error']
        if kind in ('image','video'): rows=[r for r in rows if r['kind']==kind]
        usage=data.get('usage','all')
        if usage not in ('all','used','unused'):raise ValueError('未知使用状态')
        if usage=='used':rows=[r for r in rows if r.get('_usage_count',0) is not None and r.get('_usage_count',0)>0]
        if usage=='unused':rows=[r for r in rows if r.get('_usage_known') and r.get('_usage_count')==0]
        if data.get('favorite'): rows=[r for r in rows if r['favorite']]
        semantic=bool(data.get('semantic'))
        try:
            if semantic and query.strip():ensure_server()
            result,mode=search(rows,query,self.store.setting('embedding_model') if semantic else '',self.store.setting('vision_model') if semantic else '')
        except Exception as e:
            result,mode=search(rows,query); mode='AI 暂不可用，已切换关键词'
        result=[dict(r,_moment_hits=moment_hits(r,query)) for r in result]
        sort=data.get('sort','relevance')
        if sort=='name':result.sort(key=lambda r:r.get('_name',Path(r['path']).name).lower())
        if sort=='duration':result.sort(key=lambda r:float(json.loads(r['meta']).get('ffprobe',{}).get('format',{}).get('duration',0) or 0),reverse=True)
        if sort=='date':result.sort(key=lambda r:str(json.loads(r['meta']).get('exiftool',{}).get('DateTimeOriginal','')),reverse=True)
        offset=max(0,int(data.get('offset',0)));limit=min(100,max(1,int(data.get('limit',60))))
        return {'api_version':API_VERSION,'assets':[serialize(r,self.store.root/'cache') for r in result[offset:offset+limit]],'total':len(result),'offset':offset,'limit':limit,'mode':mode}
    def submit(self,data):
        with self.lock:
            # Bound queue and expire old futures; current execution stays local.
            for k,(t,f) in list(self.jobs.items()):
                if time.monotonic()-t>600 and f.done():del self.jobs[k]
            if sum(not f.done() for _,f in self.jobs.values())>=4:raise ValueError('搜索正在进行，请稍候')
            ident=secrets.token_hex(12);self.jobs[ident]=(time.monotonic(),(self.pool if data.get('semantic') else self.lexical_pool).submit(self.query,data));return ident

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,store,port=47651):
        self.api=SearchAPI(store);self.token=secrets.token_urlsafe(32);super().__init__(('127.0.0.1',port),Handler)

    def server_close(self):
        if self.api.management.warmup:self.api.management.warmup.close()
        if self.api.management.pipeline:self.api.management.pipeline.cancelled.set()
        self.api.skims.close();self.api.atlases.close();shutdown_decoder()
        super().server_close()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_json(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers()
        try:self.wfile.write(raw)
        except (BrokenPipeError,ConnectionResetError):pass
    def authorized(self):
        # No browser origins, no proxy/redirect, no arbitrary file or mutation endpoint.
        origin=self.headers.get('Origin')
        if origin or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+self.server.token):
            self.send_json(403,{'error':'forbidden'});return False
        return True
    def do_GET(self):
        if not self.authorized():return
        path=urlparse(self.path).path
        if path.startswith('/v1/entry/'):
            try:
                ident=int(path.rsplit('/',1)[-1]);row=next((r for r in self.server.api.sync.rows() if r['_entry_id']==ident),None)
                return self.send_json(200,serialize(row)) if row else self.send_json(404,{'error':'素材已移出当前工程'})
            except ValueError:return self.send_json(400,{'error':'无效条目'})
        if path.startswith('/v1/preview/'):
            key=path.rsplit('/',1)[-1]
            session=self.server.api.previews.sessions.get(key)
            if not session:return self.send_json(404,{'error':'预览已结束'})
            frame,position,index,error=session.frame()
            return self.send_json(200,{'jpeg':base64.b64encode(frame).decode() if frame else None,'position':position,'index':index,'error':error})
        if path=='/v1/state':
            state=self.server.api.management.state();state['download']=dict(self.server.api.models.status);return self.send_json(200,state)
        if path=='/v1/model-catalog':return self.send_json(200,self.server.api.models.catalog())
        if path=='/v1/models':
            try:
                ensure_server();models=[];vision=[];embedding=[]
                for entry in local_api('tags')['models']:
                    name=entry['name']
                    if 'cloud' in name.lower():continue
                    info=verify_model(name);models.append(name)
                    if 'vision' in info.get('capabilities',[]):vision.append(name)
                    if 'embedding' in info.get('capabilities',[]):embedding.append(name)
                return self.send_json(200,{'models':models,'vision_models':vision,'embedding_models':embedding,'selected':self.server.api.store.setting('vision_model'),'selected_embedding':self.server.api.store.setting('embedding_model')})
            except Exception as e:return self.send_json(503,{'error':'本地模型服务暂不可用：'+str(e)[:200]})
        if path=='/v1/health':return self.send_json(200,{'api_version':1,'status':'ready'})
        if path.startswith('/v1/jobs/'):
            ident=path.rsplit('/',1)[-1]
            with self.server.api.lock:job=self.server.api.jobs.get(ident)
            if not job:return self.send_json(404,{'error':'unknown job'})
            future=job[1]
            if future.cancelled():return self.send_json(200,{'status':'cancelled'})
            if not future.done():return self.send_json(200,{'status':'pending'})
            try:return self.send_json(200,{'status':'done','result':future.result()})
            except Exception as e:return self.send_json(500,{'error':str(e)[:300]})
        self.send_json(404,{'error':'not found'})
    def do_DELETE(self):
        if not self.authorized():return
        if self.path.startswith('/v1/preview/'):
            self.server.api.previews.stop(self.path.rsplit('/',1)[-1]);return self.send_json(200,{'ok':True})
        if not self.path.startswith('/v1/jobs/'):return self.send_json(404,{'error':'not found'})
        with self.server.api.lock:job=self.server.api.jobs.get(self.path.rsplit('/',1)[-1])
        if not job:return self.send_json(404,{'error':'unknown job'})
        self.send_json(200,{'cancelled':job[1].cancel(),'note':'Queued searches can be cancelled; active local inference finishes without publishing into the hidden panel.'})
    def do_POST(self):
        if not self.authorized():return
        if self.path not in ('/v1/search','/v1/manage/sync','/v1/manage/task','/v1/manage/settings','/v1/manage/asset','/v1/manage/folder','/v1/manage/locate','/v1/manage/source','/v1/manage/pool','/v1/manage/model','/v1/manage/range','/v1/manage/warmup','/v1/activity','/v1/preview','/v1/skim','/v1/atlas','/v1/atlas/release'):return self.send_json(404,{'error':'not found'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if n<1 or n>(65536 if self.path=='/v1/manage/pool' else 8192):raise ValueError('请求过大或为空')
            data=json.loads(self.rfile.read(n))
            if not isinstance(data,dict):raise ValueError('需要 JSON 对象')
            if self.path=='/v1/activity':
                self.server.api.activity.update(data);return self.send_json(200,{'ok':True})
            if self.path=='/v1/atlas/release':return self.send_json(200,{'released':self.server.api.atlases.release(data.get('generation',0))})
            if self.path=='/v1/atlas':return self.send_json(200,self.server.api.atlases.request(data['id'],data.get('after',0),data.get('generation',0),data.get('seconds')))
            if self.path=='/v1/skim':return self.send_json(200,self.server.api.skims.request(data['id'],data.get('seconds',0)))
            if self.path=='/v1/preview':return self.send_json(200,self.server.api.previews.start(data['id'],data.get('seconds',0),data.get('previous'),data.get('client'),data.get('generation',0),data.get('once',False)))
            if self.path=='/v1/manage/model':return self.send_json(200,self.server.api.models.command(data))
            if self.path.startswith('/v1/manage/'):
                return self.send_json(200,self.server.api.management.command(self.path.rsplit('/',1)[-1],data))
            self.send_json(202,{'job_id':self.server.api.submit(data)})
        except (ValueError,TypeError,KeyError,RuntimeError) as e:self.send_json(400,{'error':str(e)[:300]})
        except Exception as e:self.send_json(503,{'error':'本机服务暂不可用：'+str(e)[:200]})

def main():
    store=Store()
    try:server=Server(store)
    except OSError:return # Another backend already owns the local port; never stop it.
    warm_decoder() # Load codec libraries before the first hover, without opening any media.
    path=store.root/'assistant-service.json'
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump({'api_version':1,'port':server.server_port,'token':server.token,'pid':os.getpid()},f)
    os.chmod(path,0o600)
    server.api.sync.start()
    def background():
        while not server.api.sync.stop.wait(3):
            server.api.management.tick()
            with server.api.previews.lock:server.api.previews.cleanup()
    threading.Thread(target=background,daemon=True).start()
    try:server.serve_forever()
    finally:
        server.api.sync.stop.set();server.api.skims.close();server.server_close()
        try:
            if json.loads(path.read_text())['pid']==os.getpid():path.unlink()
        except (OSError,ValueError):pass
if __name__=='__main__':main()
