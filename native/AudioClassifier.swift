import Foundation
import SoundAnalysis
import AVFoundation

final class Observer: NSObject, SNResultsObserving {
 var rows:[[String:Any]]=[]
 var failed:String=""
 func request(_ request: SNRequest, didProduce result: SNResult) {
  guard let result=result as? SNClassificationResult else{return}
  let items=result.classifications.prefix(5).map{["label":$0.identifier,"confidence":$0.confidence] as [String:Any]}
  rows.append(["start":result.timeRange.start.seconds,"duration":result.timeRange.duration.seconds,"labels":items])
 }
 func request(_ request: SNRequest, didFailWithError error: Error) {failed=error.localizedDescription}
 func requestDidComplete(_ request: SNRequest) {}
}

do {
 guard CommandLine.arguments.count>1 else {throw NSError(domain:"audio-check",code:1)}
 let observer=Observer(),request=try SNClassifySoundRequest(classifierIdentifier:.version1)
 request.windowDuration=CMTime(seconds:2,preferredTimescale:48000);request.overlapFactor=0.5
 let analyzer=try SNAudioFileAnalyzer(url:URL(fileURLWithPath:CommandLine.arguments[1]))
 try analyzer.add(request,withObserver:observer);analyzer.analyze()
 guard observer.failed.isEmpty else {throw NSError(domain:observer.failed,code:2)}
 let data=try JSONSerialization.data(withJSONObject:observer.rows,options:[.sortedKeys]);FileHandle.standardOutput.write(data)
} catch {fputs("\(error)\n",stderr);exit(1)}
