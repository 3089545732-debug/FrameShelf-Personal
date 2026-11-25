"""Create concise, evidence-based descriptions from saved frame observations."""
import re
from difflib import SequenceMatcher

BANNED=r'人工.{0,2}(?:核对|确认)|待核对|请核对|需核对|待确认|需确认'
NOUNS=r'平板电脑|笔记本电脑|笔记本|电脑|智能手机|手机|平板|相机|摄影机'
QUANTITY=r'(?:一|两|二|三|四|五|[1-9]\d*|几|多)\s*(?:台|部|款|个|张|只)'
COLOR=r'(?:深|浅)?(?:银灰色|银白色|银色|黑色|白色|灰色|蓝色|红色|金色|绿色|紫色|黄色)'
SUBJECT=re.compile(r'(?P<qty>'+QUANTITY+r')?(?:的)?(?P<color>'+COLOR+r')?(?:的)?(?P<noun>'+NOUNS+r')')
MANY=re.compile(r'^(?:两|二|三|四|五|[2-9]|\d{2,}|几|多)')

def clean_description(value):
 text=str(value or '').replace('\n',' ').strip()
 text=re.sub(r'[（(][^）)]*(?:'+BANNED+r')[^）)]*[）)]','',text)
 parts=re.split(r'[；;]',text);clean=[]
 for part in parts:
  if re.search(r'项目产品疑似|项目产品候选',part):continue
  if re.search(BANNED,part):
   clean.extend(p for p in re.split(r'[，,。]',part) if p.strip() and not re.search(BANNED,p))
  elif part.strip():clean.append(part)
 parts=[p.strip(' ，。') for p in clean if p.strip(' ，。')]
 return '；'.join(parts).strip(' ；。')

def _products(frame):
 result=[];seen=set();items=frame.get('products',[])
 if not isinstance(items,list):return result
 from .scene_search import object_type,tablet_only_text,ambiguous_closed_computer
 tablet_only=tablet_only_text(frame.get('text','')) or ambiguous_closed_computer(frame)
 for item in items:
  if not isinstance(item,dict) or not isinstance(item.get('name'),str):continue
  name=item['name'].strip()
  if tablet_only and object_type(name)=='电脑':continue
  if not name or name in seen:continue
  try:count=max(1,min(20,int(item.get('count',1))))
  except (TypeError,ValueError):count=1
  result.append({'name':name,'count':count});seen.add(name)
 return result

def _label_with_kind(name,noun):
 # Do not repeat the kind when the user-provided name already contains it.
 if noun in ('笔记本电脑','笔记本','电脑'):
  return name if '电脑' in name or '笔记本' in name else name+'电脑'
 if noun in ('智能手机','手机'):
  return name if '手机' in name else name+'手机'
 if noun in ('平板电脑','平板'):
  return name if '平板' in name else name+'平板'
 if noun in ('相机','摄影机'):
  return name if '相机' in name or '摄影机' in name else name+'相机'
 return name

def _fuse(first,items):
 """Insert only products observed in this frame into its own description."""
 if not items:return first
 names=[p['name'] for p in items]
 if all(name in first for name in names):return first
 match=SUBJECT.search(first)
 if len(items)==1 and names[0] not in first and match:
  qty=match.group('qty') or '';noun=match.group('noun');name=names[0]
  if qty and MANY.match(qty) and items[0]['count']==1:
   replacement='包括'+name+'在内的'+match.group(0)
  else:
   replacement=(qty if qty and MANY.match(qty) else '')+_label_with_kind(name,noun)
  combined=first[:match.start()]+replacement+first[match.end():]
  # A bare noun phrase at the beginning becomes a natural sentence.
  return ('素材展示了'+combined) if match.start()==0 else combined
 if len(items)>1 and match:
  if any(p['count']>1 for p in items):
   labels=[(str(p['count'])+' 台 ' if p['count']>1 else '')+p['name'] for p in items]
   return '素材展示了'+'、'.join(labels)+'，'+first
  qty=match.group('qty') or '';noun=match.group('noun')
  if qty and MANY.match(qty) and sum(p['count'] for p in items)==2 and len(items)==2 and re.match(r'^(?:两|二|2)',qty):
   replacement='和'.join(names)+qty+('电脑' if noun in ('笔记本电脑','笔记本','电脑') else '手机' if noun in ('智能手机','手机') else noun)
   return first[:match.start()]+replacement+first[match.end():]
 # If the model did not describe an identifiable noun, retain the observed
 # words and attach the product names as part of the same sentence.
 return '素材展示了'+'、'.join(names)+'，'+first

def _observation(frame):
 if not isinstance(frame,dict):return None
 items=_products(frame);text=clean_description(frame.get('text',''))
 talking=bool(re.match(r'^口播（(?:自动简览|保留逐秒)）；',text))
 if talking:text=text.split('；',1)[1]
 if text.startswith('画面中出现') and '；' in text and (items or frame.get('products')):text=text.split('；',1)[1]
 parts=[p.strip(' 。；，')[:180] for p in re.split(r'(?<=[。！？])|；',text) if p.strip(' 。；，')]
 if not parts:return None
 first=_fuse(parts[0],items)
 if talking:first='这是一段口播，'+(first.removeprefix('素材') if first.startswith('素材展示了') else first)
 return {'first':first,'more':parts[1:],'names':{p['name'] for p in items}}

def summarize_frames(frames):
 if not isinstance(frames,list):return ''
 observations=[o for frame in frames if (o:=_observation(frame))]
 if not observations:return ''
 # Prefer a real moment showing the greatest number of identified products.
 # Products found at separate times are described in separate sentences.
 first=max(observations,key=lambda x:len(x['names']))
 pieces=[first['first']];covered=set(first['names'])
 if first['more']:pieces.append(first['more'][0])
 for item in observations:
  if len(pieces)>=3:break
  if item['names']-covered:
   pieces.append(item['first']);covered.update(item['names'])
 if len(pieces)<2:
  for item in observations:
   candidate=item['first']
   if candidate!=pieces[0] and SequenceMatcher(None,candidate,pieces[0]).ratio()<.72:
    pieces.append(candidate);break
 return '。'.join(p.strip(' 。') for p in pieces[:3] if p.strip(' 。'))+'。'
