"""Local, user-supplied face reference images for experimental matching."""
import base64, hashlib, io, json, uuid, tempfile, subprocess, sys, shutil, re
from pathlib import Path
from PIL import Image, ImageOps

SETTING='people_reference_v1'

class PeopleReferences:
    def __init__(self,store):
        self.store=store
        self.directory=store.root/'people-references'
        self.setting=SETTING
        self.max_name=60
        self.kind='人物'

    def list(self):
        try: entries=json.loads(self.store.setting(self.setting,'[]'))
        except (TypeError,ValueError):return []
        return [e for e in entries if isinstance(e,dict) and e.get('id') and e.get('name') and isinstance(e.get('images'),list)]

    def summary(self):
        return [{'id':e['id'],'name':e['name'],'count':len(e['images'])} for e in self.list()]

    def add(self,name,paths):
        name=str(name or '').strip()
        if not name or len(name)>self.max_name:raise ValueError(f'请输入 1 至 {self.max_name} 个字符的{self.kind}名称')
        if not paths:raise ValueError(f'请选择{self.kind}照片')
        entries=self.list();person=next((p for p in entries if p['name']==name),None)
        if person is None:person={'id':uuid.uuid4().hex,'name':name,'images':[]};entries.append(person)
        dest=self.directory/person['id'];dest.mkdir(parents=True,exist_ok=True)
        for source in paths:
            source=Path(source)
            if not source.is_file():raise ValueError('无法读取所选照片')
            try:
                with Image.open(source) as im:image=ImageOps.exif_transpose(im).convert('RGB')
            except Exception:
                if sys.platform!='darwin' or source.suffix.lower() not in ('.heic','.heif'):raise ValueError(f'无法读取{self.kind}照片，请使用 JPG、PNG 或 HEIC')
                with tempfile.TemporaryDirectory() as directory:
                    converted=Path(directory)/'reference.jpg'
                    subprocess.run(['/usr/bin/sips','-s','format','jpeg',str(source),'--out',str(converted)],check=True,capture_output=True)
                    with Image.open(converted) as im:image=ImageOps.exif_transpose(im).convert('RGB')
            image.thumbnail((512,512));out=io.BytesIO();image.save(out,format='JPEG',quality=88)
            data=out.getvalue();digest=hashlib.sha256(data).hexdigest()
            target=dest/(digest+'.jpg')
            if not target.exists():target.write_bytes(data)
            if digest not in person['images']:person['images'].append(digest)
        self.store.set_setting(self.setting,json.dumps(entries,ensure_ascii=False))

    def remove(self,person_id):
        entries=self.list()
        if not any(e['id']==person_id for e in entries):return
        self.store.set_setting(self.setting,json.dumps([e for e in entries if e['id']!=person_id],ensure_ascii=False))
        # Only delete our generated copies; never delete the user's originals.
        if re.fullmatch(r'[0-9a-f]{32}',person_id):shutil.rmtree(self.directory/person_id,ignore_errors=True)

    def load(self):
        """Load once per analysis queue; local loopback only, no remote upload."""
        result=[]
        for person in self.list():
            for digest in person['images']:
                path=self.directory/person['id']/(digest+'.jpg')
                try:data=path.read_bytes()
                except OSError:continue
                if hashlib.sha256(data).hexdigest()!=digest:continue
                result.append({'name':person['name'],'digest':digest,'image':base64.b64encode(data).decode('ascii')})
        return result
