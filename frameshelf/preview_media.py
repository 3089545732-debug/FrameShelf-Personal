"""Build compatible, disposable playback copies without modifying source media."""
import hashlib
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from .core import tool


def clear(root):
    folder = Path(root) / 'preview-media'
    if not folder.is_dir() or folder.is_symlink():
        return
    for path in folder.iterdir():
        if re.fullmatch(r'[0-9a-f]{64}\.mp4', path.name) and path.is_file() and not path.is_symlink():
            path.unlink()


def prepare(root, source, limit_mb=2048):
    source = Path(source)
    before = source.stat()
    identity = f'{source.resolve()}\0{before.st_size}\0{before.st_mtime_ns}\0v1'
    key = hashlib.sha256(identity.encode()).hexdigest()
    folder = Path(root) / 'preview-media'
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink():
        raise RuntimeError('视频预览缓存目录不可用，请检查存储位置')
    target = folder / (key + '.mp4')
    if target.is_file() and not target.is_symlink() and target.stat().st_size:
        os.utime(target, None)
        return target
    executable = tool('ffmpeg')
    if not executable:
        raise RuntimeError('缺少视频兼容工具，请重新安装 FrameShelf')
    budget = max(128, int(limit_mb)) * 1024 * 1024
    if before.st_size > budget:
        raise RuntimeError('此视频的兼容预览需要更多缓存空间，请在“存储管理”中提高预览缓存上限')
    cached = [p for p in folder.iterdir() if re.fullmatch(r'[0-9a-f]{64}\.mp4', p.name) and p.is_file() and not p.is_symlink()]
    total = sum(p.stat().st_size for p in cached)
    for path in sorted(cached, key=lambda p: p.stat().st_mtime):
        if total + before.st_size <= budget:
            break
        size = path.stat().st_size
        path.unlink()
        total -= size
    if shutil.disk_usage(folder).free < before.st_size + 64 * 1024 * 1024:
        raise RuntimeError('剩余磁盘空间不足，无法生成兼容预览；原视频和分析结果未受影响')
    temp = folder / (uuid.uuid4().hex + '.tmp.mp4')
    try:
        args = [executable, '-v', 'error', '-nostdin', '-i', str(source), '-map', '0:v:0', '-map', '0:a?', '-c', 'copy', '-movflags', '+faststart', '-y', str(temp)]
        result = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=3600)
        if result.returncode:
            raise RuntimeError('视频无法生成兼容预览：' + result.stderr.decode(errors='replace')[-500:])
        after = source.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise RuntimeError('生成预览时原素材发生变化，请重新选择素材')
        if not temp.is_file() or temp.stat().st_size == 0:
            raise RuntimeError('兼容预览生成失败，请使用外部播放器打开')
        os.replace(temp, target)
        return target
    finally:
        temp.unlink(missing_ok=True)
