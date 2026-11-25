"""One public macOS app; native UI is an embedded executable, not another app."""
import subprocess,sys
from pathlib import Path

def assistant_executable(executable=None,frozen=None):
    executable=Path(executable or sys.executable)
    frozen=getattr(sys,'frozen',False) if frozen is None else frozen
    contents=executable.parent.parent if frozen else Path('/Applications/FrameShelf.app/Contents')
    helper=contents/'Helpers'/'FrameShelfAssistant'
    if not helper.is_file():raise RuntimeError('FrameShelf 悬浮组件缺失，请重新安装完整应用')
    return helper

def launch_assistant():
    subprocess.Popen([str(assistant_executable())],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
