"""Explicit project membership operations. Never removes or writes original files."""
from pathlib import Path
from .core import MEDIA
from .resolve_adapter import connect,normalize

def operate(project_key,action,paths=None,media_id=None):
 resolve,project=connect()
 if project.GetUniqueId()!=project_key or resolve.GetCurrentPage()!='edit':raise ValueError('项目或页面已改变，请回到原项目重试')
 pool=project.GetMediaPool()
 def walk(folder):
  for clip in folder.GetClipList() or []:yield clip
  for child in folder.GetSubFolderList() or []:yield from walk(child)
 clips=list(walk(pool.GetRootFolder()))
 if action=='import':
  if not isinstance(paths,list) or not 1<=len(paths)<=100:raise ValueError('一次最多拖入 100 个视频或图片文件')
  wanted=[]
  for raw in paths:
   p=Path(raw).resolve(strict=True)
   if not p.is_file() or p.suffix.lower() not in MEDIA:raise ValueError('请拖入可读取的视频或图片文件')
   if str(p) not in wanted:wanted.append(str(p))
  existing={normalize(c.GetClipProperty('File Path')) for c in clips if c.GetClipProperty('File Path')}
  pending=[p for p in wanted if normalize(p) not in existing]
  if resolve.GetProjectManager().GetCurrentProject().GetUniqueId()!=project_key:raise ValueError('项目刚刚切换，未导入')
  added=pool.ImportMedia(pending) if pending else []
  actual={normalize(c.GetClipProperty('File Path')) for c in added or [] if c.GetClipProperty('File Path')}
  if any(normalize(p) not in actual for p in pending):raise ValueError('部分素材未能确认导入，请等待同步后检查媒体池')
  return {'imported':len(added or []),'existing':len(wanted)-len(pending)}
 if action!='remove':raise ValueError('未知媒体池操作')
 target=next((c for c in clips if (c.GetUniqueId() or c.GetMediaId())==media_id),None)
 if target is None:raise ValueError('素材已不在当前项目中')
 # Never silently remove a clip that contributes to an edit, including nested sources.
 for index in range(1,project.GetTimelineCount()+1):
  timeline=project.GetTimelineByIndex(index)
  for kind in ('video','audio'):
   for track in range(1,timeline.GetTrackCount(kind)+1):
    for item in timeline.GetItemListInTrack(kind,track) or []:
     source=item.GetMediaPoolItem()
     if source is None:continue
     if (source.GetUniqueId() or source.GetMediaId())==media_id:raise ValueError('素材已被时间线使用，请在达芬奇中处理移除')
     source_type=str((source.GetClipProperty() or {}).get('Type','')).lower()
     if any(t in source_type for t in ('compound','multicam','timeline','复合','多机位','时间线')):raise ValueError('项目含嵌套来源，无法确认引用，请在达芬奇中处理移除')
 if resolve.GetProjectManager().GetCurrentProject().GetUniqueId()!=project_key:raise ValueError('项目刚刚切换，未移除')
 if not pool.DeleteClips([target]):raise ValueError('达芬奇未接受移除请求')
 if any((c.GetUniqueId() or c.GetMediaId())==media_id for c in walk(pool.GetRootFolder())):raise ValueError('尚未确认移除结果，请等待同步')
 return {'removed':True}
