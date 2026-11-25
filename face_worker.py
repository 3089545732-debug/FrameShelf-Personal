"""Local user-supplied reference face matching; JSON lines over private pipes."""
import base64, json, sys
from pathlib import Path
import cv2
import numpy as np
try:import webrtcvad
except ImportError:webrtcvad=None
cv2.setNumThreads(1)

root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'face_models'
detector=cv2.FaceDetectorYN_create(str(root/'face_detection_yunet_2023mar.onnx'),'',(320,320),0.75,0.3,5000)
recognizer=cv2.FaceRecognizerSF_create(str(root/'face_recognition_sface_2021dec.onnx'),'')
references={}

def decode(encoded):
 return cv2.imdecode(np.frombuffer(base64.b64decode(encoded),dtype=np.uint8),cv2.IMREAD_COLOR)

def face_detections(image):
 if image is None:return None,[]
 height,width=image.shape[:2]
 if max(height,width)>1280:
  scale=1280/max(height,width);image=cv2.resize(image,None,fx=scale,fy=scale)
 detector.setInputSize((image.shape[1],image.shape[0]));_,result=detector.detect(image)
 return image,[] if result is None else [face for face in result if min(face[2],face[3])>=36]

def faces(image):
 image,found=face_detections(image)
 return [(face,recognizer.feature(recognizer.alignCrop(image,face))) for face in found]

def inspect_talking_sample(image,audio):

 image,found=face_detections(image)
 if image is None:raise ValueError('无法读取口播判断画面')
 height,width=image.shape[:2]
 boxes=[{'x':float(f[0]/width),'y':float(f[1]/height),'w':float(f[2]/width),'h':float(f[3]/height)} for f in found]
 raw=base64.b64decode(audio)
 if webrtcvad is not None:
  vad=webrtcvad.Vad(2);n=len(raw)//960
  ratio=sum(vad.is_speech(raw[i*960:(i+1)*960],16000) for i in range(n))/n if n>=20 else None
 else:
  import onnxruntime as ort
  global _vad_session
  if '_vad_session' not in globals():
   options=ort.SessionOptions();options.intra_op_num_threads=1
   _vad_session=ort.InferenceSession(str(root/'silero_vad.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
  samples=np.frombuffer(raw,dtype='<i2').astype(np.float32)/32768
  state=np.zeros((2,1,128),dtype=np.float32);context=np.zeros((1,64),dtype=np.float32);probabilities=[]
  for start in range(0,len(samples)-511,512):
   chunk=samples[start:start+512][None];inp=np.concatenate((context,chunk),axis=1)
   probability,state=_vad_session.run(None,{'input':inp,'state':state,'sr':np.array(16000,dtype=np.int64)})
   context=chunk[:,-64:];probabilities.append(float(probability[0,0]))
  ratio=sum(p>=.5 for p in probabilities)/len(probabilities) if len(probabilities)>=19 else None
 return {'boxes':boxes,'speech_ratio':ratio}

def respond(result):print(json.dumps(result,ensure_ascii=False),flush=True)

for line in sys.stdin:
 try:
  request=json.loads(line);op=request.get('op')
  if op=='init':
   references={}
   for ref in request.get('references',[]):
    found=faces(decode(ref.get('image','')))
    if len(found)==1:references.setdefault(ref['name'],[]).append(found[0][1])
   respond({'ready':True,'references':sum(len(x) for x in references.values())})
  elif op=='match':
   found=faces(decode(request.get('image','')));matches={}
   for _,feature in found:
    scores=sorted(((max(float(recognizer.match(feature,ref,cv2.FaceRecognizerSF_FR_COSINE)) for ref in refs),name) for name,refs in references.items()),reverse=True)
    if scores:
     score,name=scores[0];margin=score-(scores[1][0] if len(scores)>1 else 0)
     if score>=0.45 and margin>=0.08:matches[name]=max(matches.get(name,0),score)
   respond({'matches':[{'name':n,'score':round(s,5)} for n,s in matches.items()],'faces':len(found)})
  elif op=='inspect_talking_sample':
   respond(inspect_talking_sample(decode(request.get('image','')),request.get('audio','')))
  elif op=='close':break
  else:respond({'error':'unknown operation'})
 except Exception as error:
  respond({'error':str(error)[:500]})
