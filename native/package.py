"""Assemble the native frontend and frozen local core into one Mac app."""
from pathlib import Path
import sys,plistlib,subprocess,shutil
bundle=Path(sys.argv[1]).resolve();root=Path(__file__).resolve().parent.parent;mac=bundle/'Contents/MacOS'
subprocess.run(['xcrun','swiftc','-parse-as-library','-swift-version','5','-target','arm64-apple-macos26.0','-O',str(root/'native/FrameShelf.swift'),str(root/'native/Shockwave.swift'),str(root/'native/Marquee.swift'),'-o',str(mac/'FrameShelf')],check=True)
p=bundle/'Contents/Info.plist';d=plistlib.loads(p.read_bytes());d.update(CFBundleExecutable='FrameShelf',CFBundleIdentifier='local.frameshelf.personal',CFBundleName='FrameShelf 个人版',CFBundleDisplayName='FrameShelf 个人版',CFBundleShortVersionString='0.39.1',CFBundleVersion='3910',NSPrincipalClass='NSApplication',LSMinimumSystemVersion='26.0',NSHighResolutionCapable=True,CFBundleDevelopmentRegion='zh_CN',CFBundleLocalizations=['zh-Hans','en'],NSRemovableVolumesUsageDescription='读取你选择的素材文件夹，生成本地索引和预览，不修改原文件。',NSDocumentsFolderUsageDescription='读取你选择的素材并保存本地索引。',NSNetworkVolumesUsageDescription='读取你选择的 NAS 共享文件夹并建立本地素材索引，不修改原文件。');d.pop('LSUIElement',None);p.write_bytes(plistlib.dumps(d))
resources=bundle/'Contents/Resources';resources.mkdir(exist_ok=True)
shutil.copy2(root/'frameshelf/audio_worker.py',resources/'audio-worker.py')
subprocess.run(['xcrun','swiftc','-O','-target','arm64-apple-macos26.0',str(root/'native/AudioClassifier.swift'),'-o',str(resources/'FrameShelfSoundClassifier')],check=True)
worker=root/'dist/face-worker/FrameShelfFaceWorker'
if not (worker/'FrameShelfFaceWorker').is_file():raise RuntimeError('缺少人物参考比对组件，请先运行 build-mac.sh')
destination=bundle/'Contents/Resources/face_worker'
if destination.exists():shutil.rmtree(destination)
shutil.copytree(worker,destination,symlinks=True)
link=bundle/'Contents/Frameworks/face_worker'
if link.is_symlink() or link.is_file():link.unlink()
elif link.exists():shutil.rmtree(link)
link.symlink_to('../Resources/face_worker',target_is_directory=True)
subprocess.run(['xattr','-cr',str(bundle)],check=True);subprocess.run(['codesign','--force','--deep','--sign','-',str(bundle)],check=True);subprocess.run(['codesign','--verify','--deep','--strict',str(bundle)],check=True)
