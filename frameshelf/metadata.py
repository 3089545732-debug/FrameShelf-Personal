"""Display only recorded technical metadata; no inferred camera or color profiles."""
import json,html
from fractions import Fraction
from pathlib import Path

def metadata_html(row):
 from .project_context import normalize,LABELS,FIELDS,products,product_label
 try:meta=json.loads(row.get('meta') or '{}')
 except (TypeError,ValueError):meta={}
 probe=meta.get('ffprobe',{});fmt=probe.get('format',{});streams=probe.get('streams',[]);v=next((s for s in streams if s.get('codec_type')=='video'),{});audio=[s for s in streams if s.get('codec_type')=='audio'];exif=meta.get('exiftool',{});tags={**fmt.get('tags',{}),**v.get('tags',{})}
 def ex(*keys):return next((exif[k] for k in keys if exif.get(k) not in (None,'') and not str(exif[k]).startswith('0000:00:00')),None)
 def rate(value):
  try:return f'{float(Fraction(str(value))):.3f}'.rstrip('0').rstrip('.')+' fps'
  except (ValueError,ZeroDivisionError):return None
 def bitrate(value):
  try:return f'{int(value)/1e6:.2f} Mb/s'
  except (ValueError,TypeError):return None
 def color(value):return None if value in (None,'unknown','unspecified','reserved','') else value
 def depth(stream):
  for k in ('bits_per_raw_sample','bits_per_sample'):
   if stream.get(k) not in (None,'',0,'0'):return stream[k]
  if stream.get('pix_fmt'):
   try:
    import av
    return av.VideoFormat(stream['pix_fmt']).components[0].bits
   except (ValueError,IndexError,AttributeError):pass
  return None
 def value(x):return html.escape(str(x)) if x not in (None,'') else '未记录'
 groups=[]
 def group(name,items):
  groups.append('<h4>'+name+'</h4><table width="100%" cellspacing="6">'+''.join('<tr><td width="38%">'+k+'</td><td>'+value(val)+'</td></tr>' for k,val in items)+'</table>')
 size=meta.get('image_size') or [v.get('width') or ex('ImageWidth','ExifImageWidth'),v.get('height') or ex('ImageHeight','ExifImageHeight')]
 duration=fmt.get('duration') or v.get('duration')
 group('文件', [('名称',Path(row['path']).name),('文件大小',f"{row.get('size',0)/1024**2:.2f} MB"),('封装',fmt.get('format_long_name') or fmt.get('format_name') or Path(row['path']).suffix[1:].upper()),('时长',f'{float(duration):.3f} 秒' if duration else None),('总码率',bitrate(fmt.get('bit_rate')))])
 group('视频 / 图像',[('分辨率',f'{size[0]} × {size[1]}' if all(size) else None),('编码',v.get('codec_long_name') or ex('Compression','CompressorName')),('编码配置',v.get('profile')),('帧率',rate(v.get('avg_frame_rate'))),('标称帧率',rate(v.get('r_frame_rate'))),('像素格式',v.get('pix_fmt')),('位深',depth(v) or ex('BitDepth','BitsPerSample')),('视频码率',bitrate(v.get('bit_rate'))),('场序',v.get('field_order')),('像素宽高比',v.get('sample_aspect_ratio')),('时间码',tags.get('timecode') or ex('TimeCode')),('旋转',next((d.get('rotation') for d in v.get('side_data_list',[]) if 'rotation' in d),ex('Rotation')))])
 group('颜色标记',[('色彩原色',color(v.get('color_primaries'))),('传递曲线',color(v.get('color_transfer'))),('颜色矩阵',color(v.get('color_space'))),('信号范围',{'tv':'有限范围','pc':'全范围'}.get(v.get('color_range'),color(v.get('color_range')))),('色度位置',color(v.get('chroma_location'))),('ICC 配置',ex('ProfileDescription','ICCProfileName')),('相机伽马 / Log',ex('Gamma','GammaEquation','CaptureGammaEquation','PictureProfile'))])
 for i,a in enumerate(audio):group(f'音频 {i+1}',[('编码',a.get('codec_long_name') or a.get('codec_name')),('采样率',str(a['sample_rate'])+' Hz' if a.get('sample_rate') else None),('声道',a.get('channel_layout') or a.get('channels')),('位深',depth(a)),('码率',bitrate(a.get('bit_rate')))])
 group('拍摄',[('制造商',ex('Make') or tags.get('com.apple.quicktime.make')),('设备',ex('Model','CameraModelName') or tags.get('com.apple.quicktime.model')),('镜头',ex('LensModel','LensID')),('拍摄日期',ex('DateTimeOriginal','CreationDate','CreateDate') or tags.get('creation_time')),('ISO',ex('ISO')),('快门',ex('ExposureTime','ShutterSpeed')),('光圈',ex('FNumber','Aperture')),('焦距',ex('FocalLength')),('GPS 纬度',ex('GPSLatitude')),('GPS 经度',ex('GPSLongitude'))])
 context=normalize(row.get('project_context'))
 if context:
  items=[(LABELS[k],context[k]) for k in FIELDS if k in context and not (k=='product_model' and context.get('product_catalog'))]
  if context.get('product_catalog'):items.extend((f'物品 {i+1}',product_label(p)) for i,p in enumerate(products(context)))
  group('补充说明',items)
 warnings=[meta.get(k) for k in ('probe_warning','exif_warning') if meta.get(k)]
 return ''.join(groups)+'<p>缺失字段表示文件未提供或当前读取器未解析。颜色标记按原文件显示；预览不自动套用 Log LUT。</p>'+''.join('<p>'+html.escape(str(w))+'</p>' for w in warnings)
