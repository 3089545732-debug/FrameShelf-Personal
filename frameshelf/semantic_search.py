"""Local, cached semantic search over descriptions; originals never leave the Mac."""
import hashlib, json, math, re, threading
from collections import OrderedDict
from pathlib import Path
from .core import Cancelled, Pipeline, local_api, task_requests
from .fast_search import ContentIndex
from .project_context import searchable,normalize,products,product_label
from .moments import frames as moment_frames
from .project_search import requested_account,by_account,project_scope,moment_query
from .scene_search import requested_count,frame_has_count,tablet_only_text,ambiguous_closed_computer,object_type,safe_visual_frame

MODEL = 'quentinz/bge-small-zh-v1.5:latest'
MODEL_KEY = MODEL + '|v2-time-segments|'
QUERY_PREFIX = '为这个句子生成表示以用于检索相关文章：'

def is_sentence(query):
 q=query.strip()
 if not q:return False
 if re.search(r'\s',q) and len(q.split()) > 1:return True
 # Short subjects such as “一个人坐” are meaningful sentences too.
 chinese=len(re.findall(r'[\u4e00-\u9fff]',q))
 descriptive=r'银色|黑色|白色|红色|蓝色|深色|浅色|合上|合盖|闭合|打开|展开|亮起|发光|放在|拿起|拿着|特写|并排|左边|右边|正面|背面|侧面|两个|两台|同框|坐着|站着'
 return bool(requested_count(q)) or bool(re.search(r'(一个人|有人|人物|镜头|画面).*(坐|站|走|看|拿|操作|前|后|里|上|下)|(?:正在|坐在|站在|走向|拿着|前面|后面|旁边|里面|上面|下面|拍摄|展示|使用|包含|寻找|找出|帮我找)',q)) or chinese>=9 or (chinese>=5 and bool(re.search(descriptive,q)))

def document(row):
 try:
  frames=json.loads(row.get('description') or '[]')
  desc=' '.join(str(safe_visual_frame(f).get('text','')) for f in frames if isinstance(f,dict)) if isinstance(frames,list) else str(frames)
 except (ValueError,TypeError):desc=str(row.get('description') or '')
 def tags(key):
  try:return ' '.join(str(t) for t in json.loads(row.get(key) or '[]'))
  except (ValueError,TypeError):return ''
 try:audio=' '.join(str(f.get('text','')) for f in json.loads(row.get('audio_description') or '[]') if isinstance(f,dict))
 except (ValueError,TypeError):audio=''
 return ' '.join(x for x in (searchable(row.get('project_context',''))[:300],desc,audio,tags('ai_tags'),tags('user_tags'),row.get('category',''),Path(row['path']).name) if x).strip()

def signature(row):return hashlib.sha256(document(row).encode()).hexdigest()[:24]

def document_segments(row,max_chars=360):
 """Index each analyzed frame separately, keeping its exact sampled time."""
 try:frames=json.loads(row.get('description') or '[]')
 except (ValueError,TypeError):frames=[]
 if not isinstance(frames,list):frames=[]
 segments=[]
 for frame in frames:
  if not isinstance(frame,dict):continue
  text=str(frame.get('text') or '');tags=[t for t in frame.get('tags',[]) if isinstance(t,str)]
  if tablet_only_text(text) or ambiguous_closed_computer(frame):
   if text.startswith('画面中出现') and '；' in text:text=text.split('；',1)[1]
   tags=[tag for tag in tags if object_type(tag)!='电脑']
   if ambiguous_closed_computer(frame):text=re.sub(r'笔记本电脑|笔记本|(?<!平板)电脑','设备',text,flags=re.I)
  text=' '.join([text,' '.join(tags)]).strip()
  if not text:continue
  try:t=float(frame.get('time') or 0)
  except (ValueError,TypeError):t=0
  for offset in range(0,len(text),max_chars):segments.append({'start':t,'end':t,'text':text[offset:offset+max_chars]})
 try:audio=json.loads(row.get('audio_description') or '[]')
 except (ValueError,TypeError):audio=[]
 if isinstance(audio,list):
  for segment in audio:
   if not isinstance(segment,dict) or not str(segment.get('text') or '').strip():continue
   try:start=float(segment.get('time') or 0);end=float(segment.get('end',start) or start)
   except (ValueError,TypeError):continue
   segments.append({'start':start,'end':end,'text':'声音：'+str(segment['text'])[:max_chars],'kind':'audio'})
 if not segments:
  text=document(row)
  segments=[{'start':0,'end':0,'text':text[i:i+max_chars]} for i in range(0,len(text),max_chars)]
 return segments

def vectors(texts):
 result=local_api('embed',{'model':MODEL,'input':texts,'truncate':True,'keep_alive':'30m','options':{'num_ctx':512}},timeout=120).get('embeddings',[])
 if len(result)!=len(texts):raise ValueError('搜索模型返回的结果不完整')
 for v in result:
  if not v or not all(isinstance(x,(int,float)) and math.isfinite(x) for x in v):raise ValueError('搜索模型返回了无效结果')
 return result

def similarity(a,b):
 if len(a)!=len(b):return -1
 return sum(x*y for x,y in zip(a,b))/max(1e-12,math.sqrt(sum(x*x for x in a)*sum(x*x for x in b)))

class SemanticIndex:
 def __init__(self,store,library,start_paused=False):
  self.store=store;self.library=library;self.batch_lock=threading.Lock();self.event=threading.Event();self.closed=threading.Event();self.query_cache=OrderedDict();self.bg_pipeline=Pipeline(store)
  self.background_enabled=threading.Event()
  if not start_paused:self.background_enabled.set()
  self.worker=threading.Thread(target=self.background,daemon=True,name='FrameShelf semantic index');self.worker.start()
 def wake(self):self.event.set()
 def resume(self):self.background_enabled.set();self.wake()
 def close(self):
  self.closed.set();self.bg_pipeline.cancelled.set();self.event.set()
  if self.worker is not threading.current_thread():self.worker.join(timeout=2)
 def eligible(self,rows):return [r for r in rows if (r.get('ai_status')=='ready' and str(r.get('description') or '').strip() not in ('','[]')) or (r.get('audio_status')=='ready' and str(r.get('audio_description') or '').strip() not in ('','[]'))]
 def missing(self,rows):
  return [r for r in self.eligible(rows) if not r.get('vector') or r.get('vector_model')!=MODEL_KEY+signature(r)]
 def index_batch(self,rows,pipeline=None):
  if not rows:return
  with self.batch_lock:
   if pipeline:pipeline.gate()
   fresh=[self.store.get(r['id']) for r in rows]
   fresh=[r for r in fresh if r and self.eligible([r]) and r in self.missing([r])]
   if not fresh:return
   for r in fresh:
    segments=document_segments(r)
    for start in range(0,len(segments),12):
     if pipeline:pipeline.gate()
     batch=segments[start:start+12]
     if pipeline:
      with task_requests(pipeline):out=vectors([s['text'] for s in batch])
     else:out=vectors([s['text'] for s in batch])
     for segment,v in zip(batch,out):segment['vector']=v
    # Write only if analysis/tags haven't changed while the model was working.
    with self.store.connect() as c:
     current=c.execute('SELECT * FROM assets WHERE id=?',(r['id'],)).fetchone()
     if current and signature(dict(current))==signature(r):c.execute('UPDATE assets SET vector=?,vector_model=? WHERE id=?',(json.dumps(segments,ensure_ascii=False,separators=(',',':')),MODEL_KEY+signature(r),r['id']))
 def background(self):
  while not self.closed.is_set():
   self.event.wait(5);self.event.clear()
   if not self.background_enabled.is_set():continue
   try:
    while not self.closed.is_set():
     pending=self.missing(self.library.rows())
     if not pending:break
     self.index_batch(pending[:12],self.bg_pipeline)
   except Exception:
    # Search reports any unavailable model; retry on a later library update.
    pass
 def search(self,rows,query,pipeline,progress=lambda a,b:None):
  scoped=project_scope(rows,query)
  if scoped is not None:rows=scoped
  else:
   account=requested_account(query,rows)
   if account:rows=by_account(rows,account)
  eligible=self.eligible(rows)
  if not eligible:return [],'暂无已分析的画面描述，请先分析素材'
  with task_requests(pipeline):
   qv=self.query_cache.get(query)
   if qv is None:
    qv=vectors([QUERY_PREFIX+(moment_query(query) if scoped is not None else query)])[0];self.query_cache[query]=qv
    while len(self.query_cache)>32:self.query_cache.popitem(last=False)
  ids={r['id'] for r in eligible}
  while True:
   pipeline.gate();current=[r for r in self.library.rows() if r['id'] in ids];pending=self.missing(current)
   progress(len(current)-len(pending),len(current))
   if not pending:break
   self.index_batch(pending[:12],pipeline)
  scored=[]
  lexical=ContentIndex(current).search(query)
  lexical_rank={row['id']:rank for rank,row in enumerate(lexical)}
  compact=lambda s:re.sub(r'\s+','',str(s).lower())
  qcompact=compact(query)
  known_products={product_label(p) for r in current for p in products(r.get('project_context',''))}
  requested_products={compact(p) for p in known_products if p and compact(p) in qcompact}
  try:known_people=json.loads(self.store.setting('people_reference_v1','[]'))
  except (ValueError,TypeError):known_people=[]
  requested_people={compact(p.get('name','')) for p in known_people if isinstance(p,dict) and p.get('name') and compact(p['name']) in qcompact}
  count_constraint=requested_count(query)
  for r in current:
   try:segments=json.loads(r.get('vector') or '[]')
   except (ValueError,TypeError):continue
   matches=[];frame_values=moment_frames(r) if count_constraint else [];frames_by_time={}
   if count_constraint:
    for frame in frame_values:frames_by_time.setdefault(frame['seconds'],[]).append(frame)
   for segment in segments:
    if not isinstance(segment,dict):continue
    doc=segment.get('text','').lower()
    # Combine constraints within a time segment, not across an entire long clip.
    if re.search('一个人|有人|人物|男人|女人|男生|女生',query) and not re.search('人|男|女|人物|小孩|孩子|儿童',doc):continue
    if '电脑' in query and not re.search('电脑|笔记本|macbook|计算机|laptop|pc',doc,re.I):continue
    if '坐' in query and not re.search('坐|就座|入座|落座',doc):continue
    if re.search('手机|iphone',query,re.I) and not re.search('手机|iphone|smartphone',doc,re.I):continue
    if re.search('背面|背部|后盖|背板',query) and not re.search('背面|背部|后盖|背板|背侧|后壳|背影',doc):continue
    if '摄像头' in query and not re.search('摄像头|摄像模组|镜头|后摄',doc):continue
    if requested_products and not any(p in compact(doc) for p in requested_products):continue
    if requested_people and not any(p in compact(doc) for p in requested_people):continue
    # Exact model requests must be evidenced in the description; a project
    # title alone does not prove the product appears in this moment.
    model=re.search(r'iphone\s*([0-9]+(?:\s*(?:pro\s*max|pro|plus|mini|air))?)',query,re.I)
    if model and re.sub(r'\s+','',model.group(0).lower()) not in re.sub(r'\s+','',doc):continue
    chip=re.search(r'(?<![a-z0-9])m\s*\d{1,2}\s*(?:pro|max|ultra)?(?![a-z0-9])',query,re.I)
    if chip and re.sub(r'\s+','',chip.group(0).lower()) not in re.sub(r'\s+','',doc):continue
    start=float(segment.get('start',0) or 0);end=float(segment.get('end',segment.get('start',0)) or 0);candidates=[]
    if count_constraint:
     if segment.get('kind')=='audio':continue
     values=frames_by_time.get(start,[]) if start==end else [f for f in frame_values if start<=f['seconds']<=end]
     candidates=[f for f in values if frame_has_count(f,*count_constraint)]
     if not candidates:continue
    matches.append((similarity(qv,segment.get('vector',[])),start,end,candidates,segment.get('kind','visual')))
   if not matches:continue
   score,match_time,match_end,candidates,match_kind=max(matches,key=lambda value:value[0])
   if count_constraint and len(candidates)==1:match_time=candidates[0]['seconds']
   if len(candidates)>1 or (not count_constraint and match_kind!='audio' and match_end>match_time):
    if not count_constraint:candidates=[f for f in moment_frames(r) if match_time<=f['seconds']<=match_end]
    if len(candidates)>1:
     try:
      frame_vectors=[]
      with task_requests(pipeline):
       for start in range(0,len(candidates),12):
        pipeline.gate();frame_vectors.extend(vectors([(f['text']+' '+' '.join(f['tags']))[:360] for f in candidates[start:start+12]]))
      match_time=candidates[max(range(len(candidates)),key=lambda j:similarity(qv,frame_vectors[j]))]['seconds']
     except Cancelled:raise
     except Exception:pass
   # The embedding model has a bounded context; use saved full-frame text to
   # recover exact matches that occur later in a long video's timeline.
   if r['id'] in lexical_rank:score+=.12/(1+lexical_rank[r['id']]*.1)
   scored.append((score,dict(r,_match_time=match_time)))
  scored.sort(key=lambda pair:(-pair[0],pair[1]['id']))
  if not scored:return [],'本地语义检索'
  peak=scored[0][0];cutoff=max(.24,peak-.20)
  return [r for score,r in scored if score>=cutoff], '本地语义检索 · 基于画面和声音描述'

def install_bundled_model():
 """Install only this verified bundled model, without touching existing models."""
 import os,shutil,tempfile
 from .core import default_data
 src=Path(__file__).resolve().parents[1]/'search_model'
 rel=Path('manifests/registry.ollama.ai/quentinz/bge-small-zh-v1.5/latest')
 source_manifest=src/rel;dest=default_data()/'models'
 if not source_manifest.is_file() or (dest/rel).is_file():return
 raw=source_manifest.read_bytes()
 if hashlib.sha256(raw).hexdigest()!='976eea5bfde64a54d1f7db5fa952a797c8e2219bfdfd608caed719d2bcc9f07b':raise ValueError('内置搜索模型校验失败')
 manifest=json.loads(raw)
 for record in [manifest['config']]+manifest['layers']:
  digest=record['digest'].removeprefix('sha256:');source=src/'blobs'/('sha256-'+digest);target=dest/'blobs'/source.name
  if target.is_file() and target.stat().st_size==record['size']:continue
  if target.exists():raise ValueError('现有搜索模型文件异常，请检查磁盘')
  if not source.is_file() or source.stat().st_size!=record['size']:raise ValueError('内置搜索模型不完整')
  with source.open('rb') as f:
   if hashlib.file_digest(f,'sha256').hexdigest()!=digest:raise ValueError('内置搜索模型校验失败')
  target.parent.mkdir(parents=True,exist_ok=True)
  fd,tmp=tempfile.mkstemp(prefix='.frameshelf-model-',dir=target.parent);os.close(fd)
  try:shutil.copyfile(source,tmp);os.replace(tmp,target)
  finally:
   if os.path.exists(tmp):os.unlink(tmp)
 target=dest/rel;target.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(prefix='.frameshelf-manifest-',dir=target.parent);os.close(fd)
 try:Path(tmp).write_bytes(raw);os.replace(tmp,target)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
