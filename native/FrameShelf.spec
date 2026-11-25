from pathlib import Path
import shutil
root=Path(SPECPATH).parent
binaries=[]
for name in ('ffmpeg','ffprobe'):
    executable=shutil.which(name)
    if not executable:raise RuntimeError('构建完整安装包需要 '+name)
    binaries.append((executable,'bin'))
a=Analysis([str(root/'run.py')],pathex=[str(root)],binaries=binaries,datas=[(str(root/'bin'),'bin'),(str(root/'frameshelf/model_catalog.json'),'frameshelf'),(str(root/'frameshelf/cacert.pem'),'frameshelf'),(str(root/'frameshelf/CERTIFI-LICENSE'),'frameshelf'),(str(root/'native/search_model'),'search_model')],hiddenimports=['frameshelf.native_backend','frameshelf.metadata','frameshelf.desktop','frameshelf.library','frameshelf.network_mounts','frameshelf.portable_probe','frameshelf.design','frameshelf.fast_search','frameshelf.semantic_search','frameshelf.people_reference','frameshelf.talking_head','frameshelf.face_matching','frameshelf.project_search','frameshelf.scene_search','frameshelf.description_summary','frameshelf.native_skim','frameshelf.skimming','frameshelf.disk_cache','frameshelf.atlas','frameshelf.indexed_preview','frameshelf.preview','frameshelf.models','frameshelf.secure_download','truststore','truststore._macos','av'],excludes=['PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtPdf','tkinter'],noarchive=False)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='FrameShelfCore',console=False,icon=str(root/'AppIcon.icns'),argv_emulation=False)
coll=COLLECT(exe,a.binaries,a.datas,name='FrameShelf')
app=BUNDLE(coll,name='FrameShelf.app',icon=str(root/'AppIcon.icns'),bundle_identifier='local.frameshelf.desktop')
