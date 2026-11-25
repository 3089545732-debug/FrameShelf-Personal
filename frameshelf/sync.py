"""Read-only Resolve reconciliation. Snapshots are isolated from the UI process."""
import json,sys,subprocess,threading,time,os,hashlib
from pathlib import Path
from .core import MEDIA,IMAGES,Pipeline
def is_source_media(entry):
    kind=str(entry.get('source_type','')).lower()
    if any(word in kind for word in ('复合','时间线','compound','timeline','multicam','多机位','生成器','generator')):return False
    return bool(entry.get('path'))

class ResolveSync:
    def __init__(self,store):
        self.store=store;self.stop=threading.Event();self.trigger=threading.Event();self.lock=threading.Lock()
        self.state={'connected':False,'project':'等待连接达芬奇','count':0,'message':'启动后自动同步','updated':0}
        with store.connect() as c:c.executescript('''CREATE TABLE IF NOT EXISTS resolve_entries(id INTEGER PRIMARY KEY,project_key TEXT,media_id TEXT,payload TEXT,UNIQUE(project_key,media_id));''')
    def snapshot(self):
        cmd=[sys.executable,'--resolve-snapshot'] if getattr(sys,'frozen',False) else [sys.executable,'-m','frameshelf.snapshot']
        result=subprocess.run(cmd,capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        raw=result.stdout.decode('utf-8',errors='replace')
        if result.returncode:raise RuntimeError(result.stderr.decode('utf-8',errors='replace')[-250:] or '无法读取达芬奇，请确认 Studio 已打开且脚本权限为 Local')
        return json.loads(raw.split('FRAMESHELF_SNAPSHOT:')[-1])
    def reconcile(self,snapshot):
        key=snapshot['project_key'];raw_clips=snapshot['clips'];clips=[e for e in raw_clips if is_source_media(e)]
        if not key or not isinstance(clips,list):raise ValueError('无效快照')
        self.store.register_paths([e['path'] for e in clips if e.get('path')],snapshot['project'])
        with self.store.connect() as c:
            ids=[]
            for entry in clips:
                ident=str(entry['media_id']);ids.append(ident)
                c.execute('INSERT INTO resolve_entries(project_key,media_id,payload) VALUES(?,?,?) ON CONFLICT(project_key,media_id) DO UPDATE SET payload=excluded.payload',(key,ident,json.dumps(entry,ensure_ascii=False)))
            # Atomic replacement removes membership, never media or cached annotations.
            existing=c.execute('SELECT media_id FROM resolve_entries WHERE project_key=?',(key,)).fetchall()
            wanted=set(ids)
            for r in existing:
                if r[0] not in wanted:c.execute('DELETE FROM resolve_entries WHERE project_key=? AND media_id=?',(key,r[0]))
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('resolve_project_key',key))
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('resolve_usage_snapshot',json.dumps(dict(snapshot.get('usage',{}),project_key=key))))
        # Playback telemetry must not rebuild search cards during timeline playback.
        usage_revision={k:v for k,v in snapshot.get('usage',{}).items() if k not in ('playhead','rendering')}
        with self.lock:self.state={'media_names':list(dict.fromkeys(e['name'] for e in clips))[:1000],'page':snapshot.get('page'),'usage':snapshot.get('usage',{}),'connected':True,'project':snapshot['project'],'project_key':key,'count':len(clips),'raw_count':len(raw_clips),'excluded_count':len(raw_clips)-len(clips),'message':'媒体库已同步','updated':time.time(),'revision':hashlib.sha256(json.dumps([clips,usage_revision],sort_keys=True).encode()).hexdigest()}
    def rows(self):
        key=self.store.setting('resolve_project_key');base={r['path']:r for r in self.store.rows()}
        with self.store.connect() as c:entries=c.execute('SELECT * FROM resolve_entries WHERE project_key=? ORDER BY id',(key,)).fetchall()
        with self.lock:connected=self.state.get('connected',False)
        usage=json.loads(self.store.setting('resolve_usage_snapshot','{}'));usage['paths']={os.path.normcase(os.path.realpath(p)):v for p,v in usage.get('paths',{}).items()};known=connected and usage.get('available',False) and usage.get('project_key')==key
        result=[]
        for entry in entries:
            e=json.loads(entry['payload'])
            if not is_source_media(e):continue
            path=str(Path(e['path']).resolve()) if e.get('path') else ''
            row=dict(base.get(path) or {'id':0,'path':path,'meta':'{}','thumb':None,'description':e['name'],'ai_tags':'[]','user_tags':'[]','category':'','favorite':0,'vector':None,'vector_model':'','ai_status':'pending','status':'pending','size':0,'frames':'[]'})
            used=usage.get('paths',{}).get(os.path.normcase(os.path.realpath(path)),0) if known else 0
            row['_usage_known']=bool(known and (used>0 or usage.get('complete',False)));row['_usage_count']=used if row['_usage_known'] else None
            row['_marks']=e.get('marks',{});row['_fps']=e.get('fps','');row['_frames']=e.get('frames','');row['_entry_id']=-entry['id'];row['_name']=e['name'];row['_bin']=e['bin'];row['_type']=e.get('source_type','未知');row['_no_path']=not bool(path)
            row['kind']='image' if Path(path).suffix.lower() in IMAGES else 'video' if Path(path).suffix.lower() in MEDIA else 'other'
            result.append(row)
        return result
    def run(self):
        while not self.stop.is_set():
            if self.store.setting('resolve_sync','1')=='1':
                try:self.reconcile(self.snapshot())
                except Exception as e:
                    with self.lock:self.state.update(connected=False,message=str(e)[:250])
            self.trigger.wait(5);self.trigger.clear()
    def start(self):threading.Thread(target=self.run,daemon=True).start()
