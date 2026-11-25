"""Platform-neutral selection and filters for the Windows media workspace."""
import time
from pathlib import Path

NAV=[('全部素材','grid'),('收藏夹','heart'),('待 AI 分析','sparkle'),('分析失败','info')]
MANAGE=[('本地 AI','chip'),('素材目录','folder'),('存储管理','settings')]
FILTERS={
 '类型':['全部类型','视频','图片'],
 '方向':['全部方向','横向','竖向','方形'],
 '分辨率':['全部分辨率','4K 及以上','2.5K / 1440p','1080p','720p','720p 以下','未知分辨率'],
 '时长':['全部时长','少于 10 秒','10 秒至 1 分钟','1 至 5 分钟','5 分钟以上'],
 '帧率':['全部帧率','低于 25 fps','25–30 fps','30–60 fps','高于 60 fps'],
 '大小':['全部大小','小于 100 MB','100 MB–1 GB','1 GB 以上'],
 '格式':['全部格式'],'编码':['全部编码'],
 '分析':['全部分析状态','已分析','待分析','分析失败'],
 '颜色':['全部颜色','HDR（PQ / HLG）','已标记 SDR','颜色未标记'],
 '音频':['全部音频','有音频','无音频','未知'],
 '修改时间':['全部日期','最近 7 天','最近 30 天','最近一年'],
 '拍摄设备':['全部设备']}
SORTS=['名称','相关程度','时长','文件大小','分辨率','帧率']

def pending(a):return a.get('aiStatus')!='ready'

def merge_page_selection(previous,visible,chosen):
 """Update this page while retaining selections on other pages."""
 return (set(previous)-set(visible)) | set(chosen)

def matches(a,scope,filters,results=None,now=None):
 if results is not None and a['id'] not in results:return False
 kind=a.get('kind');ai=a.get('aiStatus');status=a.get('status')
 if scope=='收藏夹' and not a.get('favorite'):return False
 if scope=='待 AI 分析' and (ai in ('ready','error') or status=='error'):return False
 if scope=='分析失败' and status!='error' and ai!='error' and a.get('audioStatus')!='error':return False
 if scope and scope.startswith('folder:'):
  try:
   if not Path(a['path']).is_relative_to(Path(scope[7:])):return False
  except (ValueError,OSError):return False
 if scope and scope.startswith('collection:') and a.get('context',{}).get('project')!=scope[11:]:return False
 if scope and scope.startswith('category:') and a.get('category')!=scope[9:]:return False
 def choice(k):return filters.get(k,FILTERS[k][0])
 if choice('类型')=='视频' and kind!='video':return False
 if choice('类型')=='图片' and kind!='image':return False
 w,h=int(a.get('width') or 0),int(a.get('height') or 0);edge=max(w,h)
 r=choice('分辨率')
 if r=='4K 及以上' and edge<3840:return False
 if r=='2.5K / 1440p' and not 2560<=edge<3840:return False
 if r=='1080p' and not 1920<=edge<2560:return False
 if r=='720p' and not 1280<=edge<1920:return False
 if r=='720p 以下' and not 0<edge<1280:return False
 if r=='未知分辨率' and edge>0:return False
 o=choice('方向')
 if o=='横向' and not (w>h>0):return False
 if o=='竖向' and not (h>w>0):return False
 if o=='方形' and not (w==h and w>0):return False
 d=float(a.get('duration') or 0);v=choice('时长')
 if v!='全部时长' and kind!='video':return False
 if v=='少于 10 秒' and not 0<d<10:return False
 if v=='10 秒至 1 分钟' and not 10<=d<60:return False
 if v=='1 至 5 分钟' and not 60<=d<300:return False
 if v=='5 分钟以上' and d<300:return False
 fps=float(a.get('fps') or 0);v=choice('帧率')
 if v=='低于 25 fps' and not 0<fps<25:return False
 if v=='25–30 fps' and not 25<=fps<=30.1:return False
 if v=='30–60 fps' and not 30.1<fps<=60.1:return False
 if v=='高于 60 fps' and fps<=60.1:return False
 size=int(a.get('size') or 0);v=choice('大小')
 if v=='小于 100 MB' and size>=100_000_000:return False
 if v=='100 MB–1 GB' and not 100_000_000<=size<1_000_000_000:return False
 if v=='1 GB 以上' and size<1_000_000_000:return False
 for group,key in [('格式','format'),('编码','codec'),('音频','audioState'),('拍摄设备','camera')]:
  if choice(group)!=FILTERS[group][0] and choice(group)!=a.get(key,''):return False
 v=choice('分析')
 if v=='已分析' and ai!='ready':return False
 if v=='待分析' and ai=='ready':return False
 if v=='分析失败' and ai!='error' and a.get('audioStatus')!='error':return False
 transfer=a.get('colorTransfer','');hdr=transfer in ('smpte2084','arib-std-b67');unknown=transfer in ('','unknown','unspecified','reserved');v=choice('颜色')
 if v=='HDR（PQ / HLG）' and not hdr:return False
 if v=='已标记 SDR' and (hdr or unknown):return False
 if v=='颜色未标记' and not unknown:return False
 v=choice('修改时间')
 if v!='全部日期':
  modified=float(a.get('modifiedAt') or 0);age=(time.time() if now is None else now)-modified
  limit={'最近 7 天':7,'最近 30 天':30,'最近一年':365}[v]*86400
  if modified<=0 or not 0<=age<=limit:return False
 return True

def select_rows(assets,scope,filters,results,sorting):
 allowed=set(results) if results is not None else None
 rows=[a for a in assets if matches(a,scope,filters,allowed)]
 if sorting=='相关程度' and results is not None:
  rank={ident:i for i,ident in enumerate(results)};rows.sort(key=lambda a:rank.get(a['id'],10**9))
 elif sorting=='时长':rows.sort(key=lambda a:float(a.get('duration') or 0),reverse=True)
 elif sorting=='文件大小':rows.sort(key=lambda a:int(a.get('size') or 0),reverse=True)
 elif sorting=='分辨率':rows.sort(key=lambda a:int(a.get('width') or 0)*int(a.get('height') or 0),reverse=True)
 elif sorting=='帧率':rows.sort(key=lambda a:float(a.get('fps') or 0),reverse=True)
 else:rows.sort(key=lambda a:a.get('name','').casefold())
 return rows
