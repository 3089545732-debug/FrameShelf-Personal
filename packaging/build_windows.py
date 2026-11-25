"""Build a personal Windows installer from architecture-specific vendor inputs.

Run under a matching or Windows-emulated Python on Windows. Large vendor
runtimes are external inputs; no user library is ever copied by this script.
"""
from pathlib import Path
import argparse,subprocess,sys,shutil,zipfile,struct
root=Path(__file__).resolve().parents[1];p=argparse.ArgumentParser();p.add_argument('--arch',choices=['arm64','x64'],required=True);p.add_argument('--python-zip',type=Path,required=True);p.add_argument('--runtime-dir',type=Path,required=True);p.add_argument('--nsis',type=Path);p.add_argument('--prepare-only',action='store_true');p.add_argument('--stage',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
if args.stage.exists() and any(args.stage.iterdir()):raise ValueError('Use a new empty staging directory')
args.stage.mkdir(parents=True,exist_ok=True);stage=args.stage.resolve();expected=0xaa64 if args.arch=='arm64' else 0x8664
def extract(archive,destination):
 with zipfile.ZipFile(archive) as z:
  for name in z.namelist():
   target=(destination/name).resolve()
   if not target.is_relative_to(destination.resolve()):raise ValueError('Unsafe archive path')
  z.extractall(destination)
extract(args.python_zip,stage);(stage/'python313._pth').write_text('python313.zip\n.\nLib/site-packages\nimport site\n')
wheels=stage.parent/(stage.name+'-wheels');wheels.mkdir(exist_ok=True)
subprocess.run([sys.executable,'-m','pip','download','--only-binary=:all:','--platform','win_arm64' if args.arch=='arm64' else 'win_amd64','--python-version','313','--implementation','cp','--abi','cp313','--dest',str(wheels),'-r',str(root/'requirements-windows.txt')],check=True)
site=stage/'Lib/site-packages';site.mkdir(parents=True,exist_ok=True)
for wheel in wheels.glob('*.whl'):extract(wheel,site)
for name in ['frameshelf','face_models','resources','sound_model','licenses']:shutil.copytree(root/name,stage/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
shutil.copytree(root/'native/search_model',stage/'search_model');shutil.copytree(args.runtime_dir,stage/'bin/windows')
for name in ['LICENSE','ATTRIBUTION.md','face_worker.py']:shutil.copy2(root/name,stage/name)
(stage/'FrameShelf.pyw').write_text('from frameshelf.windows_desktop import main\nmain()\n')
for path in (site/'PySide6').glob('*runtime*.dll'):shutil.copy2(path,stage/path.name)
for path in (site/'PySide6').glob('msvcp*.dll'):shutil.copy2(path,stage/path.name)
for name in ['python.exe','pythonw.exe','python313.dll','bin/windows/ffmpeg.exe','bin/windows/ffprobe.exe','bin/windows/ollama.exe','Lib/site-packages/PySide6/Qt6Core.dll','Lib/site-packages/onnxruntime/capi/onnxruntime_pybind11_state.pyd','Lib/site-packages/cv2/cv2.pyd']:
 with (stage/name).open('rb') as f:
  f.seek(0x3c);offset=int.from_bytes(f.read(4),'little');f.seek(offset+4);actual=int.from_bytes(f.read(2),'little')
 if actual!=expected:raise ValueError('Wrong architecture: '+name)
if not args.prepare_only:
 if not args.nsis:raise ValueError('--nsis is required to compile an installer')
 subprocess.run([sys.executable,str(root/'packaging/compile_installer.py'),'--stage',str(stage),'--arch',args.arch,'--nsis',str(args.nsis),'--output',str(args.output)],check=True)
else:print('Prepared application: '+str(stage))
