"""Resolve Studio adapter. No importing/relinking or changes to media/timelines."""
import os, sys, importlib.util, locale
from pathlib import Path

def connect():
    if sys.platform=='darwin': base=Path('/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting')
    elif os.name=='nt': base=Path(os.environ.get('PROGRAMDATA','C:/ProgramData'))/'Blackmagic Design/DaVinci Resolve/Support/Developer/Scripting'
    else: base=Path('/opt/resolve/Developer/Scripting')
    module=Path(os.environ.get('RESOLVE_SCRIPT_API',str(base)))/'Modules/DaVinciResolveScript.py'
    if not module.exists(): raise RuntimeError('未找到达芬奇官方脚本 SDK，请安装 Resolve Studio')
    spec=importlib.util.spec_from_file_location('DaVinciResolveScript',module); api=importlib.util.module_from_spec(spec); spec.loader.exec_module(api)
    api=sys.modules.get('DaVinciResolveScript',api)
    # The vendor module resets the process locale; keep Chinese paths usable.
    try: locale.setlocale(locale.LC_CTYPE,'en_US.UTF-8' if os.name!='nt' else '')
    except locale.Error: pass
    resolve=api.scriptapp('Resolve')
    if not resolve: raise RuntimeError('无法连接 Resolve Studio。请打开达芬奇，并在设置中将 External scripting using 设为 Local')
    project=resolve.GetProjectManager().GetCurrentProject()
    if not project: raise RuntimeError('达芬奇当前没有打开工程')
    return resolve,project

def normalize(path):return os.path.normcase(os.path.realpath(path))

def walk(folder):
    for clip in folder.GetClipList() or []:
        path=clip.GetClipProperty('File Path')
        if path: yield folder,clip,path
    for child in folder.GetSubFolderList() or []:yield from walk(child)

def normalize_marks(value):
    if not isinstance(value,dict):return {}
    result={}
    for channel in ('video','audio'):
        source=value.get(channel,{})
        if not isinstance(source,dict):continue
        mark={}
        for name in ('in','out'):
            v=source.get(name)
            if v is None or isinstance(v,bool):continue
            try:
                i=int(v)
                if i>=0 and float(v)==i:mark[name]=i
            except (ValueError,TypeError,OverflowError):pass
        if mark:result[channel]=mark
    return result

def timeline_usage(project):
    """Read only. Linked A/V is one use; nested/unknown sources are never labelled unused."""
    empty={'available':False,'complete':False,'timeline_id':'','name':'','counts':{},'paths':{},'playhead':None,'rendering':None}
    try:
        rendering=project.IsRenderingInProgress()
        if isinstance(rendering,bool):empty['rendering']=rendering
        timeline=project.GetCurrentTimeline()
        if timeline is None:return empty
        key=timeline.GetUniqueId();name=timeline.GetName()
        if not isinstance(key,str) or not key:return empty
        counts={};paths={};videos=set();video_items={};audios=set();complete=True
        def source(item):
            pool=item.GetMediaPoolItem()
            if pool is None:return None
            props=pool.GetClipProperty() or {};path=props.get('File Path','');kind=str(props.get('Type','')).lower()
            if not path or any(t in kind for t in ['compound','timeline','multicam','复合','时间线','多机位']):return None
            ident=pool.GetUniqueId() or pool.GetMediaId()
            if not isinstance(ident,str) or not ident:return None
            signature=(normalize(path),str(item.GetStart()),str(item.GetEnd()),str(item.GetSourceStartFrame()))
            return ident,normalize(path),signature
        for kind in ('video','audio'):
            count=timeline.GetTrackCount(kind)
            if type(count) is not int or count<0:raise ValueError('无法读取轨道')
            for track in range(1,count+1):
                for item in timeline.GetItemListInTrack(kind,track) or []:
                    entry=source(item)
                    if entry is None:complete=False;continue
                    ident,path,signature=entry
                    if kind=='audio':
                        try:linked=item.GetLinkedItems() or []
                        except Exception:linked=[]
                        if isinstance(linked,list) and any(video_items.get(part.GetUniqueId())==path for part in linked):continue
                        if signature in videos or signature in audios:continue
                        audios.add(signature)
                    else:
                        videos.add(signature);item_key=item.GetUniqueId()
                        if isinstance(item_key,str):video_items[item_key]=path
                    counts[ident]=counts.get(ident,0)+1;paths[path]=paths.get(path,0)+1
        current=project.GetCurrentTimeline()
        if current is None or current.GetUniqueId()!=key:return empty
        playhead=timeline.GetCurrentTimecode()
        return dict(empty,available=True,complete=complete,timeline_id=key,name=name if isinstance(name,str) else '',counts=counts,paths=paths,playhead=playhead if isinstance(playhead,str) else None)
    except Exception:return empty

def inventory():
    resolve,p=connect(); key=p.GetUniqueId(); rows=[]
    if not key:raise RuntimeError('无法读取工程唯一 ID，未覆盖已有同步结果')
    def collect(folder,parents):
        chain=parents+[folder.GetName()]
        for i,clip in enumerate(folder.GetClipList() or []):
            props=clip.GetClipProperty() or {}
            marks=clip.GetMarkInOut() if callable(getattr(clip,'GetMarkInOut',None)) else {}
            marks=normalize_marks(marks)
            rows.append({'path':props.get('File Path') or '', 'name':clip.GetName(),
                'media_id':clip.GetUniqueId() or clip.GetMediaId() or str(folder.GetUniqueId())+':'+str(i),
                'bin':' / '.join(chain),'source_type':props.get('Type','未知'),'marks':marks,'fps':props.get('FPS',''),'frames':props.get('Frames','')})
        for child in folder.GetSubFolderList() or []:collect(child,chain)
    collect(p.GetMediaPool().GetRootFolder(),[])
    usage=timeline_usage(p)
    current=resolve.GetProjectManager().GetCurrentProject()
    if not current or current.GetUniqueId()!=key:raise RuntimeError('遍历时工程已切换，下次重试')
    return {'project':p.GetName(),'project_key':key,'clips':rows,'usage':usage,'page':resolve.GetCurrentPage(),'version':resolve.GetVersionString()}

def locate(path, expected_project=''):
    resolve,p=connect()
    if expected_project and p.GetName()!=expected_project:raise RuntimeError('达芬奇已切换工程，请重新读取当前素材池')
    pool=p.GetMediaPool(); matches=[(f,c) for f,c,source in walk(pool.GetRootFolder()) if normalize(source)==normalize(path)]
    if not matches: raise RuntimeError('该文件未出现在当前工程素材池中；不会重复导入。请先读取当前工程素材池')
    folder,clip=matches[0]
    if not resolve.OpenPage('edit'): raise RuntimeError('无法切换到剪辑页面')
    if not pool.SetCurrentFolder(folder):raise RuntimeError('无法显示素材箱')
    if not pool.SetSelectedClip(clip): raise RuntimeError('当前达芬奇版本无法选中素材（需要 SetSelectedClip 接口）')
    selected=pool.GetSelectedClips() or []
    if clip.GetMediaId() not in [c.GetMediaId() for c in selected]:raise RuntimeError('已调用选择接口，但未能确认选中结果')
    return {'project':p.GetName(),'bin':folder.GetName(),'clip':clip.GetName(),'media_id':clip.GetMediaId(),'matches':len(matches),'selected':True}

def locate_entry(project_key,media_id,source=False):
    resolve,p=connect()
    if p.GetUniqueId()!=project_key:raise RuntimeError('当前工程已切换，请等待同步后重试')
    def find(folder):
        for clip in folder.GetClipList() or []:
            if (clip.GetUniqueId() or clip.GetMediaId())==media_id:return folder,clip
        for child in folder.GetSubFolderList() or []:
            result=find(child)
            if result:return result
    found=find(p.GetMediaPool().GetRootFolder())
    if not found:raise RuntimeError('该条目已从媒体库移除')
    folder,clip=found;pool=p.GetMediaPool()
    if source and resolve.GetCurrentPage()!='edit':raise RuntimeError('请先切换到达芬奇剪辑页面')
    if not source and not resolve.OpenPage('edit'):raise RuntimeError('无法切换剪辑页面')
    current=resolve.GetProjectManager().GetCurrentProject()
    if current is None or current.GetUniqueId()!=project_key:raise RuntimeError('工程已切换，未执行选择')
    if not pool.SetCurrentFolder(folder) or not pool.SetSelectedClip(clip):raise RuntimeError('达芬奇没有接受选中请求')
    selected=pool.GetSelectedClips() or []
    if len(selected)!=1 or (selected[0].GetUniqueId() or selected[0].GetMediaId())!=media_id:raise RuntimeError('无法确认选中素材，未请求预览')
    return {'selected':True,'name':clip.GetName(),'unique_name':sum(c.GetName()==clip.GetName() for c in folder.GetClipList() or [])==1,'project_key':project_key}


def range_operation(project_key,media_id,action,mark_in=None,mark_out=None,expected=None):
    resolve,p=connect()
    if p.GetUniqueId()!=project_key:raise RuntimeError('工程已切换，请等待同步后重试')
    def find(folder):
        for clip in folder.GetClipList() or []:
            if (clip.GetUniqueId() or clip.GetMediaId())==media_id:return clip
        for child in folder.GetSubFolderList() or []:
            result=find(child)
            if result:return result
    clip=find(p.GetMediaPool().GetRootFolder())
    if clip is None:raise RuntimeError('素材已从媒体库移除')
    if not callable(getattr(clip,'GetMarkInOut',None)):raise RuntimeError('当前达芬奇版本不支持素材范围接口')
    before=normalize_marks(clip.GetMarkInOut())
    if expected is not None and before!=expected:raise RuntimeError('达芬奇中的入出点刚刚改变，已保留达芬奇最新范围；请刷新后重试')
    if action=='read':return {'marks':before}
    if action=='clear':
        if not clip.ClearMarkInOut('all'):raise RuntimeError('达芬奇拒绝清除范围')
    else:
        if not isinstance(mark_in,int) or not isinstance(mark_out,int) or mark_in<0 or mark_out<mark_in:raise ValueError('入出点帧号无效')
        props=clip.GetClipProperty() or {}
        try:frames=int(props.get('Frames',0))
        except (ValueError,TypeError):frames=0
        if not frames:raise ValueError('无法确认素材总帧数，未改写范围')
        if mark_out>=frames:raise ValueError('出点超出原素材范围')
        if action=='append':
            if p.GetCurrentTimeline() is None:raise RuntimeError('请先在达芬奇打开要接收素材的时间线')
            items=p.GetMediaPool().AppendToTimeline([{'mediaPoolItem':clip,'startFrame':mark_in,'endFrame':mark_out}])
            if not items:raise RuntimeError('达芬奇没有追加范围片段')
            return {'appended':len(items),'marks':before}
        if action!='set':raise ValueError('未知范围操作')
        if not clip.SetMarkInOut(mark_in,mark_out,'all'):raise RuntimeError('达芬奇拒绝设置范围')
        after=normalize_marks(clip.GetMarkInOut())
        for channel in ('video','audio'):
            if channel in after and (after[channel].get('in')!=mark_in or after[channel].get('out')!=mark_out):raise RuntimeError('入出点读回不一致，请以达芬奇实际显示为准')
        if not after:raise RuntimeError('范围设置后未读回标记')
        return {'marks':after}
    return {'marks':normalize_marks(clip.GetMarkInOut())}
