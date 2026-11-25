"""Compile a per-user NSIS installer without its 2 GB uncompressed data limit.

Large Windows GPU payloads are LZMA-zipped first and expanded by the bundled
Python, so both official CUDA variants remain available in one installer.
"""
import argparse,hashlib,os,subprocess,sys,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[1];p=argparse.ArgumentParser();p.add_argument('--stage',type=Path,required=True);p.add_argument('--arch',choices=['arm64','x64'],required=True);p.add_argument('--nsis',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--nsis-dir',type=Path);args=p.parse_args();stage=args.stage.resolve();output=args.output.resolve();output.parent.mkdir(parents=True,exist_ok=True)
for required in ('python.exe','pythonw.exe','python313.zip','FrameShelf.pyw'):
 if not (stage/required).is_file():raise ValueError('Not a prepared application: '+required)
for path in stage.rglob('*'):
 if path.name.startswith('library.sqlite') or path.name in ('people-references','project-references','personal_contexts'):raise ValueError('User data must never be packaged')
check='${IfNot} ${IsNativeARM64}\n MessageBox MB_OK|MB_ICONSTOP "请选择对应电脑架构的安装包。"\n Abort\n ${EndIf}' if args.arch=='arm64' else '${IfNot} ${RunningX64}\n MessageBox MB_OK|MB_ICONSTOP "需要 64 位 Windows。"\n Abort\n ${EndIf}'
script=(root/'packaging/windows-installer.nsi').read_text(encoding='utf-8').replace('@STAGE@',str(stage)).replace('@OUTPUT@',str(output)).replace('@ARCH@',args.arch).replace('@CHECK_ARCH@',check)
files=[x for x in stage.rglob('*') if x.is_file()];total=sum(x.stat().st_size for x in files)
if total>1_800_000_000:
 archive=output.parent/(output.stem+'-payload.zip');temporary=archive.with_suffix('.zip.part')
 with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_LZMA,allowZip64=True) as z:
  for path in sorted(files):
   if path.parent!=stage:z.write(path,path.relative_to(stage).as_posix())
 temporary.replace(archive);top=[x for x in stage.iterdir() if x.is_file()]
 if archive.stat().st_size+sum(x.stat().st_size for x in top)+10*1024**2>=2*1024**3:raise ValueError('Compressed payload exceeds the single-installer limit')
 expander=output.parent/'expand_payload.py';expander.write_text('''from pathlib import Path
import zipfile,traceback,sys
root=Path(__file__).resolve().parent
try:
 with zipfile.ZipFile(root/'payload.zip') as z:
  for name in z.namelist():
   if not (root/name).resolve().is_relative_to(root):raise ValueError('Unsafe bundled path')
  z.extractall(root)
 (root/'payload.zip').unlink()
except Exception:
 (root/'install-extract-error.txt').write_text(traceback.format_exc(),encoding='utf-8')
 sys.exit(1)
''',encoding='utf-8')
 lines=[' File "'+str(path)+'"' for path in sorted(top)]
 lines+=[' File /oname=payload.zip "'+str(archive)+'"',' File /oname=expand_payload.py "'+str(expander)+'"',' ExecWait \'"$INSTDIR\\pythonw.exe" -I "$INSTDIR\\expand_payload.py"\' $0',' ${If} $0 != 0',' MessageBox MB_OK|MB_ICONSTOP "安装解压未完成，请检查磁盘空间后再次运行。"',' Abort',' ${EndIf}',' Delete "$INSTDIR\\expand_payload.py"']
 script=script.replace('SetCompressor /SOLID lzma\nSetCompressorDictSize 32','SetCompressor zlib\nSetCompress off').replace(' File /r "'+str(stage)+'\\*.*"','\n'.join(lines))
script=script.replace(' SetOutPath "$INSTDIR"',' SetOutPath "$INSTDIR"\n FileOpen $0 "$INSTDIR\\.frameshelf-personal-install" w\n FileWrite $0 "FrameShelf Personal"\n FileClose $0',1)
if os.name!='nt':script='\n'.join(line.replace('\\','/') if line.lstrip().startswith(('!define MUI_ICON','!define MUI_UNICON','File /r')) else line for line in script.splitlines())
nsi=output.with_suffix('.nsi');nsi.write_text(script,encoding='utf-8-sig');env=dict(os.environ)
if args.nsis_dir:env['NSISDIR']=str(args.nsis_dir.resolve())
subprocess.run([str(args.nsis),'/V3' if os.name=='nt' else '-V3',str(nsi)],env=env,check=True)
with output.open('rb') as f:print(hashlib.file_digest(f,'sha256').hexdigest()+'  '+output.name)
