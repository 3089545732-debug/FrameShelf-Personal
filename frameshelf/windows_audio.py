"""Local AudioSet sound events. No sampling gaps, no speech transcription.

AST preprocessing follows Hugging Face ASTFeatureExtractor's NumPy/Kaldi path.
The quantized ONNX model is shipped separately with its pinned provenance.
"""
import json,sys,wave
from pathlib import Path
import numpy as np

RATE=16000
# Stable identifiers shared by audio.py. Unmapped classes retain their source
# label instead of inventing an interpretation or silently dropping the event.
ALIASES={'Breaking':'audioset:破裂声','Chink, clink':'glass_clink','Silence':'silence','Environmental noise':'audioset:环境底噪','Inside, small room':'audioset:室内底噪','Male speech, man speaking':'speech','Female speech, woman speaking':'speech','Speech':'speech','Bird':'bird','Bird vocalization, bird call, bird song':'bird_vocalization','Chirp, tweet':'bird_chirp_tweet','Squawk':'bird_squawk','Bark':'dog_bark','Meow':'cat_meow','Music':'music','Applause':'applause','Shatter':'glass_breaking','Glass':'glass_clink','Clink':'glass_clink','Rain':'rain','Thunder':'thunder','Wind':'wind','Water':'water','Stream':'water_stream','Waterfall':'waterfall','Fire':'fire','Walk, footsteps':'footsteps','Typing':'keyboard_typing','Computer keyboard':'keyboard_typing','Mouse':'mouse_click','Door':'door','Car':'car','Engine':'engine','Traffic noise, roadway noise':'traffic_noise','Insect':'insect','Bee, wasp, etc.':'bee_buzz','Laughter':'laughter','Cough':'cough','Sneeze':'sneeze','Breathing':'breathing','Siren':'siren','Alarm':'alarm','Bell':'bell','Beep, bleep':'beep','Knock':'knock','Clapping':'clapping'}


def model_root():
 return Path(__file__).resolve().parents[1]/'sound_model'


def features(audio):
 """16 kHz -> [1, 1024, 128] normalized Kaldi log filterbank."""
 x=np.asarray(audio,dtype=np.float64)
 if len(x)<400:x=np.pad(x,(0,400-len(x)))
 frames=np.lib.stride_tricks.sliding_window_view(x,400)[::160].copy()
 frames-=frames.mean(axis=1,keepdims=True)
 frames[:,1:]-=.97*frames[:,:-1].copy();frames[:,0]*=.03
 frames*=np.hanning(400)
 power=np.abs(np.fft.rfft(frames,n=512,axis=1))**2
 mel=lambda f:1127*np.log1p(f/700)
 edges=np.linspace(mel(20),mel(8000),130);freq=mel(np.arange(257)*16000/512)
 lower=(freq[:,None]-edges[:-2])/(edges[1:-1]-edges[:-2]);upper=(edges[2:]-freq[:,None])/(edges[2:]-edges[1:-1])
 bank=np.maximum(0,np.minimum(lower,upper))
 fb=np.log(np.maximum(power@bank,1.192092955078125e-07)).astype(np.float32)
 fb=fb[:1024];fb=np.pad(fb,((0,max(0,1024-len(fb))),(0,0)))
 return ((fb+4.2677393)/(4.5689974*2))[None].astype(np.float32)


class Classifier:
 def __init__(self):
  import onnxruntime as ort
  root=model_root();options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
  self.session=ort.InferenceSession(str(root/'model_quantized.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
  self.labels=json.loads((root/'config.json').read_text(encoding='utf-8'))['id2label']
 def predict(self,audio):
  logits=self.session.run(None,{self.session.get_inputs()[0].name:features(audio)})[0][0]
  scores=1/(1+np.exp(-np.clip(logits,-50,50)));indices=np.argsort(scores)[::-1][:8]
  return [{'label':ALIASES.get(self.labels[str(i)],'audioset:'+self.labels[str(i)]),'confidence':float(scores[i]),'source':self.labels[str(i)]} for i in indices]
 def classify(self,wav,gate=lambda:None,progress=lambda done,total:None):
  with wave.open(str(wav),'rb') as audio:
   if audio.getframerate()!=RATE or audio.getnchannels()!=1 or audio.getsampwidth()!=2:raise ValueError('声音分类需要 16 kHz 单声道 PCM')
   count=audio.getnframes();result=[];hop=2*RATE;window=10*RATE;starts=range(0,count,hop)
   for i,start in enumerate(starts):
    gate();audio.setpos(start);samples=np.frombuffer(audio.readframes(min(window,count-start)),dtype='<i2').astype(np.float32)/32768
    end=start+len(samples)
    # All samples are passed to the classifier, including the final short tail.
    labels=[] if not np.any(samples) else self.predict(samples)
    result.append(dict(start=start/RATE,duration=(end-start)/RATE,labels=labels));progress(i+1,len(starts))
    if end==count:break
   return result


class WindowsAudioWorker:
 def __init__(self,store,pipeline):self.pipeline=pipeline;self.classifier=None;self.last_wav=None;self.events=[]
 def classify(self,wav,gate):
  if self.classifier is None:self.classifier=Classifier()
  if str(wav)!=self.last_wav:self.events=self.classifier.classify(wav,gate);self.last_wav=str(wav)
  return self.events
 def analyze(self,wav,start,end):
  self.pipeline.gate()
  from .audio import verified_labels
  labels=verified_labels(self.events,start/RATE,end/RATE)
  with wave.open(str(wav),'rb') as source:
   source.setpos(start);raw=source.readframes(end-start)
  if not any(raw):return '数字静音'
  return '、'.join(labels) if labels else '未发现达到置信门槛的声音类别'
 def close(self):self.classifier=None;self.events=[];self.last_wav=None
