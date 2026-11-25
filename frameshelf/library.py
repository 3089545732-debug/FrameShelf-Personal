"""Explicit local work folders; scheduling is opt-in and runs only while the app is open."""
import json,os,time
from pathlib import Path
from .core import MEDIA, IMAGES
from .network_mounts import network_info,still_same_share
from .project_context import normalize

class LocalLibrary:
 def __init__(self,store):
  self.store=store
  with store.connect() as c:
   c.execute('CREATE TABLE IF NOT EXISTS personal_files(path TEXT PRIMARY KEY)')
   c.execute('CREATE TABLE IF NOT EXISTS personal_contexts(asset_id INTEGER PRIMARY KEY,context TEXT NOT NULL)')
  with store.connect() as c:
   c.executescript('''CREATE TABLE IF NOT EXISTS watch_roots(path TEXT PRIMARY KEY,excludes TEXT DEFAULT '[]',interval INTEGER DEFAULT 1800,scheduled INTEGER DEFAULT 0,auto_ai INTEGER DEFAULT 0,last_scan REAL DEFAULT 0,last_attempt REAL DEFAULT 0,message TEXT DEFAULT '尚未扫描');CREATE TABLE IF NOT EXISTS library_hidden(path TEXT PRIMARY KEY);CREATE TABLE IF NOT EXISTS library_presence(path TEXT PRIMARY KEY,present INTEGER DEFAULT 1,device INTEGER,inode INTEGER);CREATE TABLE IF NOT EXISTS source_contexts(path TEXT PRIMARY KEY,context TEXT NOT NULL);''')
   columns={r[1] for r in c.execute('PRAGMA table_info(watch_roots)')}
   for column in ('network_kind','network_mount','network_source'):
    if column not in columns:c.execute("ALTER TABLE watch_roots ADD COLUMN "+column+" TEXT DEFAULT ''")
  # Upgrade existing mounted shares without changing local paths or their tags.
  for root in self.roots():
   if not root.get('network_kind'):
    info=network_info(root['path'])
    if info:
     with self.store.connect() as c:c.execute('UPDATE watch_roots SET network_kind=?,network_mount=?,network_source=? WHERE path=?',(info['kind'],info['mount'],info['source'],root['path']))
 def roots(self):
  with self.store.connect() as c:return [dict(r) for r in c.execute("SELECT w.*,COALESCE(s.context,'{}') AS project_context FROM watch_roots w LEFT JOIN source_contexts s ON s.path=w.path ORDER BY w.path")]
 def set_context(self,folder,context):
  roots=self.roots();root=next((r for r in roots if r['path']==folder),None)
  if root is None:raise ValueError('请先添加素材目录')
  encoded=json.dumps(normalize(context),ensure_ascii=False)
  with self.store.connect() as c:
   c.execute('INSERT OR REPLACE INTO source_contexts(path,context) VALUES(?,?)',(folder,encoded))
   ids=[(r['id'],) for r in c.execute('SELECT id,path FROM assets') if self.owner(r['path'],roots)==folder]
   c.executemany('UPDATE assets SET project_context=?,vector=NULL,vector_model=\'\' WHERE id=?',[(encoded,ident) for (ident,) in ids])
  return len(ids)
 def configure(self,folder,excludes=(),interval=1800,scheduled=False,auto_ai=False,context=None):
  root=Path(folder).expanduser().resolve()
  known=any(r['path']==str(root) for r in self.roots());network=network_info(root)
  if not root.is_dir() and not known:raise ValueError('请选择可读取的工作素材文件夹')
  if (root==Path(root.anchor) and not network) or root==Path.home() or root==Path('/Volumes') or root==Path('/Users') or (root.parent==Path('/Volumes') and not network):raise ValueError('请选择素材文件夹或已挂载的 NAS 共享目录')
  if root==self.store.root or root.is_relative_to(self.store.root) or self.store.root.is_relative_to(root):raise ValueError('素材目录与软件数据目录不能重叠')
  if interval not in (300,1800,3600,21600,86400):raise ValueError('不支持的扫描间隔')
  excluded=[] # Legacy argument retained for older callers; selected folders are fully included.
  info=network or {'kind':'','mount':'','source':''}
  with self.store.connect() as c:c.execute('''INSERT INTO watch_roots(path,excludes,interval,scheduled,auto_ai,network_kind,network_mount,network_source) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET excludes=excluded.excludes,interval=excluded.interval,scheduled=excluded.scheduled,auto_ai=excluded.auto_ai,network_kind=CASE WHEN excluded.network_kind!='' THEN excluded.network_kind ELSE watch_roots.network_kind END,network_mount=CASE WHEN excluded.network_kind!='' THEN excluded.network_mount ELSE watch_roots.network_mount END,network_source=CASE WHEN excluded.network_kind!='' THEN excluded.network_source ELSE watch_roots.network_source END''',(str(root),json.dumps(excluded,ensure_ascii=False),interval,int(scheduled),int(auto_ai),info['kind'],info['mount'],info['source']))
  if context is not None:
   with self.store.connect() as c:c.execute('INSERT OR REPLACE INTO source_contexts(path,context) VALUES(?,?)',(str(root),json.dumps(normalize(context),ensure_ascii=False)))
  return str(root)
 def forget(self,root):
  with self.store.connect() as c:c.execute('DELETE FROM watch_roots WHERE path=?',(root,))
 def ignored(self):
  with self.store.connect() as c:return {r[0] for r in c.execute('SELECT path FROM library_hidden')}
 def hide(self,paths):
  with self.store.connect() as c:c.executemany('INSERT OR IGNORE INTO library_hidden VALUES(?)',[(str(Path(p).resolve()),) for p in paths])
 def restore_hidden(self):
  with self.store.connect() as c:c.execute('DELETE FROM library_hidden')
 @staticmethod
 def under(path,root):
  try:p=Path(path).resolve();base=Path(root['path'])
  except (OSError,RuntimeError):return False
  return p.is_relative_to(base)
 @staticmethod
 def indexed_under(path,root):
  # Stored paths were already validated during discovery. Avoid touching an
  # unavailable network filesystem just to show its cached index.
  try:
   item=os.path.normcase(os.path.abspath(str(path)));base=os.path.normcase(os.path.abspath(root['path']))
   return os.path.commonpath((item,base))==base
  except (ValueError,OSError):return False
 @classmethod
 def owner(cls,path,roots):
  matches=[r['path'] for r in roots if cls.indexed_under(path,r)]
  return max(matches,key=lambda p:len(os.path.normcase(os.path.abspath(p)))) if matches else None
 def rows(self):
  roots=self.roots();hidden=self.ignored()
  with self.store.connect() as c:hidden.update(r[0] for r in c.execute('SELECT path FROM library_presence WHERE present=0'))
  with self.store.connect() as c:individual={r[0] for r in c.execute('SELECT path FROM personal_files')}
  return [r for r in self.store.rows() if r['path'] not in hidden and (r['path'] in individual or any(self.indexed_under(r['path'],root) for root in roots))]
 def add_files(self,paths,context=None):
  selected=[]
  for value in paths:
   path=Path(value).expanduser().resolve()
   if path.is_file() and path.suffix.lower() in MEDIA and not path.name.startswith('.') and not path.is_relative_to(self.store.root):selected.append(str(path))
  if not selected:return []
  self.store.register_paths(selected,'')
  with self.store.connect() as c:
   c.executemany('INSERT OR IGNORE INTO personal_files VALUES(?)',[(p,) for p in selected])
   c.executemany('DELETE FROM library_hidden WHERE path=?',[(p,) for p in selected])
   c.executemany('DELETE FROM library_presence WHERE path=? AND present=0',[(p,) for p in selected])
   if context is not None:
    encoded=json.dumps(normalize(context),ensure_ascii=False)
    c.executemany('UPDATE assets SET project_context=?,vector=NULL,vector_model=\'\' WHERE path=?',[(encoded,p) for p in selected])
  return selected
 def due(self,now=None):
  now=time.time() if now is None else now
  return [r for r in self.roots() if r['scheduled'] and now-r['last_attempt']>=(60 if r['message'].startswith('离线') else r['interval'])]
 def status(self,root,message,completed=False):
  now=time.time()
  with self.store.connect() as c:
   c.execute('UPDATE watch_roots SET message=?,last_attempt=? WHERE path=?',(message,now,root))
   if completed:c.execute('UPDATE watch_roots SET last_scan=? WHERE path=?',(now,root))
 def inventory(self,folder,gate=lambda:None,on_item=lambda path,stat:None):
  root=next((r for r in self.roots() if r['path']==folder),None)
  if root is None:raise ValueError('请先添加工作素材目录')
  if not still_same_share(root,fresh=True) or not Path(folder).is_dir():return None
  found={}
  for base,dirs,files in os.walk(folder,followlinks=False,onerror=lambda e:(_ for _ in ()).throw(e)):
   gate();dirs[:]=sorted(d for d in dirs if not d.startswith('.') and not Path(base,d).is_symlink() and self.indexed_under(Path(base,d),root))
   for name in sorted(files):
    gate();p=Path(base,name)
    if name.startswith('.') or p.suffix.lower() not in MEDIA or p.is_symlink() or not self.indexed_under(p,root):continue
    try:st=p.stat()
    except FileNotFoundError:continue
    value=(st.st_size,st.st_mtime_ns,st.st_dev,st.st_ino);found[str(p)]=value;on_item(str(p),value)
  return found
 def changes(self,folder,gate=lambda:None):
  found=self.inventory(folder,gate)
  if found is None:return dict(root=folder,offline=True,total=0,signature=None)
  root=dict(path=folder);known={r['path']:r for r in self.store.rows() if self.indexed_under(r['path'],root)}
  with self.store.connect() as c:absent={r[0] for r in c.execute('SELECT path FROM library_presence WHERE present=0')}
  added=sum(p not in known or p in absent for p in found)
  changed=sum(p in known and p not in absent and (known[p]['size'],known[p]['mtime'])!=v[:2] for p,v in found.items())
  removed=sum(p not in found and p not in absent for p in known)
  pending=sum(p in known and known[p]['status']!='ready' for p in found)
  return dict(root=folder,offline=False,added=added,changed=changed,removed=removed,pending=pending,total=added+changed+removed+pending,signature=tuple(sorted(found.items())))
 def discover(self,folder,limit=0,gate=lambda:None,progress=lambda s:None,on_batch=lambda paths:None):
  # Publish small committed batches while walking. Absence is committed only after
  # the entire walk succeeds, so an unplugged disk never looks like deletion.
  hidden=self.ignored();paths=[];pending=[];last_flush=time.monotonic();roots=self.roots();contexts={r['path']:r.get('project_context') or '{}' for r in roots}
  with self.store.connect() as c:
   known={r['path']:dict(r) for r in c.execute('SELECT * FROM assets')}
   identities={r['path']:(r['device'],r['inode']) for r in c.execute('SELECT * FROM library_presence')}
   overrides={r['asset_id']:r['context'] for r in c.execute('SELECT * FROM personal_contexts')}
  by_identity={}
  for old,r in known.items():
   if not self.indexed_under(old,dict(path=folder)):continue
   device,inode=identities.get(old,(None,None))
   if inode:by_identity.setdefault((device,inode,r['size'],r['mtime']),[]).append(old)
  def flush():
   nonlocal last_flush
   if not pending:return
   batch=list(pending);pending.clear()
   with self.store.connect() as c:
    for p,(size,mtime,device,inode) in batch:
     project_context=overrides.get(known.get(p,{}).get('id'),contexts.get(self.owner(p,roots),'{}'))
     candidates=[old for old in by_identity.get((device,inode,size,mtime),[]) if old!=p and not Path(old).exists()]
     if p not in known and len(candidates)==1:
      old=candidates[0]
      c.execute('UPDATE assets SET path=?,library=? WHERE path=?',(p,str(Path(p).parent),old));c.execute('DELETE FROM library_presence WHERE path=?',(old,));c.execute('UPDATE library_hidden SET path=? WHERE path=?',(p,old));known[p]=known.pop(old);by_identity[(device,inode,size,mtime)].remove(old)
     if p in known:
      if normalize(project_context)!=normalize(known[p].get('project_context')):
       c.execute("UPDATE assets SET project_context=?,vector=NULL,vector_model='' WHERE path=?",(project_context,p))
      if (known[p]['size'],known[p]['mtime'])!=(size,mtime):
       c.execute("UPDATE assets SET size=?,mtime=?,status='pending',ai_status='pending',ai_tags='[]',description='',ai_summary='',audio_status='pending',audio_error='',audio_summary='',audio_description='[]',meta='{}',thumb=NULL,frames='[]',vector=NULL,vector_model='',error='',ai_error='' WHERE path=?",(size,mtime,p))
     else:
      c.execute('INSERT OR IGNORE INTO assets(path,library,size,mtime,kind,project_context) VALUES(?,?,?,?,?,?)',(p,str(Path(p).parent),size,mtime,'image' if Path(p).suffix.lower() in IMAGES else 'video',project_context))
     c.execute('INSERT OR REPLACE INTO library_presence VALUES(?,1,?,?)',(p,device,inode))
   last_flush=time.monotonic();on_batch([p for p,_ in batch]);progress(f'已发现 {len(paths)} 个素材')
  def discovered(p,value):
   if p in hidden or (limit and len(paths)>=limit):return
   paths.append(p);pending.append((p,value))
   if len(paths)==1 or len(pending)>=12 or time.monotonic()-last_flush>=.12:flush()
  try:found=self.inventory(folder,gate,discovered);flush()
  except Exception as error:self.status(folder,'扫描未完成 · '+str(error)[:120]);raise
  if found is None:self.status(folder,'离线 · 等待硬盘重新连接');return None
  missing={p:r for p,r in known.items() if self.indexed_under(p,dict(path=folder)) and p not in found}
  # Commit absence only after a complete, successful inventory; keep all historical metadata.
  if not limit:
   gate()
   current=next((r for r in self.roots() if r['path']==folder),None)
   if not current or not still_same_share(current,fresh=True) or not Path(folder).is_dir():self.status(folder,'离线 · 等待 NAS 或硬盘重新连接');return None
   with self.store.connect() as c:
    for p in missing:c.execute('INSERT INTO library_presence(path,present) VALUES(?,0) ON CONFLICT(path) DO UPDATE SET present=0',(p,))
  self.status(folder,f'扫描完成 · {len(paths)} 项',True);return paths
