"""Report and manage derived local data without touching the original media."""
import hashlib,json,os,re,shutil,time
from pathlib import Path
from .project_context import normalize

def directory_bytes(root):
 root=Path(root)
 if not root.exists():return 0
 total=0
 for base,dirs,files in os.walk(root,followlinks=False):
  dirs[:]=[name for name in dirs if not Path(base,name).is_symlink()]
  for name in files:
   try:
    path=Path(base,name)
    if not path.is_symlink():total+=path.stat().st_size
   except OSError:pass
 return total

def project_key(row):
 context=normalize(row.get('project_context',''))
 identity=[row.get('library',''),context.get('project','')]
 return hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode()).hexdigest()

def overview(store):
 rows=store.rows();groups={}
 with store.connect() as c:
  checkpoint={int(r[0]):int(r[1] or 0) for r in c.execute('SELECT asset_id,SUM(length(CAST(frame_data AS BLOB))) FROM analysis_checkpoints GROUP BY asset_id')}
  tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  audio_checkpoint={int(r[0]):int(r[1] or 0) for r in c.execute('SELECT asset_id,SUM(length(CAST(text AS BLOB))) FROM audio_checkpoints GROUP BY asset_id')} if 'audio_checkpoints' in tables else {}
 for row in rows:
  context=normalize(row.get('project_context',''));key=project_key(row)
  group=groups.setdefault(key,dict(id=key,name=context.get('project') or Path(row.get('library','')).name or '未命名素材集',folder=row.get('library',''),count=0,bytes=0))
  group['count']+=1
  fields=('description','ai_summary','ai_tags','vector','audio_description','audio_summary')
  group['bytes']+=sum(len(str(row.get(field) or '').encode('utf-8')) for field in fields)+checkpoint.get(row['id'],0)+audio_checkpoint.get(row['id'],0)
 root=store.root
 def size(path):
  try:return path.stat().st_size if path.is_file() else 0
  except OSError:return 0
 return dict(root=str(root),database=sum(size(root/name) for name in ('library.sqlite','library.sqlite-wal','library.sqlite-shm')),preview=sum(size(root/name) for name in ('preview-cache.sqlite','preview-cache.sqlite-wal','preview-cache.sqlite-shm')),playback=directory_bytes(root/'preview-media'),thumbnails=directory_bytes(root/'cache'),models=directory_bytes(root/'models')+directory_bytes(root/'audio-model-qwen2-4bit'),audioRuntime=directory_bytes(root/'audio-runtime'),references=directory_bytes(root/'people-references')+directory_bytes(root/'team-product-references')+directory_bytes(root/'project-references'),limit=int(store.setting('preview_cache_mb','2048')),projects=sorted(groups.values(),key=lambda g:(-g['bytes'],g['name'])))

def clear_project_analysis(store,key):
 rows=[r for r in store.rows() if project_key(r)==key]
 if not rows:raise ValueError('没有找到这个项目，请刷新后重试')
 ids=[r['id'] for r in rows];marks=','.join('?' for _ in ids)
 with store.connect() as c:
  columns={r[1] for r in c.execute('PRAGMA table_info(assets)')}
  fields="ai_status='pending',ai_error='',ai_tags='[]',description='',ai_summary='',ai_model='',ai_profile='',vector=NULL,vector_model=''"
  for col,value in (('audio_status',"'pending'"),('audio_error',"''"),('audio_summary',"''"),('audio_description',"'[]'")):
   if col in columns:fields+=','+col+'='+value
  c.execute('UPDATE assets SET '+fields+' WHERE id IN ('+marks+')',ids)
  c.execute('DELETE FROM analysis_checkpoints WHERE asset_id IN ('+marks+')',ids)
  tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if 'audio_checkpoints' in tables:c.execute('DELETE FROM audio_checkpoints WHERE asset_id IN ('+marks+')',ids)
 return len(ids)

def clear_thumbnail_cache(store):
 """Only remove FrameShelf-generated hashed directories; retain analysis and originals."""
 root=store.root/'cache';removed=0
 if root.is_dir():
  for child in root.iterdir():
   if re.fullmatch(r'[0-9a-f]{24}',child.name) and child.is_dir() and not child.is_symlink():
    shutil.rmtree(child);removed+=1
 with store.connect() as c:
  c.execute("UPDATE assets SET thumb=NULL,frames='[]',status='pending',error='' WHERE thumb LIKE ?",(str(root)+'/%',))
 return removed
