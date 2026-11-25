"""Time hits refer only to actual analyzed frames, never inferred continuous ranges."""
import json,math,re
from .scene_search import safe_visual_frame

def tokens(query):
    clean=query.lower().strip()
    for noise in ['帮我找','帮我','我想找','给我找','找一下','的视频','的素材','素材','画面','有关','关于','包含','一个','一些','的','请','找']:clean=clean.replace(noise,' ')
    result=[]
    for term in re.findall(r'[a-z0-9_]+|[\u4e00-\u9fff]+',clean):result.extend([term] if len(term)<3 or term.isascii() else [term]+[term[i:i+2] for i in range(len(term)-1)])
    return set(result)
def frames(row):
    try:values=json.loads(row.get('description','[]'))
    except (ValueError,TypeError):return []
    if not isinstance(values,list):return []
    result=[]
    for value in values:
        if not isinstance(value,dict) or not isinstance(value.get('text'),str):continue
        value=safe_visual_frame(value)
        try:seconds=float(value['time'])
        except (KeyError,TypeError,ValueError):continue
        if not math.isfinite(seconds) or seconds<0:continue
        tags=value.get('tags',[]);tags=tags if isinstance(tags,list) else []
        result.append({'seconds':seconds,'text':value['text'],'tags':[t for t in tags if isinstance(t,str)],'products':value.get('products',[]),'objects':value.get('objects',[])})
    return result

def hits(row,query):
    if row.get('kind')!='video' or not query.strip():return []
    values=frames(row)
    try:duration=float(json.loads(row.get('meta','{}')).get('ffprobe',{}).get('format',{}).get('duration',0) or 0)
    except (ValueError,TypeError):duration=0
    terms=tokens(query);ranked=[];semantic=row.get('_semantic_moments',[])
    for index,frame in enumerate(values):
        if duration>0 and frame['seconds']>=duration:continue
        hay=(frame['text']+' '+' '.join(frame['tags'])).lower();score=sum(len(t) for t in terms if t in hay)
        if score or index in semantic:ranked.append((index in semantic,score,index,frame))
    try:audio=json.loads(row.get('audio_description') or '[]')
    except (ValueError,TypeError):audio=[]
    if isinstance(audio,list):
        for index,segment in enumerate(audio):
            if not isinstance(segment,dict) or not isinstance(segment.get('text'),str):continue
            try:seconds=float(segment['time'])
            except (KeyError,TypeError,ValueError):continue
            if not math.isfinite(seconds) or seconds<0 or (duration>0 and seconds>=duration):continue
            text='声音：'+segment['text'];score=sum(len(t) for t in terms if t in text.lower())
            if score:ranked.append((False,score,len(values)+index,dict(seconds=seconds,text=text,tags=['声音'],products=[],objects=[],_source='audio')))
    ranked.sort(key=lambda x:(x[0],x[1]),reverse=True)
    result=[];seen=set()
    for semantic,score,index,frame in ranked:
        if frame['seconds'] in seen:continue
        seen.add(frame['seconds']);result.append(dict(frame,source=frame.get('_source') or ('semantic_frame' if semantic else 'frame_text'),text=frame['text'][:240]))
        if len(result)==3:break
    return result
