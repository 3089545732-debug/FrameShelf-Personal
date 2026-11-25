"""Find a personal collection by title without claiming visual content."""
import re,unicodedata
from .project_context import normalize

ACCOUNTS=()
SCENE=re.compile(r'画面|镜头|声音|音频|人声|鸟叫|鸟鸣|雨声|音乐|说话声|同框|同时|(?:一|两|二|三|四|[1-9])\s*(?:台|部|款|个|件)|单台|多个|多台|多款|只有|背面|正面|侧面|接口|特写|近景|画幅|银色|黑色|白色|坐着|站着|拿着|合盖|闭合|打开|发光')
INTENT=re.compile(r'那期|这期|一期|整期|整批|这批|项目|素材集|所有素材|全部素材|拍摄.*素材')
GENERIC={'对比','测评','评测','科技','项目','视频','素材','拍摄','新老','老对'}

def compact(value):
 return re.sub(r'[^a-z0-9\u4e00-\u9fff]','',unicodedata.normalize('NFKC',str(value or '')).lower())

def requested_account(query,rows):return ''

def by_account(rows,account):return list(rows)

def project_scope(rows,query):
 """Find the project named by a query, including a visual query."""
 q=compact(query)
 if not INTENT.search(query):return None
 candidates=list(rows);groups={}
 for row in candidates:
  ctx=normalize(row.get('project_context',''));name=ctx.get('project','')
  if name:groups.setdefault(name,[]).append(row)
 scored=[]
 for key,items in groups.items():
  title=compact(key);ascii_terms=[t for t in re.findall(r'[a-z0-9]+',title) if len(t)>=3]
  chars=''.join(re.findall(r'[\u4e00-\u9fff]',title));bigrams={chars[i:i+2] for i in range(max(0,len(chars)-1))}
  specific={t for t in bigrams if t not in GENERIC};common={t for t in bigrams if t in GENERIC}
  ascii_hits=sum(1 for t in ascii_terms if t in q);specific_hits=sum(1 for t in specific if t in q);common_hits=sum(1 for t in common if t in q)
  if not ascii_hits and not specific_hits:continue
  scored.append((ascii_hits*8+specific_hits*3+common_hits,key,items))
 if not scored:return None
 scored.sort(key=lambda item:-item[0])
 if len(scored)>1 and scored[0][0]==scored[1][0] and scored[0][1]!=scored[1][1]:return None
 return scored[0][2]

def project_request(rows,query):
 """Return a whole project only when no specific visual moment was requested."""
 return None if SCENE.search(query) else project_scope(rows,query)

def moment_query(query):
 for marker in ('那期里面','那期视频里','那期中','那期里','这期里面','这期视频里','这期中','这期里','项目里面','项目里','里面','其中'):
  if marker in query:
   tail=query.rsplit(marker,1)[1].strip()
   if len(tail)>=2:return tail
 return query
