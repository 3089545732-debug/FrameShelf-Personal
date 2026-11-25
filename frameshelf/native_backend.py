"""JSON-lines subprocess bridge for the native Mac shell. Never serves a network port."""
import hashlib
import sys,json,threading,time,base64,os,uuid,re
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from collections import deque
from pathlib import Path
from html.parser import HTMLParser
from .core import Store,Pipeline,Cancelled,task_requests,search,ensure_server,extract,ANALYSIS_PROFILES,describe_known_entities
from .library import LocalLibrary
from .models import ModelManager
from .fast_search import ContentIndex
from .metadata import metadata_html
from .semantic_search import SemanticIndex,is_sentence,install_bundled_model
from .people_reference import PeopleReferences
from .product_reference import ProjectReferences,TeamProductReferences
from .project_context import normalize,products,clean_products,product_label
from .description_summary import clean_description,summarize_frames
from .scene_search import safe_visual_frame,tablet_only_text,ambiguous_closed_computer
from .moments import hits as moment_hits
from .project_search import project_request
from fractions import Fraction

class MetadataParser(HTMLParser):
 def __init__(self):super().__init__();self.groups=[];self.capture=None;self.parts=[];self.cells=[]
 def handle_starttag(self,tag,attrs):
  if tag in ('h4','td'):self.capture=tag;self.parts=[]
  if tag=='tr':self.cells=[]
 def handle_data(self,data):
  if self.capture:self.parts.append(data)
 def handle_endtag(self,tag):
  if tag=='h4':self.groups.append(dict(name=''.join(self.parts),rows=[]));self.capture=None
  if tag=='td':self.cells.append(''.join(self.parts));self.capture=None
  if tag=='tr' and len(self.cells)==2:self.groups[-1]['rows'].append(dict(name=self.cells[0],value=self.cells[1]))

class Backend:
 def __init__(self,data=None):
  install_bundled_model();self.store=Store(data);self.library=LocalLibrary(self.store);self.people=PeopleReferences(self.store);self.team_products=TeamProductReferences(self.store);self.project_references=ProjectReferences(self.store);self.output=threading.Lock();self.manager=ModelManager(self.store,on_status=lambda status:self.emit('model_status',status=status));self.lock=threading.RLock();self.assets_lock=threading.RLock();self.check_lock=threading.Lock();self.network_checks={};self.task=None;self.task_kind=None;self.pending_roots=deque();self.pipeline=None;self.catalog={};self.generation=0;self.preview=None;self.preview_key=None;self.stopping=threading.Event();self.undo=None;self.index=None;self.search_job=None;self.search_generation=None;self.semantic=SemanticIndex(self.store,self.library,start_paused=True);self.semantic.wake();self.skimmer=None
  self.batch_estimator=None;self.pending_ai=deque();self.active_paths=set();self.queued_paths=set();self.audio_queued_paths=set();self.accepting_queue=False
  self.pending_files=deque()
  self.playback_lock=threading.Lock();self.playback_ticket=''
  if not self.store.setting('analysis_profile'):self.store.set_setting('analysis_profile','timeline3')
  self.recover_interrupted()
 def recover_interrupted(self):
  try:
   state=json.loads((self.store.root/'native-task-state.json').read_text())
   pid=int(state.get('pid',0))
   if state.get('busy') and pid>0 and pid!=os.getpid():
    if os.name=='nt':
     from .windows_process import belongs_to_install
     if belongs_to_install(pid):return
    else:
     try:os.kill(pid,0);return
     except ProcessLookupError:pass
     except (PermissionError,OSError):return
  except (OSError,ValueError,TypeError):pass
  with self.store.connect() as c:
   c.execute("UPDATE assets SET ai_status='pending' WHERE ai_status IN ('queued','analyzing','waiting')")
   c.execute("UPDATE assets SET audio_status='pending' WHERE audio_status IN ('queued','analyzing','waiting')")
 def emit(self,event,**data):
  if event=='task':
   is_paused=bool(data.get('state')=='running' and self.pipeline and self.pipeline.paused.is_set())
   data['paused']=is_paused
   state=dict(pid=os.getpid(),busy=data.get('state')=='running',paused=is_paused,downloading=self.manager.running,updated=time.time())
   try:(self.store.root/'native-task-state.json').write_text(json.dumps(state))
   except OSError:pass
  with self.output:
   try:print(json.dumps(dict(event=event,**data),ensure_ascii=False),flush=True)
   except (BrokenPipeError,OSError):self.stopping.set()
 def serialize_rows(self,rows):
  result=[];people_names=[p['name'] for p in self.people.summary()]
  for r in rows:
   meta=json.loads(r['meta'] or '{}');fmt=meta.get('ffprobe',{}).get('format',{});description=r['description']
   stream=next((v for v in meta.get('ffprobe',{}).get('streams',[]) if v.get('codec_type')=='video'),{});exif=meta.get('exiftool',{})
   dims=meta.get('image_size') or [stream.get('width') or exif.get('ImageWidth') or 0,stream.get('height') or exif.get('ImageHeight') or 0]
   try:width,height=int(dims[0] or 0),int(dims[1] or 0)
   except (ValueError,TypeError,IndexError):width=height=0
   if not meta.get('image_size'):
    rotation=next((d.get('rotation') for d in stream.get('side_data_list',[]) if d.get('rotation') is not None),stream.get('tags',{}).get('rotate',0))
    try:
     if abs(int(float(rotation)))%180==90:width,height=height,width
    except (ValueError,TypeError):pass
   streams=meta.get('ffprobe',{}).get('streams',[]);audio_state=('有音频' if any(v.get('codec_type')=='audio' for v in streams) else '无音频') if streams and r['kind']=='video' else '未知'
   camera=str(exif.get('Model') or stream.get('tags',{}).get('com.apple.quicktime.model') or '')
   modified=float(r.get('mtime') or 0)/1_000_000_000
   try:fps=float(Fraction(str(stream.get('avg_frame_rate') or '0')))
   except (ValueError,ZeroDivisionError):fps=0
   codec=str(stream.get('codec_name') or '').upper();transfer=str(stream.get('color_transfer') or '').lower()
   def readable(frame):
    text=str(frame.get('text',''));tags=frame.get('tags',[]);tags=tags if isinstance(tags,list) else []
    matched=[name for name in people_names if '疑似'+name in tags or name in tags]
    confirmed=[name for name in matched if name in tags]
    if matched:text=re.sub(r'；参考人物疑似：[^；]*（待核对）','',text)
    return clean_description(describe_known_entities(text,matched,'',False,confirmed))
   ai_tags=json.loads(r['ai_tags'] or '[]')
   try:
    frames=json.loads(description or '[]')
    safe_frames=[safe_visual_frame(f) for f in frames if isinstance(f,dict)]
    summary_frames=[dict(f,text=readable(f)) for f in safe_frames]
    description=summarize_frames(summary_frames) or clean_description(r.get('ai_summary') or '')
    supported={p.get('name') for f in safe_frames for p in f.get('products',[]) if isinstance(p,dict)}
    uncertain={p.get('name') for f in frames if isinstance(f,dict) and (tablet_only_text(f.get('text','')) or ambiguous_closed_computer(f)) for p in f.get('products',[]) if isinstance(p,dict)}-supported
    ai_tags=[t for t in ai_tags if t not in uncertain]
   except (ValueError,TypeError,KeyError):pass
   result.append(dict(id=r['id'],path=r['path'],name=Path(r['path']).name,kind=r['kind'],thumb=r['thumb'] or '',duration=float(fmt.get('duration',0) or 0),size=r['size'],aiTags=ai_tags,userTags=json.loads(r['user_tags']),description=description,status=r['status'],aiStatus=r['ai_status'],favorite=bool(r['favorite']),category=r['category'],context=normalize(r.get('project_context','')),metadata=[],error=r['error'] or r['ai_error'],analysisOverride=r.get('analysis_override') or '',analyzedProfile=r.get('ai_profile') or '',width=width,height=height,fps=fps,codec=codec,format=Path(r['path']).suffix.lower().lstrip('.').upper(),colorTransfer=transfer,audioState=audio_state,audioStatus=r.get('audio_status','pending'),audioSummary=r.get('audio_summary',''),audioError=r.get('audio_error',''),camera=camera,modifiedAt=modified))
  return result
 def rows(self):return self.serialize_rows(self.library.rows())
 def selected_model(self):
  return self.store.setting('vision_model') if self.store.setting('vision_model_confirmed')=='1' else ''
 def snapshot(self):
  with self.assets_lock:self.emit('snapshot',assets=self.rows(),roots=self.library.roots(),model=self.selected_model(),profile=self.store.setting('analysis_profile','quick'),reference=self.store.setting('team_reference'),people=self.people.summary(),teamProducts=self.team_products.summary(),catalog=self.catalog,download=self.manager.status_snapshot(),canUndo=self.undo is not None)
 def project_context(self,data,old=None):
  value=normalize(data.get('context',{}));previous=normalize(old or {})
  if 'products' in data:
   items=data.get('products')
   if not isinstance(items,list) or len(items)>12:raise ValueError('最多添加 12 个产品')
   old_products=products(previous)
   result=[]
   for item in items:
    if not isinstance(item,dict):raise ValueError('产品资料格式不正确')
    cleaned=clean_products([item]);paths=item.get('paths') or []
    if not isinstance(paths,list) or len(paths)>4:raise ValueError('每个产品最多选择 4 张参考图')
    if not cleaned:
     if paths:raise ValueError('请先填写产品名称')
     continue
    product=cleaned[0];ref=product.get('reference_id','');old_refs=[p for p in old_products if ref and p.get('reference_id')==ref]
    prior=next((p for p in old_refs if p.get('image_ids',[])==product.get('image_ids',[])),None)
    if prior is None and len(old_refs)==1:prior=old_refs[0]
    if prior is None:product.pop('reference_id',None);product.pop('image_ids',None)
    elif item.get('clear_reference'):product.pop('reference_id',None);product.pop('image_ids',None)
    else:
     previous_ids=prior.get('image_ids',[])
     if previous_ids:product['image_ids']=previous_ids
    if paths:
     ref=uuid.uuid4().hex;self.project_references.add(ref,paths);product['reference_id']=ref;product.pop('image_ids',None)
    result.append(product)
   value.pop('reference_id',None)
   if result:
    value['product_catalog']=json.dumps(result,ensure_ascii=False,separators=(',',':'))
    value['product_model']='、'.join(product_label(p) for p in result)[:160]
   else:value.pop('product_catalog',None);value.pop('product_model',None)
   return value
  paths=data.get('product_paths') or []
  if not isinstance(paths,list) or len(paths)>4:raise ValueError('一次最多选择 4 张参考物品参考图')
  ref=previous.get('reference_id','') if previous.get('product_model')==value.get('product_model') and not data.get('clear_product_reference') else ''
  if paths:
   if not value.get('product_model'):raise ValueError('请先填写参考物品型号')
   # Replacing images for one directory must not change another directory
   # that happened to share the original import's project reference.
   ref=uuid.uuid4().hex
   self.project_references.add(ref,paths)
  if ref:value['reference_id']=ref
  return value
 def asset_updates(self,paths=None,ids=None,wake_semantic=True):
  if not paths and not ids:return []
  field,values=('path',list(paths)) if paths else ('id',list(ids))
  with self.assets_lock:
   with self.store.connect() as c:
    rows=[dict(r) for r in c.execute('SELECT * FROM assets WHERE '+field+' IN ('+','.join('?' for _ in values)+')',values)]
   if rows:self.emit('assets_delta',assets=self.serialize_rows(rows))
   self.index=None
   if wake_semantic:self.semantic.wake()
   return rows
 def reference_groups(self,row):
  groups=[]
  def photos(manager,entry,wanted=None):
   ident=entry.get('id','')
   if not re.fullmatch(r'[0-9a-f]{32}',ident):return []
   result=[]
   for digest in entry.get('images',[]):
    if not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest) or (wanted and digest not in wanted):continue
    path=manager.directory/ident/(digest+'.jpg')
    if path.is_file():result.append(dict(id=ident+'-'+digest,path=str(path)))
   return result
  entries=self.project_references.list()
  for index,product in enumerate(products(row.get('project_context',''))):
   wanted=set(product.get('image_ids',[]));reference=product.get('reference_id','')
   images=[photo for entry in entries if reference and entry.get('name')==reference for photo in photos(self.project_references,entry,wanted)][:4]
   if images:groups.append(dict(id='project-'+str(index)+'-'+reference,name='参考物品 · '+product_label(product),photos=images))
  for label,manager in (('人物参考',self.people),('物品参考',self.team_products)):
   for entry in manager.list():
    images=photos(manager,entry)
    if images:groups.append(dict(id=label+'-'+entry['id'],name=label+' · '+entry['name'],photos=images))
  return groups
 def models(self):
  ensure_server();self.catalog=self.manager.catalog();self.snapshot()
 def queue_analysis(self,paths,include_audio=False):
  paths=list(paths)
  if not paths:return
  with self.store.connect() as c:
   marks=','.join('?' for _ in paths)
   c.execute("INSERT INTO analysis_failure_history(asset_id,message,recorded_at) SELECT id,ai_error,? FROM assets WHERE path IN ("+marks+") AND ai_status='error' AND ai_error!=''",[time.time(),*paths])
   c.execute("UPDATE assets SET ai_status='queued',ai_error='' WHERE path IN ("+marks+") AND ai_status NOT IN ('ready','analyzing','waiting')",paths)
   if include_audio:
    c.execute("INSERT INTO analysis_failure_history(asset_id,message,recorded_at) SELECT id,'声音：'||audio_error,? FROM assets WHERE path IN ("+marks+") AND audio_status='error' AND audio_error!=''",[time.time(),*paths])
    c.execute("UPDATE assets SET audio_status='queued',audio_error='' WHERE path IN ("+marks+") AND kind='video' AND audio_status NOT IN ('ready','none')",paths)
  self.asset_updates(paths=paths,wake_semantic=False)
 def clear_inflight(self,paths):
  paths=list(paths)
  if not paths:return
  with self.store.connect() as c:
   marks=','.join('?' for _ in paths)
   c.execute("UPDATE assets SET ai_status='pending' WHERE path IN ("+marks+") AND ai_status IN ('queued','analyzing','waiting')",paths)
   c.execute("UPDATE assets SET audio_status='pending' WHERE path IN ("+marks+") AND audio_status IN ('queued','analyzing','waiting')",paths)
  self.asset_updates(paths=paths,wake_semantic=False)
 def begin(self,data):
  with self.lock:
   kind=data['op']
   if kind=='precise' and not self.selected_model():raise ValueError('请先选择要使用的本地模型')
   if kind=='analyze' and not self.selected_model():
    selected=set(data.get('paths',[]));rows=[r for r in self.library.rows() if r['path'] in selected]
    if data.get('force') or not data.get('include_audio') or any(r['ai_status']!='ready' for r in rows):raise ValueError('请先选择要使用的视觉模型')
   if self.task and self.task.is_alive():
    if kind=='scan':
     for root in data.get('roots',[]):
      if root not in self.pending_roots:self.pending_roots.append(root)
     self.emit('log',message='新目录已加入导入队列');return
    if kind=='analyze' and self.task_kind=='analyze' and self.accepting_queue:
     include_audio=bool(data.get('include_audio',False));requested=set(data.get('paths',[]));eligible={}
     for row in self.library.rows():
      if row['path'] not in requested:continue
      visual_extra=row['path'] not in self.queued_paths and row['ai_status'] not in ('ready','queued','analyzing','waiting')
      audio_extra=include_audio and row['path'] not in self.audio_queued_paths and row['kind']=='video' and row.get('audio_status') not in ('ready','none','queued','analyzing','waiting')
      if visual_extra or audio_extra:eligible[row['path']]=row
     paths=set(eligible)
     if paths:
      self.pending_ai.append((paths,include_audio));self.queued_paths.update(paths)
      if include_audio:self.audio_queued_paths.update(paths)
      self.queue_analysis(paths,include_audio)
      self.emit('log',message=f'已加入 {len(paths)} 项，当前素材完成后继续分析')
     else:self.emit('log',message='所选素材已在队列中或已完成')
     return
    raise ValueError('请先停止当前任务')
   self.pipeline=Pipeline(self.store);pipeline=self.pipeline;self.generation+=1;generation=self.generation
   if kind=='analyze' and data.get('paused'):pipeline.paused.set()
   self.task_kind=kind
   self.accepting_queue=(kind=='analyze');self.pending_ai.clear();self.active_paths=set(data.get('paths',[])) if kind=='analyze' else set();self.queued_paths=set(self.active_paths);self.audio_queued_paths=set(self.active_paths) if data.get('include_audio') else set()
   if kind=='scan':
    if 'roots' not in data:
     with self.store.connect() as c:individual=[r[0] for r in c.execute('SELECT path FROM personal_files')]
     if individual:
      existing=self.library.add_files(individual)
      if existing:self.pending_files.append(existing)
      for path in set(individual)-set(existing):
       with self.store.connect() as c:c.execute("UPDATE assets SET status='error',error='找不到原文件，请检查文件位置或重新连接素材盘' WHERE path=?",(path,))
    for root in data['roots'] if 'roots' in data else [r['path'] for r in self.library.roots()]:
     if root not in self.pending_roots:self.pending_roots.append(root)
   self.emit('task',state='running',kind=kind,message='已暂停，点击继续' if pipeline.paused.is_set() else '正在准备',completed=0,total=0,active=None)
   def execute():
    scheduled=set();terminal={}
    def finish(**data):terminal.update(data)
    try:
     outcome=None
     with task_requests(pipeline):
      if kind=='precise':
       rows=self.library.rows();query=data.get('query','');self.emit('task',state='running',kind=kind,message='正在比较画面描述',completed=0,total=0)
       model=self.selected_model()
       if not model:raise ValueError('请先选择要使用的本地模型')
       try:found,mode=search(rows,query,'',model)
       except Cancelled:raise
       except Exception as error:found=ContentIndex(rows).search(query);mode='AI 暂不可用，已使用本地搜索：'+str(error)
       pipeline.gate();self.emit('search',generation=data.get('generation'),query=query,ids=[r['id'] for r in found],mode=mode)
      elif kind=='analyze':
       model=self.selected_model()
       force_ai=bool(data.get('force',False))
       include_audio=bool(data.get('include_audio',False))
       allowed={r['path'] for r in self.library.rows() if force_ai or r['ai_status']!='ready' or (include_audio and r['kind']=='video' and r.get('audio_status') not in ('ready','none'))}
       paths=set(data.get('paths',[]))&allowed
       scheduled=set(paths)
       if paths:
        self.queue_analysis(paths,include_audio)
        outcome=self.execute_pipeline(pipeline,paths,model=model,kind=kind,force_ai=force_ai,include_audio=include_audio)
        while True:
         with self.lock:
          if not self.pending_ai:self.accepting_queue=False;break
          more,more_audio=self.pending_ai.popleft();self.active_paths=set(more)
         scheduled.update(more)
         extra=self.execute_pipeline(pipeline,more,model=model,kind=kind,force_ai=False,include_audio=more_audio)
         if isinstance(extra,dict):
          for key in ('ai','audio','errors','metadata','unchanged'):outcome[key]=outcome.get(key,0)+extra.get(key,0)
          if extra.get('model_error'):outcome['model_error']=extra['model_error']
          include_audio=include_audio or more_audio
       else:self.emit('log',message='所选素材均已分析')
      else:
       self.scan_in_batches(pipeline)
     if kind=='analyze' and isinstance(outcome,dict) and outcome.get('model_error'):
      finish(state='error',kind=kind,message='本地模型不可用，素材仍保留待分析：'+outcome['model_error'],completed=0,total=1,active=None)
     elif kind=='analyze' and isinstance(outcome,dict) and outcome.get('errors'):
      finish(state='error',kind=kind,message=f'分析结束：成功 {outcome.get("ai",0)} 项，失败 {outcome["errors"]} 项。请在“分析失败”中查看原因并重试。',completed=1,total=1,active=None)
     else:
      message=(f'画面完成 {outcome.get("ai",0)} 项，声音完成 {outcome.get("audio",0)} 项' if include_audio else f'分析完成：{outcome.get("ai",0)} 项') if kind=='analyze' and isinstance(outcome,dict) else '任务完成'
      finish(state='finished',kind=kind,message=message,completed=1,total=1,active=None)
    except Cancelled:
     with self.lock:self.pending_roots.clear();self.pending_files.clear()
     finish(state='stopped',kind=kind,message='已停止，完成的结果已保留',completed=0,total=1,active=None)
    except Exception as error:finish(state='error',kind=kind,message=str(error),completed=0,total=1,active=None)
    finally:
     if kind=='analyze':
      with self.lock:scheduled.update(self.queued_paths);self.pending_ai.clear();self.active_paths.clear();self.queued_paths.clear();self.audio_queued_paths.clear();self.accepting_queue=False
      self.clear_inflight(scheduled)
     self.index=None
     if kind=='analyze':self.semantic.resume()
     else:self.semantic.wake()
     self.snapshot()
     with self.lock:
      self.task=None;self.task_kind=None
      if terminal:self.emit('task',**terminal)
      if (self.pending_roots or self.pending_files) and not self.stopping.is_set():self.begin(dict(op='scan',roots=[]))
   self.task=threading.Thread(target=execute,daemon=True);self.task.start()
 def scan_in_batches(self,pipeline):
  # Directory discovery publishes placeholders immediately; a bounded worker
  # pool fills previews and metadata without making the UI wait for all files.
  futures=set();submitted=set();done=0;total=0;errors=0
  def prepare(row):
   pipeline.gate()
   try:
    extract(self.store,row,on_preview=lambda ident:self.asset_updates(ids=[ident]),gate=pipeline.gate)
    return True
   except Cancelled:raise
   except Exception as error:
    current=self.store.get(row['id'])
    if current and current['path']==row['path'] and (current['size'],current['mtime'])==(row['size'],row['mtime']):
     self.store.update(row['id'],status='error',error=str(error));self.asset_updates(ids=[row['id']])
    self.emit('log',message='素材读取失败：'+str(error));return False
  with ThreadPoolExecutor(max_workers=4,thread_name_prefix='FrameShelfImport') as pool:
   def batch(paths):
    nonlocal total
    for row in self.asset_updates(paths=paths):
     if row['status']!='ready' and row['id'] not in submitted:
      submitted.add(row['id']);total+=1;futures.add(pool.submit(prepare,row))
    self.emit('task',state='running',kind='scan',message=f'发现素材，正在生成预览 {done}/{total}',completed=done,total=total)
   while True:
    pipeline.gate()
    with self.lock:root=self.pending_roots.popleft() if self.pending_roots else None
    with self.lock:files=self.pending_files.popleft() if self.pending_files else None
    if files:batch(files)
    if root:
     self.library.discover(root,gate=pipeline.gate,on_batch=batch)
     continue
    if futures:
     finished,_=wait(futures,timeout=.12,return_when=FIRST_COMPLETED)
     for future in finished:
      futures.remove(future)
      if not future.result():errors+=1
      done+=1;self.emit('task',state='running',kind='scan',message=f'已生成预览 {done}/{total}'+(f' · 失败 {errors}' if errors else ''),completed=done,total=total)
     continue
    with self.lock:
     if self.pending_roots or self.pending_files:continue
     return
 def execute_pipeline(self,pipeline,paths,model='',kind='scan',force_ai=False,include_audio=False):
  from .batch_estimate import BatchEstimate
  profile=self.store.setting('analysis_profile','quick');estimator=BatchEstimate([r for r in self.store.rows() if r['path'] in paths],profile,include_audio,force_ai);self.batch_estimator=estimator
  def extra():
   value=estimator.estimate()
   return {'batchRemaining':value['remaining'],'batchTotal':value['total']} if value else {}
  def progress(done,total,phase):
   if '等待' in phase:estimator.reset_clock()
   self.emit('task',state='running',kind=kind,message=f'{phase} {done}/{total}',completed=done,total=total,**extra())
  def frame_progress(ident,name,index,files,done,total,seconds):
   estimator.progress(ident,'visual',done,total)
   self.emit('task',state='running',kind=kind,unit='frames',message=f'{name} · 素材 {index}/{files} · 第 {done}/{total} 帧',completed=max(0,done-1),total=total,**extra())
  def audio_progress(ident,name,index,files,done,total,seconds):
   estimator.progress(ident,'audio',done,total)
   self.emit('task',state='running',kind=kind,unit='audio',message=f'{name} · 素材 {index}/{files} · 声音 {done}/{total} 段',completed=max(0,done-1),total=total,**extra())
  def active(ident,phase):
   if phase in ('started','waiting'):
    row=self.store.get(ident)
    if row and row['ai_status']!='ready':self.store.update(ident,ai_status='waiting' if phase=='waiting' else 'analyzing')
   if phase in ('started','waiting','finished','audio_started','audio_finished'):self.asset_updates(ids=[ident],wake_semantic=False)
   if phase=='finished':estimator.finish(ident,'visual')
   if phase=='audio_finished':estimator.finish(ident,'audio')
   self.emit('asset',id=ident,phase=phase)
  def message(text):self.emit('log',message=text)
  try:return pipeline.execute(asset_paths=paths,model=model,analysis_profile=profile,task_progress=progress,asset_event=active,progress=message,force_ai=force_ai,frame_event=frame_progress,audio_event=audio_progress,include_audio=include_audio)
  finally:self.batch_estimator=None
 def check(self,initial=False):
  if self.task and self.task.is_alive():return
  changes=[];signatures=[]
  def gate():
   if self.stopping.is_set() or (self.task and self.task.is_alive()):raise Cancelled()
  for root in self.library.roots():
   now=time.monotonic()
   if root.get('network_kind') and not initial and now-self.network_checks.get(root['path'],0)<120:continue
   if root.get('network_kind'):self.network_checks[root['path']]=now
   try:change=self.library.changes(root['path'],gate=gate)
   except Cancelled:return
   except Exception as error:self.emit('log',message='目录检查未完成：'+str(error));continue
   if change['offline']:
    if not root['message'].startswith('离线'):self.library.status(root['path'],'离线 · 等待 NAS 或硬盘重新连接')
   elif root['message'].startswith('离线'):self.library.status(root['path'],'已重新连接 · 正在核对变化' if change['total'] else '已重新连接 · 素材已同步')
   if change['total']:changes.append({k:v for k,v in change.items() if k!='signature'});signatures.append((root['path'],change['signature']))
  if changes:self.emit('changes',changes=changes,initial=initial,signature=hashlib.sha256(json.dumps(signatures,sort_keys=True).encode()).hexdigest())
  self.emit('roots',roots=self.library.roots())
 def schedule_check(self,initial=False):
  if not self.check_lock.acquire(blocking=False):return
  def run_check():
   try:self.check(initial)
   finally:self.check_lock.release()
  threading.Thread(target=run_check,daemon=True,name='FrameShelf directory check').start()
 def command(self,data):
  op=data.get('op')
  if op in ('scan','analyze','precise'):self.begin(data)
  elif op=='refresh':self.snapshot()
  elif op=='storageStats':
   from .storage import overview
   self.emit('storage',data=overview(self.store))
  elif op=='storageLimit':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务再调整缓存')
   value=int(data.get('megabytes',0))
   if not 128<=value<=1048576:raise ValueError('缓存上限请设置为 128 MB 至 1 TB')
   self.store.set_setting('preview_cache_mb',str(value))
   from .disk_cache import DiskAtlasCache
   if self.skimmer:self.skimmer.atlas.disk.set_budget(value*1024**2)
   else:DiskAtlasCache(self.store.root,value*1024**2).set_budget(value*1024**2)
   from .storage import overview
   self.emit('storage',data=overview(self.store));self.emit('log',message='预览缓存上限已更新')
  elif op=='storageClear':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务再清理数据')
   target=data.get('target')
   if target in ('preview','thumbnails') and self.skimmer:
    old=self.skimmer;self.skimmer=None;old.close();old.thread.join(timeout=3);old.atlas.worker.join(timeout=3)
    if old.thread.is_alive() or old.atlas.worker.is_alive():raise ValueError('预览仍在关闭，请稍后再试')
   if target=='preview':
    from .disk_cache import DiskAtlasCache
    DiskAtlasCache(self.store.root).clear();message='扫看预览缓存已清理，分析结果保留'
   elif target=='playback':
    if not self.playback_lock.acquire(blocking=False):raise ValueError('兼容预览正在生成，请稍后再清理')
    try:
     from .preview_media import clear
     clear(self.store.root);message='视频兼容预览缓存已清理，分析结果保留'
    finally:self.playback_lock.release()
   elif target=='thumbnails':
    from .storage import clear_thumbnail_cache
    clear_thumbnail_cache(self.store);message='缩略图缓存已清理；同步素材目录可重新生成预览，分析结果保留'
   elif target=='analysis':
    from .storage import clear_project_analysis
    count=clear_project_analysis(self.store,str(data.get('project','')));message=f'已删除 {count} 项素材的分析数据；原素材和人工标签保留'
    self.index=None;self.semantic.wake()
   else:raise ValueError('未知清理项目')
   from .storage import overview
   self.emit('storage',data=overview(self.store));self.snapshot();self.emit('log',message=message)
  elif op=='preparePlayback':
   row=self.store.get(int(data.get('id',0)));ticket=str(data.get('ticket',''))
   if not row or not ticket or row['kind']!='video':raise ValueError('没有找到需要预览的视频')
   self.playback_ticket=ticket
   def prepare_playback():
    try:
     with self.playback_lock:
      if self.playback_ticket!=ticket:return
      from .preview_media import prepare
      path=prepare(self.store.root,row['path'],self.store.setting('preview_cache_mb','2048'))
     self.emit('playback_prepared',id=row['id'],ticket=ticket,path=str(path))
    except Exception as error:self.emit('playback_prepared',id=row['id'],ticket=ticket,error=str(error))
   threading.Thread(target=prepare_playback,daemon=True,name='FrameShelf playback compatibility').start()
  elif op=='models':threading.Thread(target=self.models,daemon=True).start()
  elif op=='check':self.schedule_check(data.get('initial',False))
  elif op=='metadata':
   row=self.store.get(int(data['id']))
   if row:
    parser=MetadataParser();parser.feed(metadata_html(row));self.emit('metadata',id=row['id'],groups=parser.groups,references=self.reference_groups(row),audioSegments=json.loads(row.get('audio_description') or '[]'))
  elif op=='search':
   query=data.get('query','');generation=data.get('generation')
   if self.search_job:self.search_job.cancelled.set()
   self.search_generation=generation
   rows=self.library.rows();project=project_request(rows,query)
   if project is not None:
    self.emit('search',generation=generation,query=query,ids=[r['id'] for r in project],mode='按素材集查找');return
   if not is_sentence(query):
    if self.index is None:self.index=ContentIndex(rows)
    found=self.index.search(query);points={}
    for row in found:
     matches=moment_hits(row,query)
     if matches:points[str(row['id'])]=matches[0]['seconds']
    self.emit('search',generation=generation,query=query,ids=[r['id'] for r in found],hits=points,mode='本地关键词检索')
   else:
    pipeline=Pipeline(self.store);self.search_job=pipeline
    def search_work():
     try:
      rows=self.library.rows()
      def progress(done,total):
       if self.search_generation==generation:self.emit('search_progress',generation=generation,query=query,done=done,total=total)
      found,mode=self.semantic.search(rows,query,pipeline,progress)
      if self.search_generation==generation and not pipeline.cancelled.is_set():self.emit('search',generation=generation,query=query,ids=[r['id'] for r in found],hits={str(r['id']):r['_match_time'] for r in found if r.get('_match_time') is not None},mode=mode)
     except Cancelled:pass
     except Exception as error:
      if self.search_generation==generation:self.emit('search',generation=generation,query=query,ids=[],mode='语义搜索暂不可用：'+str(error)[:180])
    threading.Thread(target=search_work,daemon=True,name='FrameShelf semantic query').start()
  elif op=='cancel_search':
   self.search_generation=None
   if self.search_job:self.search_job.cancelled.set()
  elif op=='pause' and self.pipeline:
   if self.batch_estimator:self.batch_estimator.reset_clock()
   if data.get('paused'):self.pipeline.paused.set()
   else:self.pipeline.paused.clear()
   self.emit('task',state='running',kind=self.task_kind or 'analyze',message='已暂停，点击继续' if self.pipeline.paused.is_set() else '任务继续')
  elif op=='stop' and self.pipeline:self.pipeline.cancelled.set();self.pipeline.paused.clear()
  elif op=='importSources':
   if self.task and self.task.is_alive() and self.task_kind!='scan':raise ValueError('请先暂停并停止当前分析，再添加素材')
   directories=[];files=[]
   for value in dict.fromkeys(data.get('paths',[])):
    path=Path(value).expanduser().resolve()
    if path.is_dir():directories.append(self.library.configure(path))
    elif path.is_file():files.append(str(path))
   imported=self.library.add_files(files)
   if not directories and not imported:raise ValueError('没有可导入的照片或视频，请选择常见图片、MP4、MOV 等媒体文件')
   with self.lock:
    if imported:self.pending_files.append(imported)
   self.snapshot();self.begin(dict(op='scan',roots=directories))
  elif op=='saveAssetContext':
   if self.task and self.task.is_alive():raise ValueError('请先停止任务再修改说明')
   allowed={r['id']:r for r in self.library.rows()};ids={int(v) for v in data.get('ids',[])}&set(allowed)
   if not ids:raise ValueError('请先选择素材')
   context=self.project_context(data,allowed[next(iter(ids))].get('project_context','{}'))
   encoded=json.dumps(context,ensure_ascii=False)
   for ident in ids:
    self.store.update(ident,project_context=encoded,vector=None,vector_model='')
    with self.store.connect() as c:c.execute('INSERT OR REPLACE INTO personal_contexts VALUES(?,?)',(ident,encoded))
   self.index=None;self.semantic.wake();self.snapshot();self.emit('log',message=f'已保存 {len(ids)} 项素材的补充说明，后续分析时使用')
  elif op=='hideAssets':
   if self.task and self.task.is_alive():raise ValueError('请先停止任务再移出素材')
   wanted={int(v) for v in data.get('ids',[])};paths=[r['path'] for r in self.library.rows() if r['id'] in wanted]
   self.library.hide(paths)
   def restore():
    with self.store.connect() as c:c.executemany('DELETE FROM library_hidden WHERE path=?',[(p,) for p in paths])
   self.undo=restore;self.index=None;self.snapshot();self.emit('log',message='已移出素材库，原文件保留；可以撤销')
  elif op=='addFolders':
   context=self.project_context(data);paths=[self.library.configure(p,context=context) for p in data.get('paths',[])];self.snapshot()
   if paths:self.begin(dict(op='scan',roots=paths))
  elif op=='saveContext':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务再修改补充说明')
   root=next((r for r in self.library.roots() if r['path']==data['path']),None)
   if not root:raise ValueError('请先添加素材目录')
   context=self.project_context(data,root.get('project_context','{}'));count=self.library.set_context(data['path'],context);self.index=None;self.semantic.wake();self.snapshot();self.emit('log',message=f'已保存素材参考，关联 {count} 项素材；需要更新画面描述时请重新分析')
  elif op=='add':
   folder=self.library.configure(data['path']);self.snapshot();self.begin(dict(op='scan',roots=[folder]))
  elif op=='forget':
   if self.task and self.task.is_alive():raise ValueError('请先停止任务再调整目录')
   root=next(r for r in self.library.roots() if r['path']==data['path']);self.library.forget(root['path']);self.undo=lambda:self.library.configure(root['path']);self.snapshot()
  elif op=='undo':
   if self.undo:self.undo();self.undo=None;self.snapshot()
  elif op=='save':
   if self.task and self.task.is_alive():raise ValueError('请先停止任务再保存标签')
   self.index=None;self.store.update(int(data['id']),user_tags=json.dumps(data.get('tags',[]),ensure_ascii=False),category=data.get('category',''),favorite=int(data.get('favorite',False)),vector=None,vector_model='');self.semantic.wake();self.snapshot();self.emit('log',message='标签已保存')
  elif op=='model':
   if data.get('action')=='clear':self.store.set_setting('vision_model_confirmed','0');self.snapshot()
   else:
    self.manager.command(data)
    if data.get('action')=='select':self.store.set_setting('vision_model_confirmed','1');self.snapshot()
    threading.Thread(target=self.models,daemon=True).start()
  elif op=='profile':
   value=data.get('value','')
   if value not in ANALYSIS_PROFILES:raise ValueError('未知分析精度')
   self.store.set_setting('analysis_profile',value)
  elif op=='assetProfile':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务再更改精度')
   value=data.get('value','')
   if value and value not in ANALYSIS_PROFILES:raise ValueError('未知分析精度')
   valid={r['id'] for r in self.library.rows()};ids={int(x) for x in data.get('ids',[])}&valid
   for ident in ids:self.store.update(ident,analysis_override=value)
   self.asset_updates(ids=ids,wake_semantic=False)
   self.emit('log',message=f'已为 {len(ids)} 项素材设置分析精度；已分析素材需重新分析才会生效')
  elif op=='addPerson':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务，再更改人物参考')
   self.people.add(data.get('name',''),data.get('paths',[]));self.snapshot();self.emit('log',message='人物参考已保存，仅在本机分析时使用')
  elif op=='removePerson':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务，再更改人物参考')
   self.people.remove(data.get('id',''));self.snapshot();self.emit('log',message='人物参考已移除；已分析的旧结果不会自动更改')
  elif op=='addTeamProduct':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务，再更改物品参考')
   self.team_products.add(data.get('name',''),data.get('paths',[]));self.snapshot();self.emit('log',message='物品参考已保存，后续每次分析都会使用')
  elif op=='removeTeamProduct':
   if self.task and self.task.is_alive():raise ValueError('请先停止当前任务，再更改物品参考')
   self.team_products.remove(data.get('id',''));self.snapshot();self.emit('log',message='物品参考已移除；旧分析结果不会自动更改')
  elif op=='saveReference':
   value=str(data.get('value') or '').strip()
   if len(value)>1200:raise ValueError('个人参考资料请精简至 1200 字以内')
   self.store.set_setting('team_reference',value);self.snapshot();self.emit('log',message='个人参考资料已保存，将用于后续分析')
  elif op=='skim':self.skim(data)
  elif op=='release':
   if self.skimmer:self.skimmer.release()
  elif op=='state':
   state=dict(busy=bool(self.task and self.task.is_alive()),downloading=self.manager.running,assets=len(self.library.rows()),roots=len(self.library.roots()))
   self.emit('state',**state)
 def skim(self,data):
  row=self.store.get(int(data['id']))
  if not row or row['id'] not in {r['id'] for r in self.library.rows()}:return
  if not self.skimmer:
   from .native_skim import NativeSkimmer
   self.skimmer=NativeSkimmer(self.store,self.emit)
  self.skimmer.request(row['id'],data['key'],data['seconds'])
 def close(self):
  if self.pipeline:self.pipeline.cancelled.set();self.pipeline.paused.clear()
  self.manager.cancel.set()
  if self.search_job:self.search_job.cancelled.set()
  self.semantic.close()
  if self.skimmer:self.skimmer.close()
  from .indexed_preview import shutdown_decoder
  shutdown_decoder()

def main():
 # The frozen backend uses inherited pipes even with the windowed bootloader.
 if sys.stdout is None:sys.stdout=os.fdopen(os.dup(1),'w',buffering=1)
 if sys.stdin is None:sys.stdin=os.fdopen(os.dup(0),'r')
 data=Path(sys.argv[sys.argv.index('--data')+1]) if '--data' in sys.argv else None
 backend=Backend(data);backend.snapshot()
 # Control commands must remain responsive while a scan, inference, or model check runs.
 commands=__import__('queue').Queue()
 def work():
  while True:
   item=commands.get()
   if item is None:return
   try:backend.command(item)
   except Exception as error:backend.emit('error',message=str(error))
 threading.Thread(target=work,daemon=True).start()
 try:
  for line in sys.stdin:
   try:
    item=json.loads(line)
    if item.get('op') in ('stop','pause','state'):backend.command(item)
    else:commands.put(item)
   except Exception as error:backend.emit('error',message=str(error))
 finally:backend.close()
if __name__=='__main__':main()
