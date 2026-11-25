"""In-memory description/tag inverted index. No inference, filesystem I/O, or network on queries."""
import json,re,math
from pathlib import Path
from collections import defaultdict,OrderedDict
from .project_context import searchable
from .scene_search import safe_visual_frame,tablet_only_text,ambiguous_closed_computer
# Only query equivalences: never write inferred tags or descriptions into the index.
EQUIVALENTS=(('充电口','充电接口','电源接口'),('特写','近景','细节'),('笔电','笔记本电脑'),('手机','智能手机'),('补电','充电'))
NOISE=re.compile('帮我找|我想找|给我找|找一下|的视频|的素材|素材|画面|有关|关于|包含|一个|一些|正在|时候|的|请|找')
def terms(text):
 result=set()
 for value in re.findall(r'[a-z0-9_.-]+|[\u4e00-\u9fff]+',text.lower()):
  result.add(value)
  if not value.isascii() and len(value)>2:result.update(value[i:i+2] for i in range(len(value)-1))
 return result
class ContentIndex:
 def __init__(self,rows):
  self.rows={r['id']:r for r in rows};self.postings=defaultdict(set);self.docs={};self.cache=OrderedDict()
  for r in rows:
   try:
    original=[f for f in json.loads(r['description'] or '[]') if isinstance(f,dict)]
    frames=[safe_visual_frame(f) for f in original];descriptions=' '.join(f.get('text','') for f in frames)
    supported={p.get('name') for f in frames for p in f.get('products',[]) if isinstance(p,dict)}
    uncertain={p.get('name') for f in original if tablet_only_text(f.get('text','')) or ambiguous_closed_computer(f) for p in f.get('products',[]) if isinstance(p,dict)}-supported
   except (ValueError,TypeError,AttributeError):descriptions=r['description'] or '';uncertain=set()
   tags=' '.join([t for t in json.loads(r['ai_tags'] or '[]') if t not in uncertain]+json.loads(r['user_tags'] or '[]'))
   try:audio=' '.join(f.get('text','') for f in json.loads(r.get('audio_description') or '[]'))
   except (ValueError,TypeError,AttributeError):audio=''
   name=Path(r['path']).name;context=searchable(r.get('project_context',''));doc=(name+' '+tags+' '+r['category']+' '+descriptions+' '+audio+' '+context).lower();self.docs[r['id']]=(doc,(tags+' '+name+' '+r['category']+' '+context).lower())
   for term in terms(doc):self.postings[term].add(r['id'])
 def search(self,query,allowed=None):
  cache_key=query.lower().strip()
  if cache_key in self.cache:
   self.cache.move_to_end(cache_key);return [self.rows[k] for k in self.cache[cache_key] if allowed is None or k in allowed]
  q=NOISE.sub(' ',cache_key);tokens=terms(q);expanded=set(tokens)
  for group in EQUIVALENTS:
   if any(word in q for word in group):
    for word in group:expanded.update(terms(word))
  candidates=set()
  for token in expanded:candidates.update(self.postings.get(token,()))
  # A fragment of an English filename may not be a complete indexed token.
  if any(t.isascii() for t in expanded):candidates.update(k for k,(doc,_) in self.docs.items() if any(t in doc for t in expanded if t.isascii()))
  weights={token:(1 if token in tokens else .35)*min(8,len(token))*(1+math.log(1+len(self.rows)/max(1,len(self.postings.get(token,()))))) for token in expanded}
  ranked=[]
  for key in candidates:
   doc,tags=self.docs[key];score=0
   for token in expanded:
    if token in doc:
     score+=weights[token]*(1.5 if token in tags else 1)
   if q.strip() and q.strip() in doc:score+=20
   if score:ranked.append((score,key))
  ranked.sort(key=lambda pair:(-pair[0],pair[1]));self.cache[cache_key]=[key for _,key in ranked]
  while len(self.cache)>32:self.cache.popitem(last=False)
  return [self.rows[key] for _,key in ranked if allowed is None or key in allowed]
