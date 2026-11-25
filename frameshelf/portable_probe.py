"""Read recorded media metadata using PyAV when a standalone ffprobe is unavailable."""
from pathlib import Path
import math

_PRIMARIES={1:'bt709',4:'bt470m',5:'bt470bg',6:'smpte170m',7:'smpte240m',8:'film',9:'bt2020',12:'smpte432'}
_TRANSFER={1:'bt709',4:'gamma22',5:'gamma28',6:'smpte170m',7:'smpte240m',8:'linear',13:'iec61966-2-1',14:'bt2020-10',15:'bt2020-12',16:'smpte2084',18:'arib-std-b67'}
_MATRIX={0:'gbr',1:'bt709',4:'fcc',5:'bt470bg',6:'smpte170m',7:'smpte240m',9:'bt2020nc',10:'bt2020c'}
_RANGE={1:'tv',2:'pc'}

def _enum(value,mapping):
 try:return mapping.get(int(value),'unknown')
 except (TypeError,ValueError,OverflowError):return 'unknown'

def _number(value):
 try:
  value=float(value)
  return value if math.isfinite(value) else 0
 except (ValueError,TypeError,ZeroDivisionError,OverflowError):return 0

def probe(path,gate=lambda:None):
 import av
 gate();streams=[]
 with av.open(str(Path(path)),mode='r',timeout=(5,5)) as source:
  metadata={str(k):str(v) for k,v in source.metadata.items()}
  length=_number(source.duration)/float(av.time_base) if source.duration is not None else 0
  for item in source.streams:
   gate();codec=item.codec_context
   row={'index':item.index,'codec_type':item.type,'codec_name':getattr(codec,'name','') or '',
        'codec_long_name':getattr(getattr(codec,'codec',None),'long_name','') or '',
        'bit_rate':getattr(codec,'bit_rate',0) or 0,'tags':{str(k):str(v) for k,v in item.metadata.items()}}
   duration=_number(item.duration)*_number(item.time_base) if item.duration is not None else 0
   if duration>0:row['duration']=str(duration);length=max(length,duration)
   if item.type=='video':
    rate=getattr(item,'average_rate',None);base_rate=getattr(item,'base_rate',None)
    row.update(width=getattr(codec,'width',0) or 0,height=getattr(codec,'height',0) or 0,
      avg_frame_rate=str(rate) if rate else '0/1',r_frame_rate=str(base_rate) if base_rate else '0/1',
      pix_fmt=getattr(getattr(codec,'format',None),'name','') or '',
      color_primaries=_enum(getattr(codec,'color_primaries',None),_PRIMARIES),
      color_transfer=_enum(getattr(codec,'color_trc',None),_TRANSFER),
      color_space=_enum(getattr(codec,'colorspace',None),_MATRIX),
      color_range=_enum(getattr(codec,'color_range',None),_RANGE))
   elif item.type=='audio':
    layout=getattr(codec,'layout',None)
    row.update(sample_rate=getattr(codec,'sample_rate',0) or 0,channels=getattr(codec,'channels',0) or 0,
      channel_layout=getattr(layout,'name','') or '')
   streams.append(row)
  fmt={'format_name':getattr(source.format,'name','') or '',
       'format_long_name':getattr(source.format,'long_name','') or '',
       'duration':str(max(0,length)),'size':str(Path(path).stat().st_size),
       'bit_rate':getattr(source,'bit_rate',0) or 0,'tags':metadata}
 gate()
 return {'format':fmt,'streams':streams}

def image_exif(path):
 import io
 from PIL import Image,ExifTags
 result={}
 def plain(value):
  if isinstance(value,(str,int,float)):return value
  if isinstance(value,(tuple,list)):return [plain(part) for part in value]
  if hasattr(value,'numerator') and hasattr(value,'denominator'):
   try:return float(value)
   except (TypeError,ValueError,ZeroDivisionError):pass
  return None
 def read_ifd(ifd,names):
  for key,value in ifd.items():
   value=plain(value)
   if value is not None:result[names.get(key,str(key))]=value
 try:
  with Image.open(path) as image:
   result.update(ImageWidth=image.width,ImageHeight=image.height)
   exif=image.getexif();read_ifd(exif,ExifTags.TAGS)
   for group,names in ((ExifTags.IFD.Exif,ExifTags.TAGS),(ExifTags.IFD.GPSInfo,ExifTags.GPSTAGS)):
    try:read_ifd(exif.get_ifd(group),names)
    except (KeyError,TypeError,ValueError,AttributeError,OSError):pass
   for name in ('ISOSpeedRatings','PhotographicSensitivity'):
    if name in result and 'ISO' not in result:result['ISO']=result[name]
   for key,ref in (('GPSLatitude','GPSLatitudeRef'),('GPSLongitude','GPSLongitudeRef')):
    parts=result.get(key)
    if isinstance(parts,list) and len(parts)==3 and all(isinstance(v,(int,float)) for v in parts):
     result[key]=(parts[0]+parts[1]/60+parts[2]/3600)*(-1 if result.get(ref) in ('S','W') else 1)
   if image.info.get('icc_profile'):
    try:
     from PIL import ImageCms
     result['ProfileDescription']=ImageCms.getProfileName(ImageCms.ImageCmsProfile(io.BytesIO(image.info['icc_profile']))).strip()
    except (OSError,ValueError,AttributeError):pass
 except (OSError,ValueError,TypeError):pass
 return result
