"""Check quantity and co-occurrence using one analyzed frame at a time."""
import re

def object_type(value):
 text=str(value or '').lower()
 if re.search(r'平板|ipad|tablet',text):return '平板'
 if re.search(r'电脑|笔记本|macbook|laptop|computer',text):return '电脑'
 if re.search(r'手机|iphone|smartphone|phone',text):return '手机'
 if re.search(r'相机|camera',text):return '相机'
 return ''

def requested_count(query):
 kind=object_type(query)
 if not kind:return None
 match=re.search(r'(两|二|三|四|[2-9])\s*(?:台|部|款|个|件)',query)
 if match:
  n={'两':2,'二':2,'三':3,'四':4}.get(match.group(1))
  return kind,(n if n else int(match.group(1)))
 if re.search(r'多台|多部|多款|同时|同框',query):return kind,2
 return None

def tablet_only_text(text):
 """A frame explicitly describing tablets alone is not laptop evidence."""
 text=str(text or '')
 if text.startswith('画面中出现') and '；' in text:text=text.split('；',1)[1]
 has_tablet=bool(re.search(r'平板|ipad|tablet',text,re.I))
 has_laptop=bool(re.search(r'笔记本|macbook|laptop|(?<!平板)电脑',text,re.I))
 return has_tablet and not has_laptop

def ambiguous_closed_computer(frame):
 text=str(frame.get('text',''))
 if text.startswith('画面中出现') and '；' in text:text=text.split('；',1)[1]
 ambiguous=bool(re.search(r'屏幕(?:均|都|全部)?(?:处于|是)?(?:关闭|熄灭)|屏幕[^。；]{0,12}反射|表面光滑|平板|ipad',text,re.I)) and not re.search(r'键盘|铰链|触控板',text)
 check=frame.get('category_verification') or {}
 return ambiguous and check.get('kind') not in ('laptop','both')

def safe_visual_frame(frame):
 """Hide unsupported laptop claims in ambiguous reflective-screen frames."""
 result=dict(frame)
 if not (tablet_only_text(result.get('text','')) or ambiguous_closed_computer(result)):return result
 text=str(result.get('text',''))
 if text.startswith('画面中出现') and '；' in text:text=text.split('；',1)[1]
 if ambiguous_closed_computer(result):text=re.sub(r'笔记本电脑|笔记本|(?<!平板)电脑','设备',text,flags=re.I)
 result['text']=text
 result['tags']=[tag for tag in result.get('tags',[]) if object_type(tag)!='电脑']
 result['products']=[item for item in result.get('products',[]) if isinstance(item,dict) and object_type(item.get('name'))!='电脑']
 result['objects']=[item for item in result.get('objects',[]) if isinstance(item,dict) and object_type(item.get('type'))!='电脑']
 return result

def frame_has_count(frame,kind,required):
 if kind=='电脑' and (tablet_only_text(frame.get('text','')) or ambiguous_closed_computer(frame)):return False
 objects=frame.get('objects',[]);products=frame.get('products',[]);counts=[]
 if isinstance(objects,list):
  for item in objects:
   if isinstance(item,dict) and object_type(item.get('type'))==kind:
    try:counts.append(int(item.get('count',0)))
    except (TypeError,ValueError):pass
 if isinstance(products,list):
  total=0
  for item in products:
   if isinstance(item,dict) and object_type(item.get('name'))==kind:
    try:total+=max(0,int(item.get('count',1)))
    except (TypeError,ValueError):pass
  counts.append(total)
 if counts and max(counts)>=required:return True
 text=str(frame.get('text',''))
 alias={'电脑':r'电脑|笔记本|MacBook|laptop','手机':r'手机|iPhone','平板':r'平板|iPad','相机':r'相机|camera'}[kind]
 for m in re.finditer(r'(两|二|三|四|[2-9])\s*(?:台|部|款|个|件)[^。；，]{0,12}(?:'+alias+r')',text,re.I):
  n={'两':2,'二':2,'三':3,'四':4}.get(m.group(1))
  if (n if n else int(m.group(1)))>=required:return True
 return False
