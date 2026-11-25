"""Disposable derived-JPEG cache. This database never writes to source paths."""
import hashlib,json,sqlite3,time
from contextlib import contextmanager
from pathlib import Path
class DiskAtlasCache:
    def __init__(self,root,budget=2*1024**3):
        self.path=Path(root)/'preview-cache.sqlite';self.budget=budget;self.warning=''
        try:
            with self.connect() as c:c.executescript('PRAGMA auto_vacuum=INCREMENTAL;PRAGMA journal_mode=WAL;CREATE TABLE IF NOT EXISTS atlases(key TEXT PRIMARY KEY,meta TEXT,accessed REAL,bytes INTEGER);CREATE TABLE IF NOT EXISTS frames(key TEXT,frame_key INTEGER,seconds REAL,jpeg BLOB,PRIMARY KEY(key,frame_key));')
        except (sqlite3.Error,OSError):self.warning='预览缓存不可用，请检查本地空间与目录权限'
    @contextmanager
    def connect(self):
        connection=sqlite3.connect(self.path,timeout=10)
        try:
            with connection:yield connection
        finally:connection.close()
    def key(self,signature):return hashlib.sha256(json.dumps(signature).encode()).hexdigest()
    def load(self,signature):
        if self.warning:return None
        key=self.key(signature)
        with self.connect() as c:
            row=c.execute('SELECT meta FROM atlases WHERE key=?',(key,)).fetchone()
            if row is None:return None
            meta=json.loads(row[0]);frames=c.execute('SELECT frame_key,seconds,jpeg FROM frames WHERE key=? ORDER BY seconds',(key,)).fetchall()
            if not frames:return None
            c.execute('UPDATE atlases SET accessed=? WHERE key=?',(time.time(),key))
        return meta,frames
    def save(self,signature,record):
        if self.warning:return False
        frames=list(record['frames']);key=self.key(signature);size=sum(len(f[2]) for f in frames)
        if not frames or size>self.budget:return False
        meta={k:record[k] for k in ['version','duration','rate','coarse']}
        with self.connect() as c:
            c.execute('DELETE FROM frames WHERE key=?',(key,));c.execute('INSERT OR REPLACE INTO atlases VALUES(?,?,?,?)',(key,json.dumps(meta),time.time(),size))
            c.executemany('INSERT INTO frames VALUES(?,?,?,?)',[(key,*frame) for frame in frames]);self.trim(c)
        return True
    def trim(self,c):
        total=c.execute('SELECT COALESCE(SUM(bytes),0) FROM atlases').fetchone()[0]
        for key,size in c.execute('SELECT key,bytes FROM atlases ORDER BY accessed').fetchall():
            if total<=self.budget:break
            c.execute('DELETE FROM frames WHERE key=?',(key,));c.execute('DELETE FROM atlases WHERE key=?',(key,));total-=size
        c.execute('PRAGMA incremental_vacuum')
    def set_budget(self,value):
        self.budget=int(value)
        if self.warning:return
        with self.connect() as c:self.trim(c)
    def stats(self):
        if self.warning:return {'entries':0,'bytes':0,'disk_bytes':0,'limit':self.budget,'warning':self.warning}
        with self.connect() as c:count,size=c.execute('SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM atlases').fetchone()
        return {'entries':count,'bytes':size,'disk_bytes':self.path.stat().st_size,'limit':self.budget,'warning':self.warning}
    def clear(self):
        if self.warning:raise ValueError(self.warning)
        with self.connect() as c:c.executescript('DELETE FROM frames;DELETE FROM atlases;PRAGMA incremental_vacuum;')
