import SwiftUI
import AppKit
import AVKit
import ImageIO
import Combine
import UniformTypeIdentifiers

struct MetaRow: Codable, Hashable { var name: String; var value: String }
struct MetaGroup: Codable, Hashable { var name: String; var rows: [MetaRow] }
struct ReferencePhoto: Codable, Identifiable, Hashable { var id:String;var path:String }
struct ReferenceGroup: Codable, Identifiable, Hashable { var id:String;var name:String;var photos:[ReferencePhoto] }
struct AudioSegment:Codable,Identifiable,Hashable { var time:Double;var end:Double;var track:Int;var text:String;var candidate:String?;var id:String { "\(track)-\(time)" } }
struct Asset: Codable, Identifiable, Hashable {
 var id: Int; var path: String; var name: String; var kind: String; var thumb: String
 var duration: Double; var size: Int64; var aiTags: [String]; var userTags: [String]
 var description: String; var status: String; var aiStatus: String; var favorite: Bool; var category: String
 var context:[String:String]?
 var analysisOverride:String?;var analyzedProfile:String?
 var metadata: [MetaGroup]; var error: String;var referenceGroups:[ReferenceGroup]?
 var audioStatus:String?;var audioSummary:String?;var audioError:String?;var audioSegments:[AudioSegment]?
 var width: Int; var height: Int; var fps: Double; var codec: String; var format: String; var colorTransfer: String; var audioState: String; var camera: String; var modifiedAt: Double
 var time: String { String(format: "%02d:%02d", Int(duration)/60, Int(duration)%60) }
 var needsAnalysis:Bool { aiStatus != "ready" }
 var needsAudio:Bool { kind == "video" && audioState != "无音频" && !["ready","none","queued","analyzing","waiting"].contains(audioStatus ?? "pending") }
 var needsQueue:Bool { needsAnalysis && !["queued","analyzing","waiting"].contains(aiStatus) }
 var analysisLabel:String? {
  if status == "error" { return "读取失败" }
  switch aiStatus { case "error":return "画面分析失败";case "queued":return "画面已排队";case "analyzing":return "正在分析画面";case "waiting":return "等待素材盘重新连接";default:break }
  switch audioStatus { case "error":return "声音分析失败";case "queued":return "声音已排队";case "analyzing":return "正在分析声音";case "waiting":return "等待素材盘重新连接";default:return nil }
 }
}
struct Root: Codable, Identifiable { var path: String; var message: String; var network_kind:String?; var project_context:String?; var id: String { path };var isNetwork:Bool { !(network_kind ?? "").isEmpty } }
struct Model: Codable, Identifiable {
 var id: String; var name: String; var tag: String; var use: String; var installed: Bool; var recommended: Bool
 var minimum_ram_gb: Int; var size: Int64
 var title:String { (recommended ? "推荐 · " : "") + name + (installed ? " · 已安装" : "") }
}
struct Change: Identifiable { var root: String; var added: Int; var changed: Int; var removed: Int; var pending: Int; var id: String { root } }
struct PersonReference:Codable,Identifiable { var id:String;var name:String;var count:Int }
struct ProjectStorage:Codable,Identifiable { var id:String;var name:String;var folder:String;var count:Int;var bytes:Int64 }
struct StorageInfo:Codable { var root:String;var database:Int64;var preview:Int64;var playback:Int64;var thumbnails:Int64;var models:Int64;var audioRuntime:Int64;var references:Int64;var limit:Int;var projects:[ProjectStorage] }

@MainActor final class SkimState:ObservableObject {
 @Published var id:Int? = nil;@Published var image:NSImage? = nil;@Published var ratio:CGFloat = 0
}
@MainActor final class TaskStatus:ObservableObject {
 @Published var message="就绪";@Published var total=0;@Published var completed=0;@Published var eta="";@Published var batchETA=""
}
func estimatedDuration(_ seconds:Int)->String { let minutes=max(1,(seconds+59)/60);return minutes<60 ? "\(minutes) 分钟" : "\(minutes/60) 小时 \(minutes%60) 分钟" }
struct SiriPalette {
 static let gradient=LinearGradient(colors:[Color(red:0.18,green:0.65,blue:1),Color(red:0.38,green:0.38,blue:1),Color(red:0.75,green:0.31,blue:0.96),Color(red:1,green:0.37,blue:0.66),Color(red:1,green:0.60,blue:0.39)],startPoint:.leading,endPoint:.trailing)
}
let precisionChoices:[(String,String)] = [("quick","简览 · 每条 1 帧"),("detail","概览 · 每条 3 帧"),("timeline30","稀疏 · 每 30 秒 1 帧"),("timeline3","标准 · 每 3 秒 1 帧"),("timeline1","精细 · 每 1 秒 1 帧"),("timeline1force","精细 · 口播也逐秒"),("timeline05","超精细 · 每 0.5 秒 1 帧")]

func precisionLabel(_ value:String)->String { precisionChoices.first(where:{$0.0 == value})?.1 ?? "跟随默认精度" }
struct SiriButtonStyle:ButtonStyle {
 var compact=false
 @Environment(\.isEnabled) private var enabled
 func makeBody(configuration:Configuration)->some View {
  configuration.label.font(compact ? .callout.weight(.medium) : .callout.weight(.semibold))
   .foregroundStyle(.white).padding(.horizontal,compact ? 11 : 15).padding(.vertical,compact ? 6 : 8)
   .background(SiriPalette.gradient,in:Capsule()).opacity(enabled ? (configuration.isPressed ? 0.75 : 1) : 0.38)
 }
}
@MainActor final class LibraryState: ObservableObject {
 @Published var assets: [Asset] = []; @Published var roots: [Root] = []; @Published var models: [Model] = []
 @Published var people:[PersonReference] = []; @Published var teamProducts:[PersonReference] = []
 @Published var storage:StorageInfo? = nil
 @Published var includeAudio=false
 @Published var model = ""; @Published var profile = "quick"; @Published var reference = ""; @Published var query = ""; @Published var scope: String? = "全部素材"
 @Published var kind = "全部类型"; @Published var sorting = "名称"; @Published var resolution = "全部分辨率"; @Published var orientation = "全部方向"; @Published var durationFilter = "全部时长"; @Published var fpsFilter = "全部帧率"; @Published var sizeFilter = "全部大小"; @Published var formatFilter = "全部格式"; @Published var codecFilter = "全部编码"; @Published var colorFilter = "全部颜色"; @Published var aiFilter = "全部分析状态"; @Published var audioFilter = "全部音频"; @Published var cameraFilter = "全部设备"; @Published var modifiedFilter = "全部日期"; @Published var selection = Set<Int>(); @Published var results: [Int]? = nil
 @Published var busy = false; @Published var paused = false; @Published var stopping = false; @Published var taskKind = ""
 let taskStatus=TaskStatus();let skim=SkimState();let playback=PlayerController()
 var message:String { get { taskStatus.message } set { taskStatus.message=newValue } }
 var total:Int { get { taskStatus.total } set { taskStatus.total=newValue } }
 var completed:Int { get { taskStatus.completed } set { taskStatus.completed=newValue } }
 var eta:String { get { taskStatus.eta } set { taskStatus.eta=newValue } }
 var active:Int? = nil
 @Published var changes: [Change] = []; @Published var showChanges = false; @Published var error: String? = nil
 @Published var showProjectContext=false; @Published var contextPaths:[String]=[]; @Published var contextAssetIDs:[Int]=[]; @Published var contextDraft:[String:String]=[:]; @Published var editingContext=false
 var logs: [String] = []; @Published var inspector = true; @Published var listView = false
 @Published var canUndo = false; @Published var download = ""; @Published var downloading = false
 @Published var downloadState="idle"; @Published var downloadModel=""; @Published var downloadCompleted:Int64=0; @Published var downloadTotal:Int64=0; @Published var verifyCompleted:Int64=0; @Published var verifyTotal:Int64=0; @Published var downloadSpeed=0.0; private var downloadRevision = -1
 @Published var searching = false; @Published var naturalQuery = false; @Published var searchDetail = ""; @Published var preparingAI = false
 @Published var matchTimes:[Int:Double] = [:]
 @Published var glow = false; @Published var marquee = false; @Published var glowStarted = Date(); @Published var page = 0
 private var process: Process?; private var input: FileHandle?; private var pending = Data(); private var generation = 0
 private var restoredPausedQueue = false
 private var quietUntilAnalysis = false
 private var searchShownAt=Date.distantPast;private var resultDelay:DispatchWorkItem?;private var prepareJob:DispatchWorkItem?;private var preparingKind="";private var scrolling=false;private var waveReady=false;private var prepareToken=UUID();private var preciseGeneration:Int? = nil
 private var debounce: DispatchWorkItem?; private var skimDebounce: DispatchWorkItem?; private var skimKey = ""; private var lastSkim = Date.distantPast;var selectingBand=false
 private var lastProgressAt: Date?; private var lastProgressCount = 0; private var averageUnitTime = 0.0
 private var timer: Timer?; private var keyMonitor:Any?;private var selectionAnchor:Int?; private var skippedChanges = ""; private var stderrHandle: FileHandle?; private var snapshotHasLoaded = false
 var selected: Asset? { assets.first { selection.contains($0.id) } }
 var filtered: [Asset] {
  let order = results.map { Dictionary(uniqueKeysWithValues: $0.enumerated().map { ($1, $0) }) }
  let rows = assets.filter { a in
   if let order, order[a.id] == nil { return false }
   if kind == "视频" && a.kind != "video" { return false }; if kind == "图片" && a.kind != "image" { return false }
   let edge=max(a.width,a.height)
   switch resolution { case "4K 及以上": if edge < 3840 { return false };case "2.5K / 1440p": if edge < 2560 || edge >= 3840 { return false };case "1080p": if edge < 1920 || edge >= 2560 { return false };case "720p": if edge < 1280 || edge >= 1920 { return false };case "720p 以下": if edge <= 0 || edge >= 1280 { return false };case "未知分辨率": if edge > 0 { return false };default: break }
   switch orientation { case "横向": if a.width <= a.height || a.height == 0 { return false };case "竖向": if a.height <= a.width || a.width == 0 { return false };case "方形": if a.width == 0 || a.width != a.height { return false };default: break }
   switch durationFilter { case "少于 10 秒": if a.kind != "video" || a.duration <= 0 || a.duration >= 10 { return false };case "10 秒至 1 分钟": if a.kind != "video" || a.duration < 10 || a.duration >= 60 { return false };case "1 至 5 分钟": if a.kind != "video" || a.duration < 60 || a.duration >= 300 { return false };case "5 分钟以上": if a.kind != "video" || a.duration < 300 { return false };default: break }
   switch fpsFilter { case "低于 25 fps": if a.fps <= 0 || a.fps >= 25 { return false };case "25–30 fps": if a.fps < 25 || a.fps > 30.1 { return false };case "30–60 fps": if a.fps <= 30.1 || a.fps > 60.1 { return false };case "高于 60 fps": if a.fps <= 60.1 { return false };default: break }
   switch sizeFilter { case "小于 100 MB": if a.size >= 100_000_000 { return false };case "100 MB–1 GB": if a.size < 100_000_000 || a.size >= 1_000_000_000 { return false };case "1 GB 以上": if a.size < 1_000_000_000 { return false };default: break }
   if formatFilter != "全部格式" && a.format != formatFilter { return false }
   if codecFilter != "全部编码" && a.codec != codecFilter { return false }
   if audioFilter != "全部音频" && a.audioState != audioFilter { return false }
   if cameraFilter != "全部设备" && a.camera != cameraFilter { return false }
   if modifiedFilter != "全部日期" {
    let days=Date().timeIntervalSince1970-a.modifiedAt;let limit:Double = modifiedFilter == "最近 7 天" ? 7*86400 : modifiedFilter == "最近 30 天" ? 30*86400 : 365*86400
    if a.modifiedAt<=0 || days<0 || days>limit { return false }
   }
   if aiFilter == "已分析" && a.aiStatus != "ready" { return false };if aiFilter == "待分析" && a.aiStatus == "ready" { return false };if aiFilter == "分析失败" && a.aiStatus != "error" && a.audioStatus != "error" { return false }
   let hdr = ["smpte2084","arib-std-b67"].contains(a.colorTransfer)
   if colorFilter == "HDR（PQ / HLG）" && !hdr { return false }
   if colorFilter == "已标记 SDR" && (hdr || ["","unknown","unspecified","reserved"].contains(a.colorTransfer)) { return false }
   if colorFilter == "颜色未标记" && !["","unknown","unspecified","reserved"].contains(a.colorTransfer) { return false }
   switch scope ?? "全部素材" {
    case "收藏夹": return a.favorite
    case "待 AI 分析": return a.aiStatus != "ready" && a.aiStatus != "error" && a.status != "error"
    case "分析失败": return a.status == "error" || a.aiStatus == "error" || a.audioStatus == "error"
    default:
     if (scope ?? "").hasPrefix("folder:") { return a.path.hasPrefix(String(scope!.dropFirst(7)) + "/") }
     if (scope ?? "").hasPrefix("collection:") { return a.context?["project"] == String(scope!.dropFirst(11)) }
     if (scope ?? "").hasPrefix("category:") { return a.category == String(scope!.dropFirst(9)) }
     return true
   }
  }
  return rows.sorted { a,b in
   if sorting == "时长" { return a.duration > b.duration };if sorting == "文件大小" { return a.size > b.size };if sorting == "分辨率" { return a.width*a.height > b.width*b.height };if sorting == "帧率" { return a.fps > b.fps }
   if sorting == "相关程度", let order { return (order[a.id] ?? 99999) < (order[b.id] ?? 99999) }
   return a.name.localizedStandardCompare(b.name) == .orderedAscending
  }
 }
 var filterCount:Int { [kind != "全部类型",resolution != "全部分辨率",orientation != "全部方向",durationFilter != "全部时长",fpsFilter != "全部帧率",sizeFilter != "全部大小",formatFilter != "全部格式",codecFilter != "全部编码",colorFilter != "全部颜色",aiFilter != "全部分析状态",audioFilter != "全部音频",cameraFilter != "全部设备",modifiedFilter != "全部日期"].filter{$0}.count }
 func clearFilters() { kind="全部类型";resolution="全部分辨率";orientation="全部方向";durationFilter="全部时长";fpsFilter="全部帧率";sizeFilter="全部大小";formatFilter="全部格式";codecFilter="全部编码";colorFilter="全部颜色";aiFilter="全部分析状态";audioFilter="全部音频";cameraFilter="全部设备";modifiedFilter="全部日期";page=0 }
 var filterFingerprint:String { [kind,resolution,orientation,durationFilter,fpsFilter,sizeFilter,formatFilter,codecFilter,colorFilter,aiFilter,audioFilter,cameraFilter,modifiedFilter].joined(separator:"|") }
 func isNatural(_ text:String)->Bool {
  let q=text.trimmingCharacters(in:.whitespacesAndNewlines)
  if q.split(whereSeparator:{$0.isWhitespace}).count>1 { return true }
  let pattern="(一个人|有人|人物|镜头|画面).*(坐|站|走|看|拿|操作|前|后|里|上|下)|(?:正在|坐在|站在|走向|拿着|前面|后面|旁边|里面|上面|下面|拍摄|展示|使用|包含|寻找|找出|帮我找)"
  let chinese=q.unicodeScalars.filter { (0x4E00...0x9FFF).contains($0.value) }.count
  let descriptive="银色|黑色|白色|红色|蓝色|深色|浅色|合上|合盖|闭合|打开|展开|亮起|发光|放在|拿起|拿着|特写|并排|左边|右边|正面|背面|侧面|两个|两台|同框|坐着|站着"
  let quantity="(两|二|三|四|[2-9])\\s*(台|部|款|个|件).*(电脑|笔记本|手机|平板|相机)|(?:多台|多部|多款|同时|同框).*(电脑|笔记本|手机|平板|相机)"
  return q.range(of:pattern,options:.regularExpression) != nil || q.range(of:quantity,options:.regularExpression) != nil || chinese>=9 || (chinese>=5 && q.range(of:descriptive,options:.regularExpression) != nil)
 }
 var title: String {
  if (scope ?? "").hasPrefix("folder:") { return URL(fileURLWithPath: String(scope!.dropFirst(7))).lastPathComponent }
  if (scope ?? "").hasPrefix("category:") { return String(scope!.dropFirst(9)) }
  if (scope ?? "").hasPrefix("collection:") { return String(scope!.dropFirst(11)) }
  return scope ?? "全部素材"
 }
 func scopeCount(_ name:String)->Int {
  switch name {
   case "全部素材": return assets.count
   case "收藏夹": return assets.filter { $0.favorite }.count
   case "待 AI 分析": return assets.filter { $0.aiStatus != "ready" && $0.aiStatus != "error" && $0.status != "error" }.count
   default: return assets.filter { $0.status == "error" || $0.aiStatus == "error" || $0.audioStatus == "error" }.count
  }
 }
 var materialPage: Bool { scope != "AI 设置" && scope != "素材文件夹" && scope != "存储管理" }
 func decode<T: Decodable>(_ value: Any?, as type: T.Type) -> T? {
  guard let value, let data = try? JSONSerialization.data(withJSONObject: value) else { return nil }
  return try? JSONDecoder().decode(type, from: data)
 }
 func start() {
  if process != nil { return }
  if keyMonitor == nil { keyMonitor=NSEvent.addLocalMonitorForEvents(matching:.keyDown) { [weak self] event in
   guard let self,self.materialPage,event.window === NSApp.mainWindow,event.window?.attachedSheet == nil else { return event }
   let modifiers=event.modifierFlags.intersection([.command,.control,.option,.shift])
   guard modifiers == .command,(event.charactersIgnoringModifiers?.lowercased() == "a" || event.keyCode == 0) else { return event }
   if event.window?.firstResponder is NSTextView || event.window?.firstResponder is NSTextField { return event }
   let rows=self.filtered;self.selection=Set(rows.map(\.id));self.selectionAnchor=rows.first?.id;return nil
  } }
  let args = CommandLine.arguments
  quietUntilAnalysis=args.contains("--open-folder")
  let backend = Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/FrameShelfCore")
  let p = Process(); let out = Pipe(); let inp = Pipe(); let err = Pipe()
  if let i = args.firstIndex(of: "--development-backend"), args.count > i+2 {
   p.executableURL = URL(fileURLWithPath: args[i+1]); p.arguments = [args[i+2], "--native-backend"]
  } else { p.executableURL = backend; p.arguments = ["--native-backend"] }
  if let i = args.firstIndex(of: "--data"), args.count > i+1 { p.arguments! += ["--data",args[i+1]] }
  else if let data=Bundle.main.object(forInfoDictionaryKey:"FrameShelfTestDataDirectory") as? String { p.arguments! += ["--data",data] }
  p.standardInput = inp; p.standardOutput = out; p.standardError = err; input = inp.fileHandleForWriting
  out.fileHandleForReading.readabilityHandler = { [weak self] handle in
   let data = handle.availableData
   DispatchQueue.main.async {
    guard let self else { return }
    if data.isEmpty { handle.readabilityHandler = nil; if self.process?.isRunning != true { self.busy = false; self.error = "本地核心已退出，请重新打开软件。" }; return }
    self.pending.append(data)
    while let range = self.pending.range(of: Data([10])) {
     let line = self.pending.subdata(in: 0..<range.lowerBound); self.pending.removeSubrange(0...range.lowerBound)
     if let object = try? JSONSerialization.jsonObject(with: line) as? [String:Any] { self.receive(object) }
    }
   }
  }
  err.fileHandleForReading.readabilityHandler = { handle in _ = handle.availableData }
  do { try p.run(); process = p;if !args.contains("--restore-paused") && !quietUntilAnalysis { send(["op":"models"]);send(["op":"check","initial":true]) } }
  catch { self.error = "无法启动本地核心：\(error.localizedDescription)" }
  timer = Timer.scheduledTimer(withTimeInterval: 15, repeats: true) { [weak self] _ in DispatchQueue.main.async {
   guard let self, !self.busy, !self.quietUntilAnalysis else { return }; self.send(["op":"check"])
  }}
 }
 func send(_ value: [String: Any]) {
  guard let data = try? JSONSerialization.data(withJSONObject: value) else { return }
  do { try input?.write(contentsOf: data + Data([10])) } catch { self.error = "与本地核心的连接已中断。" }
 }
 func applyDownload(_ status:[String:Any]) {
  let revision=(status["revision"] as? NSNumber)?.intValue ?? 0;guard revision>=downloadRevision else { return };downloadRevision=revision
  let previous=downloadState;downloadState=status["state"] as? String ?? "idle";download=status["message"] as? String ?? "";downloadModel=status["model_id"] as? String ?? ""
  downloadCompleted=(status["completed"] as? NSNumber)?.int64Value ?? 0;downloadTotal=(status["total"] as? NSNumber)?.int64Value ?? 0
  verifyCompleted=(status["phase_completed"] as? NSNumber)?.int64Value ?? 0;verifyTotal=(status["phase_total"] as? NSNumber)?.int64Value ?? 0;downloadSpeed=(status["speed_mbps"] as? NSNumber)?.doubleValue ?? 0
  downloading=["downloading","verifying","installing"].contains(downloadState)
  if downloadState == "ready" && previous != "ready" { send(["op":"models"]) }
 }
 func receive(_ d: [String: Any]) {
  switch d["event"] as? String {
   case "snapshot":
    assets = decode(d["assets"],as:[Asset].self) ?? assets; roots = decode(d["roots"],as:[Root].self) ?? roots
    selection.formIntersection(Set(assets.map(\.id))); if let selected { send(["op":"metadata","id":selected.id]) };model = d["model"] as? String ?? ""; profile = d["profile"] as? String ?? "quick";reference = d["reference"] as? String ?? ""
    if let catalog = d["catalog"] as? [String:Any] { models = decode(catalog["models"],as:[Model].self) ?? models };people=decode(d["people"],as:[PersonReference].self) ?? [];teamProducts=decode(d["teamProducts"],as:[PersonReference].self) ?? []
    canUndo = d["canUndo"] as? Bool ?? false
    if let status = d["download"] as? [String:Any] { applyDownload(status) }
    if snapshotHasLoaded && !query.isEmpty && taskKind != "precise" { searchChanged() }; snapshotHasLoaded = true
    if !restoredPausedQueue {
     restoredPausedQueue=true
     let args=CommandLine.arguments
     if let i=args.firstIndex(of:"--open-folder"),i+1<args.count { scope="folder:"+args[i+1] }
     if let i=args.firstIndex(of:"--restore-paused"),i+1<args.count,
        let data=try? Data(contentsOf:URL(fileURLWithPath:args[i+1])),
        let plan=(try? JSONSerialization.jsonObject(with:data)) as? [String:Any],
        let paths=plan["paths"] as? [String],!paths.isEmpty {
      if let folder=plan["folder"] as? String { scope="folder:"+folder }
      send(["op":"analyze","paths":paths,"paused":true])
     }
     if let i=args.firstIndex(of:"--resume-analysis"),i+1<args.count,
        let data=try? Data(contentsOf:URL(fileURLWithPath:args[i+1])),
        let plan=(try? JSONSerialization.jsonObject(with:data)) as? [String:Any],
        let paths=plan["paths"] as? [String],!paths.isEmpty {
      if let folder=plan["folder"] as? String { scope="folder:"+folder }
      send(["op":"analyze","paths":paths,"include_audio":plan["include_audio"] as? Bool ?? false])
     }
    }
   case "metadata":
    if let ident=d["id"] as? Int,let i=assets.firstIndex(where:{$0.id==ident}),let groups=decode(d["groups"],as:[MetaGroup].self) { assets[i].metadata=groups;assets[i].referenceGroups=decode(d["references"],as:[ReferenceGroup].self) ?? [];assets[i].audioSegments=decode(d["audioSegments"],as:[AudioSegment].self) ?? [] }
   case "playback_prepared":
    if let ident=d["id"] as? Int,let ticket=d["ticket"] as? String { playback.prepared(id:ident,ticket:ticket,path:d["path"] as? String,error:d["error"] as? String) }
   case "assets_delta":
    if let updates=decode(d["assets"],as:[Asset].self) {
     var positions=Dictionary(uniqueKeysWithValues:assets.enumerated().map { ($1.id,$0) })
     var next=assets
     for item in updates {
      if let i=positions[item.id] {
       var updated=item
       if next[i].path==item.path && next[i].size==item.size { updated.metadata=next[i].metadata;updated.referenceGroups=next[i].referenceGroups;updated.audioSegments=next[i].audioSegments }
       next[i]=updated
      } else { positions[item.id]=next.count;next.append(item) }
     }
     assets=next
     if let selected,updates.contains(where:{$0.id==selected.id && $0.audioStatus == "ready"}) { send(["op":"metadata","id":selected.id]) }
     if !query.isEmpty && taskKind != "precise" && !busy { searchChanged() }
    }
   case "roots": roots = decode(d["roots"],as:[Root].self) ?? roots
   case "storage": storage = decode(d["data"],as:StorageInfo.self)
   case "task":
    let state = d["state"] as? String ?? "";let wasBusy=busy;let nextBusy=state == "running";if busy != nextBusy { busy=nextBusy };let nextKind=d["kind"] as? String ?? "";if taskKind != nextKind { taskKind=nextKind }
    if !wasBusy && busy { paused = false; stopping = false; lastProgressAt=nil;lastProgressCount=0;averageUnitTime=0;eta="正在估算";taskStatus.batchETA="预计总用时：正在估算" }
    if busy,let reportedPaused=d["paused"] as? Bool { paused=reportedPaused }
    if !busy { paused = false; stopping = false; active = nil;glow = false;marquee=false }
    if !stopping { message = d["message"] as? String ?? message }
    let nextTotal = d["total"] as? Int ?? total; let nextCompleted = d["completed"] as? Int ?? completed
    if nextTotal != total { lastProgressAt=nil;lastProgressCount=0;averageUnitTime=0 }
    if busy && !paused && !stopping && nextCompleted > lastProgressCount {
     if let start=lastProgressAt { let step=Date().timeIntervalSince(start)/Double(nextCompleted-lastProgressCount);if step>0 { averageUnitTime=averageUnitTime == 0 ? step : (averageUnitTime*0.7+step*0.3) } }
     lastProgressAt=Date();lastProgressCount=nextCompleted
    }
    total=nextTotal;completed=nextCompleted
    if busy && !paused && averageUnitTime>0 && total>completed { let seconds=Int(averageUnitTime*Double(total-completed));let prefix=(d["unit"] as? String == "frames") ? "当前素材约 " : "约 ";eta=seconds<60 ? "\(prefix)\(max(1,seconds)) 秒" : "\(prefix)\(max(1,(seconds+59)/60)) 分钟" }
    if let batchTotal=d["batchTotal"] as? Int,let batchRemaining=d["batchRemaining"] as? Int { taskStatus.batchETA="预计总用时 \(estimatedDuration(batchTotal)) · 剩余 \(estimatedDuration(batchRemaining))" }
    if paused { eta="已暂停" };if !busy { eta="";taskStatus.batchETA="" }
    if state == "error" { error = message };if !busy && taskKind == "precise" && state != "finished" && preciseGeneration == generation { searching=false;searchDetail=message };appendLog(message)
   case "asset": active = (d["phase"] as? String == "started") ? d["id"] as? Int : nil
   case "log": appendLog(d["message"] as? String ?? "")
   case "model_status": if let status=d["status"] as? [String:Any] { applyDownload(status) }
   case "error": error = d["message"] as? String;if !busy && !preparingAI { marquee=false;glow=false };appendLog(error ?? "")
   case "search_progress":
    if d["generation"] as? Int == generation && d["query"] as? String == query,let done=d["done"] as? Int,let total=d["total"] as? Int,done<total { searchDetail="正在准备画面索引 \(done) / \(total)" }
   case "search":
    if d["generation"] as? Int == generation && d["query"] as? String == query {
     let incoming=d["ids"] as? [Int] ?? [];let mode=d["mode"] as? String ?? "";let ticket=generation;let current=query
     let moments=Dictionary(uniqueKeysWithValues:(d["hits"] as? [String:Double] ?? [:]).compactMap { key,value in Int(key).map { ($0,value) } })
     resultDelay?.cancel()
     let reveal=DispatchWorkItem { [weak self] in guard let self,self.generation==ticket,self.query==current else { return }
      withAnimation(.timingCurve(0.22,1,0.36,1,duration:0.36)) { self.searchDetail=mode;self.results=incoming;self.matchTimes=moments;self.searching=false;self.page=0 }
      if !self.busy { self.message=mode }
     }
     resultDelay=reveal;DispatchQueue.main.asyncAfter(deadline:.now()+max(0,0.85-Date().timeIntervalSince(searchShownAt)),execute:reveal)
    }
   case "changes":
    let items = d["changes"] as? [[String:Any]] ?? []; changes = items.map { Change(root:$0["root"] as? String ?? "",added:$0["added"] as? Int ?? 0,changed:$0["changed"] as? Int ?? 0,removed:$0["removed"] as? Int ?? 0,pending:$0["pending"] as? Int ?? 0) }
    let signature = d["signature"] as? String ?? String(describing: items)
    if d["initial"] as? Bool == true { showChanges = !changes.isEmpty; skippedChanges = signature }
    else if !busy && signature != skippedChanges && !showChanges { skippedChanges = signature; scanChanged() }
   case "frame":
    if d["key"] as? String == skimKey, d["id"] as? Int == skim.id, let encoded = d["jpeg"] as? String, let data = Data(base64Encoded: encoded) { skim.image = NSImage(data:data) }
   default: break
  }
 }
 func appendLog(_ text: String) { if !text.isEmpty { logs.append(text); if logs.count > 500 { logs.removeFirst(logs.count-500) } } }
 func setQuery(_ value:String) {
  guard value != query else { return };if !materialPage && !value.isEmpty { scope="全部素材" };query=value;searchChanged()
 }
 func searchChanged() {
  if preparingAI && preparingKind == "precise" { cancelPreparation() }
  if busy && taskKind == "precise" && !stopping { stopping=true;send(["op":"stop"]) }
  generation += 1;debounce?.cancel();resultDelay?.cancel();page = 0
  if query.isEmpty { withAnimation(.easeOut(duration:0.22)) { results=nil;searching=false };matchTimes=[:];searchDetail="";if sorting=="相关程度" { sorting="名称" };send(["op":"cancel_search"]);return }
  naturalQuery=isNatural(query);searchDetail=naturalQuery ? "正在理解画面描述" : "正在查找匹配素材";sorting="相关程度";searchShownAt=Date()
  withAnimation(.easeOut(duration:0.20)) { results=[];searching=true }
  let q=query;let g=generation
  let job=DispatchWorkItem { [weak self] in self?.send(["op":"search","query":q,"generation":g]) };debounce=job
  DispatchQueue.main.asyncAfter(deadline:.now()+(naturalQuery ? 0.16 : 0.02),execute:job)
 }
 func cancelPreparation() { prepareJob?.cancel();prepareJob=nil;preparingAI=false;preparingKind="";waveReady=false;glow=false;marquee=false }
 func waveFinished() { guard preparingAI && !waveReady else { return };waveReady=true;marquee=true;DispatchQueue.main.asyncAfter(deadline:.now()+0.25) { [weak self] in self?.launchPreparedIfReady() } }
 func launchPreparedIfReady() { guard preparingAI,waveReady,!scrolling,let job=prepareJob else { return };prepareJob=nil;job.perform() }
 func prepare(_ kind:String,_ request:[String:Any]) {
  guard !busy && !preparingAI else { return }
  preparingAI=true;preparingKind=kind;waveReady=false;marquee=false;prepareToken=UUID();let token=prepareToken;glowStarted=Date();glow=true
  message=kind == "precise" ? "正在准备 AI 搜索" : "正在准备 AI 分析"
  let job=DispatchWorkItem { [weak self] in guard let self,self.preparingAI,self.preparingKind==kind else { return }
   self.preparingAI=false;self.preparingKind="";self.send(request)
  }
  prepareJob=job;DispatchQueue.main.asyncAfter(deadline:.now()+2.5) { [weak self] in guard let self,self.preparingAI,self.preparingKind==kind,self.prepareToken==token else { return };self.waveFinished() }
 }
 func precise() {
  if query.isEmpty || busy || preparingAI { return };if model.isEmpty { error="请先选择要使用的本地模型。已下载的模型不会自动启用。";return }
  generation += 1;preciseGeneration=generation;debounce?.cancel();resultDelay?.cancel();send(["op":"cancel_search"])
  results=[];searching=true;naturalQuery=true;searchShownAt=Date();searchDetail="正在深入比较画面描述"
  prepare("precise",["op":"precise","query":query,"generation":generation])
 }
 func analyze() {
  if preparingAI || (busy && taskKind != "analyze") { return }
  let chosen=filtered.filter { ($0.needsQueue || (includeAudio && $0.needsAudio)) && (selection.isEmpty || selection.contains($0.id)) }
  if model.isEmpty && chosen.contains(where:{$0.needsQueue}) { scope="AI 设置";error="先在 AI 设置中启用推荐模型，即可开始分析。";return }
  let paths=chosen.map(\.path)
  if !paths.isEmpty { quietUntilAnalysis=false;if busy { send(["op":"analyze","paths":paths,"include_audio":includeAudio]) } else { prepare("analyze",["op":"analyze","paths":paths,"include_audio":includeAudio]) } }
 }
 func analyzeOne(_ asset:Asset,force:Bool=false) {
  if busy || preparingAI { return };if model.isEmpty { error="请先选择要使用的本地模型。已下载的模型不会自动启用。";return }
  quietUntilAnalysis=false;prepare("analyze",["op":"analyze","paths":[asset.path],"force":force])
 }
 func setPrecision(_ value:String,for asset:Asset) {
  let ids=selection.contains(asset.id) ? Array(selection) : [asset.id]
  send(["op":"assetProfile","ids":ids,"value":value])
 }
 func openInspector(_ asset:Asset) { selection=[asset.id];inspector=true }
 func scanChanged() { send(["op":"scan","roots":changes.map(\.root)]); showChanges = false }
 func pause() { paused.toggle();lastProgressAt=nil;eta=paused ? "已暂停" : "正在估算";send(["op":"pause","paused":paused]);if !paused { send(["op":"models"]) };message = paused ? "已暂停队列，当前调用结束后暂停" : "任务继续" }
 func stop() { if preparingAI { let wasSearch=preparingKind == "precise";cancelPreparation();message="已停止";if wasSearch { searching=false;searchDetail="已停止 AI 搜索" };return };stopping=true;paused=false;marquee=false;message="正在停止，已完成的结果会保留";send(["op":"stop"]) }
 func addFolder() {
  if busy && taskKind != "scan" { error="请先停止当前分析，再添加素材。";return }
  let panel=NSOpenPanel();panel.canChooseFiles=true;panel.canChooseDirectories=true;panel.allowsMultipleSelection=true
  panel.title="添加照片和视频";panel.message="选择照片、视频或文件夹。选择文件夹时会包含其中的子文件夹。";panel.prompt="添加"
  panel.begin { [weak self] response in
   guard response == .OK else { return }
   DispatchQueue.main.async { [weak self] in self?.importSources(panel.urls) }
  }
 }
 func importSources(_ urls:[URL]) {
  guard !urls.isEmpty else { return };if busy && taskKind != "scan" { error="请先停止当前分析，再添加素材。";return }
  scope="全部素材";setQuery("");results=nil
  send(["op":"importSources","paths":urls.map(\.path)])
 }
 func editSelectedContext() {
  guard let asset=selected else { return }
  contextAssetIDs=Array(selection);contextPaths=[asset.path];contextDraft=asset.context ?? [:];editingContext=true;showProjectContext=true
 }
 func editContext(_ root:Root) {
  contextAssetIDs=[];contextPaths=[root.path];editingContext=true
  if let raw=root.project_context?.data(using:.utf8),let value=(try? JSONSerialization.jsonObject(with:raw)) as? [String:String] { contextDraft=value } else { contextDraft=[:] }
  showProjectContext=true
 }
 func saveContext(_ value:[String:String],products:[[String:Any]]) {
  if !contextAssetIDs.isEmpty { send(["op":"saveAssetContext","ids":contextAssetIDs,"context":value,"products":products]) }
  else if editingContext,let path=contextPaths.first { send(["op":"saveContext","path":path,"context":value,"products":products]) }
  else { scope="全部素材";setQuery("");results=nil;send(["op":"addFolders","paths":contextPaths,"context":value,"products":products]) }
  showProjectContext=false
 }
 func clearSelection() { selection=[];selectionAnchor=nil }
 func selectBand(_ ids:Set<Int>) { selection=ids;selectionAnchor=filtered.first(where:{ids.contains($0.id)})?.id }
 func select(_ asset: Asset) {
  NSApp.keyWindow?.makeFirstResponder(nil)
  let flags=NSEvent.modifierFlags
  if flags.contains(.shift),let anchor=selectionAnchor {
   let ids=filtered.map(\.id)
   if let first=ids.firstIndex(of:anchor),let last=ids.firstIndex(of:asset.id) { let range=Set(ids[min(first,last)...max(first,last)]);selection=flags.contains(.command) ? selection.union(range) : range;return }
  }
  if flags.contains(.command) { if selection.contains(asset.id) { selection.remove(asset.id) } else { selection.insert(asset.id) } } else { selection = [asset.id] }
  selectionAnchor=asset.id
 }
 func setScrolling(_ value:Bool) { scrolling=value;if value { leaveSkim() } else if waveReady { launchPreparedIfReady() } }
 func skim(_ asset: Asset,ratio: CGFloat) {
  guard !scrolling && !selectingBand else { return };skim.ratio=ratio
  if skim.id != asset.id { skim.image=nil;skim.id=asset.id;skimKey=UUID().uuidString;lastSkim = .distantPast }
  skimDebounce?.cancel();let key=skimKey
  let job=DispatchWorkItem { [weak self] in
   guard let self,self.skimKey==key,self.skim.id==asset.id,!self.scrolling else { return }
   self.lastSkim=Date();self.send(["op":"skim","id":asset.id,"key":key,"seconds":max(0,asset.duration*Double(self.skim.ratio))])
  }
  skimDebounce=job;let delay=max(0,0.055-Date().timeIntervalSince(lastSkim));DispatchQueue.main.asyncAfter(deadline:.now()+delay,execute:job)
 }
 func leaveSkim() { skimDebounce?.cancel();guard skim.id != nil else { return };skim.id=nil;skim.image=nil;skimKey="";send(["op":"release"]) }
 func shutdown() { playback.stop();timer?.invalidate();if let keyMonitor { NSEvent.removeMonitor(keyMonitor);self.keyMonitor=nil };debounce?.cancel();resultDelay?.cancel();prepareJob?.cancel();skimDebounce?.cancel(); send(["op":"stop"]); try? input?.close(); process = nil }
}

@MainActor final class Thumbnails {
 static let shared=Thumbnails()
 private let cache=NSCache<NSString,NSImage>()
 private let queue:OperationQueue = { let q=OperationQueue();q.name="FrameShelf.thumbnail-decode";q.qualityOfService = .userInitiated;q.maxConcurrentOperationCount=3;return q }()
 private var pending:[String:[(NSImage?)->Void]]=[:]
 private init() { cache.countLimit=256;cache.totalCostLimit=96*1024*1024 }
 func load(_ path:String,completion:@escaping(NSImage?)->Void) {
  guard !path.isEmpty else { completion(nil);return }
  if let image=cache.object(forKey:path as NSString) { completion(image);return }
  if pending[path] != nil { pending[path]?.append(completion);return }
  pending[path]=[completion]
  queue.addOperation { [weak self] in
   let url=URL(fileURLWithPath:path) as CFURL
   let source=CGImageSourceCreateWithURL(url,nil)
   let options:[CFString:Any]=[kCGImageSourceCreateThumbnailFromImageAlways:true,kCGImageSourceCreateThumbnailWithTransform:true,kCGImageSourceShouldCacheImmediately:true,kCGImageSourceThumbnailMaxPixelSize:800]
   let decoded=source.flatMap { CGImageSourceCreateThumbnailAtIndex($0,0,options as CFDictionary) }
   DispatchQueue.main.async { [weak self] in
    guard let self else { return }
    let image=decoded.map { NSImage(cgImage:$0,size:.zero) }
    if let image,let decoded { self.cache.setObject(image,forKey:path as NSString,cost:decoded.width*decoded.height*4) }
    let callbacks=self.pending.removeValue(forKey:path) ?? []
    callbacks.forEach { $0(image) }
   }
  }
 }
}
struct Poster: View {
 var asset: Asset;var image:NSImage? = nil
 @State private var thumbnail:NSImage?;@State private var requestedPath=""
 private func requestThumbnail() {
  let path=asset.thumb;requestedPath=path;thumbnail=nil
  Thumbnails.shared.load(path) { result in if requestedPath==path { thumbnail=result } }
 }
 var body: some View {
  GeometryReader { geo in
   ZStack {
    Color.black.opacity(0.92)
    if let picture=image ?? thumbnail { Image(nsImage:picture).resizable().aspectRatio(contentMode:.fill).frame(width:geo.size.width,height:geo.size.height).clipped() }
    else { Image(systemName:asset.kind == "video" ? "film" : "photo").font(.largeTitle).foregroundStyle(.gray) }
   }
  }.aspectRatio(16/9,contentMode:.fit).clipShape(RoundedRectangle(cornerRadius:8,style:.continuous))
   .onChange(of:asset.thumb,initial:true) { _,_ in requestThumbnail() }
 }
}
struct AssetCard: View {
 @EnvironmentObject var state: LibraryState; var asset: Asset;@ObservedObject var skim:SkimState;@State private var cardWidth:CGFloat=200
 var body: some View {
  VStack(alignment:.leading,spacing:8) {
   Poster(asset:asset,image:skim.id == asset.id ? skim.image : nil)
    .overlay(alignment:.bottomTrailing) { if asset.kind == "video" { Text(asset.time).font(.caption.monospacedDigit().weight(.semibold)).padding(.horizontal,6).padding(.vertical,3).background(.black.opacity(0.65),in:RoundedRectangle(cornerRadius:4)).foregroundStyle(.white).padding(6) } }
    .overlay(alignment:.bottomLeading) { if asset.kind == "video",let hit=state.matchTimes[asset.id],!state.query.isEmpty { Text("匹配约 \(Int(hit)/60):\(String(format:"%02d",Int(hit)%60))").font(.caption.monospacedDigit().weight(.semibold)).padding(.horizontal,6).padding(.vertical,3).background(.black.opacity(0.65),in:RoundedRectangle(cornerRadius:4)).foregroundStyle(.white).padding(6) } }
    .overlay { GeometryReader { geo in if skim.id == asset.id { Rectangle().fill(.white).frame(width:1.5).offset(x:geo.size.width*skim.ratio).shadow(color:.black,radius:1) } } }
    .onGeometryChange(for:CGFloat.self) { $0.size.width } action: { cardWidth=$0 }
    .onContinuousHover { phase in guard asset.kind == "video" else { return }; switch phase { case .active(let location): state.skim(asset,ratio:min(0.999,max(0,location.x/max(1,cardWidth)))); case .ended: if skim.id == asset.id { state.leaveSkim() } } }
   HStack { Text(asset.name).font(.callout.weight(.semibold)).lineLimit(1).truncationMode(.middle); if asset.favorite { Image(systemName:"heart.fill").foregroundStyle(.tint).font(.caption) } }
   Text(asset.analysisLabel ?? ((asset.userTags+asset.aiTags).prefix(5).joined(separator:" · ").isEmpty ? (asset.status == "pending" ? "正在生成预览…" : asset.aiStatus == "ready" ? "已分析" : "待 AI 分析") : (asset.userTags+asset.aiTags).prefix(5).joined(separator:" · "))).font(.caption).foregroundStyle((asset.status == "error" || asset.aiStatus == "error" || asset.audioStatus == "error") ? Color.red : Color.secondary).lineLimit(1)
  }.padding(8).background(state.selection.contains(asset.id) ? Color.accentColor.opacity(0.13) : .clear,in:RoundedRectangle(cornerRadius:16,style:.continuous))
   .overlay { RoundedRectangle(cornerRadius:16,style:.continuous).stroke(state.selection.contains(asset.id) ? Color.accentColor : .clear,lineWidth:1.5) }
   .contentShape(Rectangle()).onTapGesture { state.select(asset) }
   .simultaneousGesture(TapGesture(count:2).onEnded { state.openInspector(asset) })
   .contextMenu { Button(asset.needsAnalysis ? "分析此素材" : "重新分析此素材",systemImage:"sparkles") { state.analyzeOne(asset,force:!asset.needsAnalysis) }.disabled(state.busy || state.preparingAI);AnalysisPrecisionMenu(asset:asset);Button("补充说明") { state.selection=[asset.id];state.editSelectedContext() }.disabled(state.busy);Button("移出素材库") { state.send(["op":"hideAssets","ids":[asset.id]]) }.disabled(state.busy);Button("在访达中显示",systemImage:"folder") { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:asset.path)]) }; Button("外部打开",systemImage:"arrow.up.right.square") { NSWorkspace.shared.open(URL(fileURLWithPath:asset.path)) } }
   .onDrag { NSItemProvider(contentsOf:URL(fileURLWithPath:asset.path)) ?? NSItemProvider() }
 }
}

struct AssetListRow:View {
 @EnvironmentObject var state:LibraryState
 var asset:Asset
 var body:some View {
  HStack(spacing:16) {
   Poster(asset:asset).frame(width:112)
   VStack(alignment:.leading,spacing:6) { Text(asset.name).font(.headline).lineLimit(1);Text(asset.analysisLabel ?? (asset.userTags+asset.aiTags).joined(separator:" · ")).font(.caption).foregroundStyle((asset.status == "error" || asset.aiStatus == "error" || asset.audioStatus == "error") ? Color.red : Color.secondary).lineLimit(1) }
   Spacer();Text(asset.kind == "video" ? asset.time : "图片").font(.callout.monospacedDigit())
  }.padding(8).frame(maxWidth:.infinity,alignment:.leading)
   .background(state.selection.contains(asset.id) ? Color.accentColor.opacity(0.13) : .clear,in:RoundedRectangle(cornerRadius:12,style:.continuous))
   .overlay { RoundedRectangle(cornerRadius:12,style:.continuous).stroke(state.selection.contains(asset.id) ? Color.accentColor : .clear,lineWidth:1.5) }
   .contentShape(Rectangle()).onTapGesture { state.select(asset) }
   .simultaneousGesture(TapGesture(count:2).onEnded { state.openInspector(asset) })
   .contextMenu { Button(asset.needsAnalysis ? "分析此素材" : "重新分析此素材",systemImage:"sparkles") { state.analyzeOne(asset,force:!asset.needsAnalysis) }.disabled(state.busy || state.preparingAI);AnalysisPrecisionMenu(asset:asset);Button("补充说明") { state.selection=[asset.id];state.editSelectedContext() }.disabled(state.busy);Button("移出素材库") { state.send(["op":"hideAssets","ids":[asset.id]]) }.disabled(state.busy);Button("在访达中显示",systemImage:"folder") { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:asset.path)]) };Button("外部打开",systemImage:"arrow.up.right.square") { NSWorkspace.shared.open(URL(fileURLWithPath:asset.path)) } }
   .onDrag { NSItemProvider(contentsOf:URL(fileURLWithPath:asset.path)) ?? NSItemProvider() }
 }
}
struct AnalysisPrecisionMenu:View {
 @EnvironmentObject var state:LibraryState
 var asset:Asset
 var body:some View {
  Menu("设置分析精度") {
   Button("跟随默认精度") { state.setPrecision("",for:asset) }
   Divider()
   ForEach(precisionChoices,id:\.0) { choice in Button(choice.1) { state.setPrecision(choice.0,for:asset) } }
  }.disabled(state.busy || state.preparingAI)
 }
}

struct AssetFrames:PreferenceKey {
 static let defaultValue:[Int:CGRect]=[:]
 static func reduce(value:inout [Int:CGRect],nextValue:()->[Int:CGRect]) { value.merge(nextValue(),uniquingKeysWith:{_,new in new}) }
}
struct AssetCollection:View {
 @EnvironmentObject var state:LibraryState
 var assets:[Asset];var listMode:Bool
 @State private var frames:[Int:CGRect]=[:];@State private var band:CGRect?;@State private var checked=false;@State private var blocked=false;@State private var original=Set<Int>()
 private let space="asset-collection"
 private func track<V:View>(_ view:V,id:Int)->some View {
  view.background { GeometryReader { geo in Color.clear.preference(key:AssetFrames.self,value:[id:geo.frame(in:.named(space))]) } }
 }
 private func dragChanged(_ value:DragGesture.Value,width:CGFloat) {
  if !checked {
   checked=true;blocked=value.startLocation.x<0 || value.startLocation.x>width-14 || frames.values.contains(where:{$0.contains(value.startLocation)})
   guard !blocked else { return }
   NSApp.keyWindow?.makeFirstResponder(nil);state.selectingBand=true;state.leaveSkim()
   original=NSEvent.modifierFlags.intersection([.command,.shift]).isEmpty ? [] : state.selection
  }
  guard !blocked else { return }
  let rect=CGRect(x:min(value.startLocation.x,value.location.x),y:min(value.startLocation.y,value.location.y),width:abs(value.location.x-value.startLocation.x),height:abs(value.location.y-value.startLocation.y))
  band=rect;state.selectBand(original.union(frames.compactMap { rect.intersects($0.value) ? $0.key : nil }))
 }
 var body:some View {
  GeometryReader { outer in
   ScrollView {
    Group {
     if listMode {
      LazyVStack(spacing:4) { ForEach(assets) { asset in track(AssetListRow(asset:asset),id:asset.id) } }
     } else {
      LazyVGrid(columns:[GridItem(.adaptive(minimum:200,maximum:300),spacing:8)],spacing:8) { ForEach(assets) { asset in track(AssetCard(asset:asset,skim:state.skim),id:asset.id) } }
     }
    }.padding(16).frame(minWidth:outer.size.width,minHeight:outer.size.height,alignment:.top)
   }
   .coordinateSpace(name:space)
   .onPreferenceChange(AssetFrames.self) { frames=$0 }
   .onScrollPhaseChange { _,phase in state.setScrolling(phase.isScrolling) }
   .simultaneousGesture(DragGesture(minimumDistance:3,coordinateSpace:.named(space)).onChanged { dragChanged($0,width:outer.size.width) }.onEnded { _ in band=nil;checked=false;blocked=false;state.selectingBand=false })
   .simultaneousGesture(SpatialTapGesture(coordinateSpace:.named(space)).onEnded { tap in
    if !frames.values.contains(where:{$0.contains(tap.location)}) { state.clearSelection() }
    NSApp.keyWindow?.makeFirstResponder(nil)
   })
   .overlay(alignment:.topLeading) { if let band { Rectangle().fill(Color.accentColor.opacity(0.13)).overlay { Rectangle().stroke(Color.accentColor.opacity(0.8),lineWidth:1) }.frame(width:band.width,height:band.height).offset(x:band.minX,y:band.minY).allowsHitTesting(false) } }
   .onChange(of:listMode) { _,_ in frames=[:];band=nil;checked=false;blocked=false;state.selectingBand=false }
   .onDisappear { state.selectingBand=false }
  }
 }
}

struct NativeVideo: NSViewRepresentable {
 var player:AVPlayer
 func makeNSView(context:Context) -> AVPlayerView { let view=AVPlayerView();view.controlsStyle = .inline;view.videoGravity = .resizeAspect;view.showsFullScreenToggleButton=true;view.player=player;return view }
 func updateNSView(_ view:AVPlayerView,context:Context) { if view.player !== player { view.player=player } }
 static func dismantleNSView(_ view:AVPlayerView,coordinator:()) { view.player?.pause();view.player=nil }
}
@MainActor final class PlayerController: ObservableObject {
 @Published var player: AVPlayer?; @Published var unsupported = false;@Published var preparing=false;@Published var notice=""
 private var observation: NSKeyValueObservation?
 private var ticket="";private var selected:Asset?;private var requested=false;private var prepare:((Int,String)->Void)?
 func stop() { player?.pause();player?.seek(to:.zero) }
 private func compatible(_ url:URL,asset:Asset) async -> Bool {
  do {
   let movie=AVURLAsset(url:url);let playable=try await movie.load(.isPlayable);let duration=CMTimeGetSeconds(try await movie.load(.duration))
   if !playable || !duration.isFinite || duration<=0 { return false }
   if asset.duration>2 && abs(duration-asset.duration)>max(2,asset.duration*0.02) { return false }
   if asset.audioState == "有音频" { let tracks=try await movie.loadTracks(withMediaType:.audio);if tracks.isEmpty { return false } }
   return true
  } catch { return false }
 }
 private func fallback(_ asset:Asset,_ current:String) {
  guard ticket==current,!requested else { return };requested=true;player=nil;preparing=true;prepare?(asset.id,current)
 }
 private func install(_ url:URL,asset:Asset,current:String,isCopy:Bool) {
  guard ticket==current else { return };preparing=false;unsupported=false
  let item=AVPlayerItem(url:url);player=AVPlayer(playerItem:item)
  observation=item.observe(\.status,options:[.new,.initial]) { [weak self] item,_ in
   if item.status == .failed { DispatchQueue.main.async {
    guard let self,self.ticket==current else { return }
    if isCopy { self.unsupported=true;self.notice="此视频无法在软件中播放，可用外部播放器打开。" }
    else { self.fallback(asset,current) }
   } }
  }
 }
 func load(_ asset: Asset?,prepare:@escaping (Int,String)->Void) {
  player?.pause();player=nil;observation=nil;unsupported=false;preparing=false;notice="";requested=false
  ticket=UUID().uuidString;let current=ticket;selected=asset;self.prepare=prepare
  guard let asset,asset.kind == "video" else { player = nil;return }
  let url=URL(fileURLWithPath:asset.path);preparing=true
  Task {
   let valid=await compatible(url,asset:asset)
   guard ticket==current else { return }
   if valid { install(url,asset:asset,current:current,isCopy:false) } else { fallback(asset,current) }
  }
 }
 func prepared(id:Int,ticket current:String,path:String?,error:String?) {
  guard ticket==current,let asset=selected,asset.id==id else { return }
  if let error { preparing=false;unsupported=true;notice=error;return }
  guard let path else { preparing=false;unsupported=true;notice="无法生成兼容预览。";return }
  let url=URL(fileURLWithPath:path)
  Task {
   let valid=await compatible(url,asset:asset)
   guard ticket==current else { return }
   if valid { install(url,asset:asset,current:current,isCopy:true) }
   else { preparing=false;unsupported=true;notice="无法完整读取兼容预览，可用外部播放器打开。" }
  }
 }
}
struct Chips: View {
 var tags: [String]
 var body: some View {
  FlowLayout(spacing:8) { ForEach(Array(tags.enumerated()),id:\.offset) { _,tag in Text(tag).font(.caption).padding(.horizontal,8).padding(.vertical,4).background(.quaternary,in:RoundedRectangle(cornerRadius:8,style:.continuous)) } }
 }
}
struct FlowLayout: Layout {
 var spacing: CGFloat
 func sizeThatFits(proposal: ProposedViewSize,subviews: Subviews,cache: inout ()) -> CGSize { arrange(width:proposal.width ?? 280,subviews:subviews).size }
 func placeSubviews(in bounds: CGRect,proposal: ProposedViewSize,subviews: Subviews,cache: inout ()) {
  let positions=arrange(width:bounds.width,subviews:subviews).points
  for (i,view) in subviews.enumerated() { view.place(at:CGPoint(x:bounds.minX+positions[i].x,y:bounds.minY+positions[i].y),proposal:.unspecified) }
 }
 func arrange(width:CGFloat,subviews:Subviews) -> (size:CGSize,points:[CGPoint]) {
  var x:CGFloat=0,y:CGFloat=0,h:CGFloat=0;var points=[CGPoint]()
  for view in subviews { let size=view.sizeThatFits(.unspecified);if x>0 && x+size.width>width { x=0;y+=h+spacing;h=0 };points.append(CGPoint(x:x,y:y));x+=size.width+spacing;h=max(h,size.height) }
  return (CGSize(width:width,height:y+h),points)
 }
}
struct InspectorView: View {
 @EnvironmentObject var state: LibraryState
 @ObservedObject var skim:SkimState
 @ObservedObject var playback:PlayerController
 @State private var tab="画面";@State private var tags="";@State private var category="";@State private var favorite=false
 @State private var expandedMetadata:Set<String>=[]
 @State private var shownReference:ReferencePhoto? = nil
 @State private var silent=false;@State private var silentPosition=0.0
 private let clock=Timer.publish(every:0.15,on:.main,in:.common).autoconnect()
 var body: some View {
  VStack(spacing:16) {
   if let asset=state.selected {
    HStack(alignment:.top) { Text(asset.name).font(.headline).textSelection(.enabled);Spacer();Button { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:asset.path)]) } label: { Image(systemName:"folder") }.help("在访达中显示") }
    ZStack {
     if asset.kind == "video",let player=playback.player,!playback.unsupported { NativeVideo(player:player).aspectRatio(asset.width > 0 && asset.height > 0 ? CGFloat(asset.width)/CGFloat(asset.height) : 16/9,contentMode:.fit).frame(maxHeight:360).clipShape(RoundedRectangle(cornerRadius:8,style:.continuous)) }
     else { Poster(asset:asset,image:(silent || playback.unsupported) && skim.id == asset.id ? skim.image : nil) }
     if playback.preparing { ProgressView("正在准备完整视频预览…").padding(12).background(.regularMaterial,in:RoundedRectangle(cornerRadius:10)) }
    }
    if asset.kind == "video",let hit=state.matchTimes[asset.id],!state.query.isEmpty {
     Button("跳转到匹配片段 · \(Int(hit)/60):\(String(format:"%02d",Int(hit)%60))",systemImage:"scope") {
      if playback.unsupported { silent=false;silentPosition=hit;state.skim(asset,ratio:CGFloat(hit/max(0.01,asset.duration))) }
      else { playback.player?.seek(to:CMTime(seconds:hit,preferredTimescale:600),toleranceBefore:.zero,toleranceAfter:.zero) }
     }.buttonStyle(.glass)
    }
    if playback.unsupported {
     if !playback.notice.isEmpty { Text(playback.notice).font(.caption).foregroundStyle(.secondary) }
     HStack { Button(silent ? "暂停无声预览" : "无声预览",systemImage:silent ? "pause.fill" : "play.fill") { silent.toggle() };Button("外部打开") { NSWorkspace.shared.open(URL(fileURLWithPath:asset.path)) } }.buttonStyle(.bordered)
     Slider(value:$silentPosition,in:0...max(0.01,asset.duration)).onChange(of:silentPosition) { _,v in if !silent { state.skim(asset,ratio:CGFloat(v/max(0.01,asset.duration))) } }
    }
    Picker("详情",selection:$tab) { Text("画面").tag("画面");Text("声音").tag("声音");Text("标签").tag("标签");Text("文件信息").tag("文件信息") }.pickerStyle(.segmented).labelsHidden()
    ScrollView {
     VStack(alignment:.leading,spacing:20) {
      if tab == "画面" {
       DisclosureGroup("分析设置") {
        Text("此素材的分析精度").font(.headline)
        Picker("分析精度",selection:Binding(get:{asset.analysisOverride ?? ""},set:{state.setPrecision($0,for:asset)})) {
         Text("跟随默认 · \(precisionLabel(state.profile))").tag("")
         ForEach(precisionChoices,id:\.0) { choice in Text(choice.1).tag(choice.0) }
        }.labelsHidden().disabled(state.busy || state.preparingAI)
        if asset.aiStatus == "ready" { Text("现有结果：\(precisionLabel(asset.analyzedProfile ?? ""))；修改精度后，右键选择重新分析。") .font(.caption).foregroundStyle(.secondary) }
        if asset.aiTags.contains("口播（自动简览）") { Text("这条素材检测为长口播，已自动按简览处理。如需逐秒查看，请选“口播也逐秒”并重新分析。") .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true) }
       }
       Text(asset.description.isEmpty ? "AI 分析后，这里会显示画面描述。" : asset.description).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled)
       if !asset.error.isEmpty { Text(asset.error).font(.caption).foregroundStyle(.red) }
       if !asset.aiTags.isEmpty { Text("AI 标签").font(.headline);Chips(tags:asset.aiTags) }
      } else if tab == "声音" {
       Text("声音分析").font(.headline)
       Text(asset.audioStatus == "ready" ? (asset.audioSummary ?? "") : asset.audioStatus == "none" ? "此素材没有可分析的音轨。" : asset.audioStatus == "error" ? "声音分析失败：\(asset.audioError ?? "")" : asset.audioStatus == "analyzing" ? "正在分析声音…" : "可在分析时勾选“分析声音”，按时间覆盖完整音轨。") .frame(maxWidth:.infinity,alignment:.leading)
       if let segments=asset.audioSegments,!segments.isEmpty {
        Text("声音结果为模型识别的候选，时间为片段范围，点击可跳转。") .font(.caption).foregroundStyle(.secondary)
        LazyVStack(alignment:.leading,spacing:8) { ForEach(segments) { segment in
         Button { playback.player?.seek(to:CMTime(seconds:segment.time,preferredTimescale:600),toleranceBefore:.zero,toleranceAfter:.zero) } label: {
          HStack(alignment:.top) { Text(String(format:"%02d:%02d",Int(segment.time)/60,Int(segment.time)%60)).monospacedDigit();Text(segment.text).frame(maxWidth:.infinity,alignment:.leading) }
         }.buttonStyle(.plain)
        } }
       }
      } else if tab == "标签" {
       Text("AI 标签").font(.headline);Chips(tags:asset.aiTags)
       Text("我的标签").font(.headline)
       TextField("用逗号分隔标签",text:$tags,axis:.vertical).lineLimit(3...6).textFieldStyle(.roundedBorder)
       TextField("分类",text:$category).textFieldStyle(.roundedBorder)
       Toggle("收藏",isOn:$favorite)
       Button("保存标记") { state.send(["op":"save","id":asset.id,"tags":tags.components(separatedBy:CharacterSet(charactersIn:",，\n")).map{$0.trimmingCharacters(in:.whitespacesAndNewlines)}.filter{!$0.isEmpty},"category":category,"favorite":favorite]) }.buttonStyle(.borderedProminent).disabled(state.busy)
      } else {
       ForEach(asset.metadata,id:\.name) { group in
        VStack(alignment:.leading,spacing:12) {
         Text(group.name).font(.headline)
         ForEach(group.rows,id:\.name) { row in
          if row.name == "补充说明" || row.value.count > 300 {
           let key=group.name+"."+row.name
           DisclosureGroup(isExpanded:Binding(get:{expandedMetadata.contains(key)},set:{if $0 { expandedMetadata.insert(key) } else { expandedMetadata.remove(key) }})) {
            Text(row.value).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled).padding(.top,6)
           } label: { HStack { Text(row.name);Spacer();Text("\(row.value.count) 字").foregroundStyle(.secondary) } }.font(.callout)
          } else { HStack(alignment:.top,spacing:12) { Text(row.name).foregroundStyle(.secondary).frame(width:80,alignment:.leading);Text(row.value).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled) }.font(.callout) }
         }
        };Divider()
       }
       if let refs=asset.referenceGroups,!refs.isEmpty {
        VStack(alignment:.leading,spacing:12) {
         Text("参考图片").font(.headline)
         Text("显示当前保存的参考资料；修改资料后，旧分析未必使用过当前图片。") .font(.caption).foregroundStyle(.secondary)
         ForEach(refs) { group in
          VStack(alignment:.leading,spacing:6) {
           Text(group.name).font(.callout)
           ScrollView(.horizontal) { HStack(spacing:8) { ForEach(group.photos) { photo in
            Button { shownReference=photo } label: {
             if let image=NSImage(contentsOfFile:photo.path) { Image(nsImage:image).resizable().scaledToFill().frame(width:76,height:76).clipped().clipShape(RoundedRectangle(cornerRadius:8)) }
             else { Image(systemName:"photo").frame(width:76,height:76) }
            }.buttonStyle(.plain).help("查看参考图片")
           } } }
          }
         }
        };Divider()
       }
       Text("颜色信息按文件标记显示；未记录的项目不作猜测。预览不自动套用 Log LUT。").font(.caption).foregroundStyle(.secondary)
       Text(asset.path).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
      }
     }.frame(maxWidth:.infinity,alignment:.leading).padding(.vertical,4)
    }
   } else { ContentUnavailableView("选择一个素材",systemImage:"info.circle",description:Text("预览、标签与文件信息会显示在这里。")) }
  }.padding(20).frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.top)
   .onChange(of:state.selected?.id,initial:true) { _,_ in
    silent=false;silentPosition=0;expandedMetadata.removeAll();playback.load(state.selected) { id,ticket in state.send(["op":"preparePlayback","id":id,"ticket":ticket]) };if let asset=state.selected { state.send(["op":"metadata","id":asset.id]) };tags=state.selected?.userTags.joined(separator:", ") ?? "";category=state.selected?.category ?? "";favorite=state.selected?.favorite ?? false
   }
   .onReceive(clock) { _ in if silent,state.inspector,state.materialPage,let asset=state.selected { silentPosition+=0.15;if silentPosition>asset.duration { silent=false;silentPosition=0 };state.skim(asset,ratio:CGFloat(silentPosition/max(0.01,asset.duration))) } }
   .sheet(item:$shownReference) { photo in
    VStack { if let image=NSImage(contentsOfFile:photo.path) { Image(nsImage:image).resizable().scaledToFit().frame(maxWidth:700,maxHeight:560) };Button("关闭") { shownReference=nil }.padding() }.padding().frame(minWidth:420,minHeight:300)
   }
   .onChange(of:state.inspector) { _,visible in if !visible { silent=false } }
   .onDisappear { playback.stop();silent=false }
 }
}
struct ModelDownloadMeter:View {
 var value:Double
 var body:some View {
  GeometryReader { geo in
   ZStack(alignment:.leading) {
    Capsule().fill(Color.secondary.opacity(0.12))
    Capsule().fill(SiriPalette.gradient).frame(width:geo.size.width*min(1,max(0,value)))
   }
  }.frame(height:7).accessibilityLabel("进度 \(Int(100*min(1,max(0,value))))%")
 }
}
struct ModelPage:View {
 @EnvironmentObject var state:LibraryState
 @State private var modelID="";@State private var personName="";@State private var itemName="";@State private var reference=""
 var chosen:Model? { state.models.first(where:{$0.id==modelID}) ?? state.models.first(where:{$0.tag==state.model}) ?? state.models.first(where:{$0.recommended}) }
 var body:some View {
  ScrollView {
   VStack(alignment:.leading,spacing:20) {
    Text("AI 设置").font(.title2.weight(.semibold))
    Text("浏览素材无需模型。启用本地模型后，就能生成描述、标签并按内容查找。") .foregroundStyle(.secondary)
    GroupBox("适合这台电脑的模型") {
     VStack(alignment:.leading,spacing:12) {
      if let model=chosen {
       HStack { Image(systemName:"sparkles").foregroundStyle(SiriPalette.gradient);Text(model.name).font(.headline);if model.recommended { Text("推荐").font(.caption).foregroundStyle(.secondary) };Spacer();Text(model.tag==state.model ? "已启用" : model.installed ? "已下载" : "待下载").foregroundStyle(.secondary) }
       Text(model.use).foregroundStyle(.secondary)
       Text("下载约 \(String(format:"%.1f",Double(model.size)/1e9)) GB · 建议内存 \(model.minimum_ram_gb) GB 起").font(.caption).foregroundStyle(.secondary)
       HStack {
        if !model.installed { Button("下载模型") { state.send(["op":"model","action":"download","id":model.id]) }.buttonStyle(SiriButtonStyle()).disabled(state.downloading || state.busy) }
        else if model.tag != state.model { Button("启用模型") { state.send(["op":"model","action":"select","id":model.id]) }.buttonStyle(SiriButtonStyle()).disabled(state.busy) }
        if state.downloading { Button("暂停下载") { state.send(["op":"model","action":"cancel"]) } }
       }
       DisclosureGroup("更换模型") {
        Picker("模型",selection:Binding(get:{chosen?.id ?? ""},set:{modelID=$0})) { ForEach(state.models) { m in Text(m.title).tag(m.id) } }.padding(.top,8).disabled(state.busy || state.downloading)
       }
      } else { ProgressView("正在检查本机模型…") }
      if state.downloadState != "idle" {
       if state.downloadTotal>0 { ProgressView(value:Double(state.downloadCompleted),total:Double(state.downloadTotal)) }
       Text(state.download).font(.caption).foregroundStyle(.secondary)
      }
      Text("模型只在你点击下载后获取。素材的分析在这台电脑上完成。") .font(.caption).foregroundStyle(.secondary)
     }.padding(10)
    }
    GroupBox("分析方式") {
     VStack(alignment:.leading,spacing:10) {
      AnalysisModePicker()
      Text("快速整理：每3秒取一帧，适合先整理素材。细致查找：每1秒取一帧，覆盖更密、耗时更长。长口播默认自动简览。") .font(.caption).foregroundStyle(.secondary)
      DisclosureGroup("自定义分析精度") { Picker("分析精度",selection:$state.profile) { ForEach(precisionChoices,id:\.0) { choice in Text(choice.1).tag(choice.0) } }.onChange(of:state.profile) { _,v in state.send(["op":"profile","value":v]) }.padding(.top,8).disabled(state.busy) }
     }.padding(10)
    }
    GroupBox("声音分析") {
     VStack(alignment:.leading,spacing:8) {
      Text("添加素材后，在素材页勾选“分析声音”即可。声音按重叠片段覆盖完整音轨，另存带时间的结果。")
      Text("会增加耗时和内存占用；可随时暂停。声音识别可能存在误差，低置信度结果作为候选显示。") .font(.caption).foregroundStyle(.secondary)
     }.padding(10).frame(maxWidth:.infinity,alignment:.leading)
    }
    DisclosureGroup("人物与物品参考（可选）") {
     VStack(alignment:.leading,spacing:12) {
      Text("需要识别熟悉的人或区分常用物品时再添加。参考照片只保存在个人素材库，不会自动导入其他版本的资料。") .font(.caption).foregroundStyle(.secondary)
      HStack { TextField("人物姓名",text:$personName).textFieldStyle(.roundedBorder);Button("添加人物照片…") { choosePhotos(name:personName,op:"addPerson") }.disabled(personName.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || state.busy) }
      ForEach(state.people) { item in HStack { Text(item.name);Text("\(item.count) 张").foregroundStyle(.secondary);Spacer();Button("移除") { state.send(["op":"removePerson","id":item.id]) }.disabled(state.busy) } }
      Divider()
      HStack { TextField("物品名称",text:$itemName).textFieldStyle(.roundedBorder);Button("添加物品照片…") { choosePhotos(name:itemName,op:"addTeamProduct") }.disabled(itemName.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || state.busy) }
      ForEach(state.teamProducts) { item in HStack { Text(item.name);Text("\(item.count) 张").foregroundStyle(.secondary);Spacer();Button("移除") { state.send(["op":"removeTeamProduct","id":item.id]) }.disabled(state.busy) } }
      DisclosureGroup("个人分类习惯") { TextEditor(text:$reference).frame(height:90);Button("保存") { state.send(["op":"saveReference","value":reference]) }.disabled(reference.count>1200 || state.busy) }
     }.padding(.top,10)
    }
   }.padding(24).frame(maxWidth:850,alignment:.leading)
  }.onChange(of:state.reference,initial:true) { _,v in reference=v }
 }
 private func choosePhotos(name:String,op:String) {
  let panel=NSOpenPanel();panel.canChooseFiles=true;panel.canChooseDirectories=false;panel.allowsMultipleSelection=true;panel.allowedContentTypes=[.image]
  panel.begin { response in guard response == .OK,!panel.urls.isEmpty else { return };state.send(["op":op,"name":name,"paths":panel.urls.map(\.path)]);if op=="addPerson" { personName="" } else { itemName="" } }
 }
}
struct AnalysisModePicker:View {
 @EnvironmentObject var state:LibraryState
 var body:some View {
  Picker("分析方式",selection:Binding(get:{state.profile},set:{state.profile=$0;state.send(["op":"profile","value":$0])})) {
   Text("快速整理").tag("timeline3");Text("细致查找").tag("timeline1")
   if !["timeline3","timeline1"].contains(state.profile) { Text("自定义").tag(state.profile) }
  }.disabled(state.busy || state.preparingAI)
 }
}
struct RootsPage: View {
 @EnvironmentObject var state: LibraryState
 var body: some View {
  VStack(alignment:.leading,spacing:20) {
   Text("管理已添加的文件夹。素材文件保留在原位置，文件夹有变化时可同步更新。单独添加的文件在“全部素材”中查看。").foregroundStyle(.secondary)
   if state.roots.isEmpty { ContentUnavailableView("还没有素材目录",systemImage:"folder.badge.plus",description:Text("添加一个素材文件夹，即可开始。")) }
   else {
    List(state.roots) { root in HStack {
     VStack(alignment:.leading,spacing:6) { Label(URL(fileURLWithPath:root.path).lastPathComponent,systemImage:root.isNetwork ? "network" : "folder").font(.headline);Text(root.path).foregroundStyle(.secondary).textSelection(.enabled);Text((root.isNetwork ? "NAS · " : "")+root.message).font(.caption).foregroundStyle(.secondary) }
     Spacer();Button("补充说明") { state.editContext(root) }.disabled(state.busy);Button("移出素材库") { state.send(["op":"forget","path":root.path]) }.disabled(state.busy).help("保留原文件及历史标签，可撤销")
    }.padding(.vertical,8) }.listStyle(.inset)
   }
   HStack { Button("添加素材",systemImage:"folder.badge.plus",action:state.addFolder).buttonStyle(.borderedProminent).disabled(state.stopping);if state.canUndo { Button("撤销移出") { state.send(["op":"undo"]) } };Spacer() }
  }.padding(24)
 }
}
struct ProjectProductDraft:Identifiable {
 var id=UUID();var name="";var variant="";var notes="";var referenceID="";var imageIDs:[String]=[];var photos:[URL]=[];var clearReference=false
}
struct ProjectProductRow:View {
 @Binding var product:ProjectProductDraft
 let number:Int;let canRemove:Bool;let choose:()->Void;let remove:()->Void
 var body:some View {
  VStack(alignment:.leading,spacing:8) {
   HStack { Text("物品 \(number)").font(.headline);Spacer();if canRemove { Button("移除",action:remove).buttonStyle(.plain).foregroundStyle(.secondary) } }
   HStack { TextField("物品名称或型号",text:$product.name);TextField("外观区分，例如银色",text:$product.variant).frame(width:170) }.textFieldStyle(.roundedBorder)
   TextField("可选：辨别特点，例如双摄、三个接口",text:$product.notes).textFieldStyle(.roundedBorder)
   HStack { Button("选择这个物品的参考图…",systemImage:"photo.badge.plus",action:choose).buttonStyle(.glass);Text(product.photos.isEmpty ? (product.referenceID.isEmpty || product.clearReference ? "每款最多 4 张" : (product.imageIDs.isEmpty ? "已保存参考图" : "已保存 \(product.imageIDs.count) 张")) : "已选择 \(product.photos.count) 张").font(.caption).foregroundStyle(.secondary);if !product.referenceID.isEmpty && !product.clearReference { Button("移除参考图") { product.clearReference=true }.buttonStyle(.plain).font(.caption) } }
  }.padding(12).frame(maxWidth:.infinity,alignment:.leading).background(.quaternary.opacity(0.45),in:RoundedRectangle(cornerRadius:12))
 }
}
struct ProjectContextSheet:View {
 @EnvironmentObject var state:LibraryState
 @State private var project="";@State private var location="";@State private var background="";@State private var focus="";@State private var notice="";@State private var products:[ProjectProductDraft]=[ProjectProductDraft()]
 private var ready:Bool { background.count<=4000 && products.allSatisfy { $0.photos.isEmpty || !$0.name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty } }
 var body:some View {
  VStack(alignment:.leading,spacing:16) {
   Text("补充说明").font(.title2.weight(.semibold))
   Text("选填。告诉 AI 这批素材与什么有关，或提供需要区分的物品照片。") .foregroundStyle(.secondary)
   if state.contextAssetIDs.count>1 { Text("将应用到选中的 \(state.contextAssetIDs.count) 项素材").font(.caption).foregroundStyle(.secondary) }
   TextField("素材集名称，例如：云南旅行",text:$project).textFieldStyle(.roundedBorder)
   TextEditor(text:$background).font(.body).scrollContentBackground(.hidden).padding(8).frame(height:140).background(.quaternary.opacity(0.45),in:RoundedRectangle(cornerRadius:12)).overlay(alignment:.topLeading) { if background.isEmpty { Text("例如：这是一次云南旅行，我想找日落、湖边和鸟叫的片段。") .foregroundStyle(.tertiary).padding(13).allowsHitTesting(false) } }
   HStack { Button("导入文字说明…",systemImage:"doc.text",action:importText);Spacer();Text("\(background.count) / 4000 字").font(.caption).foregroundStyle(.secondary) }
   DisclosureGroup("更多说明（可选）") {
    VStack(spacing:10) { TextField("拍摄地点",text:$location);TextField("希望重点识别什么",text:$focus) }.textFieldStyle(.roundedBorder).padding(.top,8)
   }
   DisclosureGroup("物品参考图（可选）") {
    VStack(alignment:.leading,spacing:8) {
     Text("每种物品分别命名、配图，帮助区分不同设备或外观。") .font(.caption).foregroundStyle(.secondary)
     ScrollView { VStack(spacing:8) { ForEach($products) { $product in
      ProjectProductRow(product:$product,number:(products.firstIndex(where:{$0.id==product.id}) ?? 0)+1,canRemove:products.count>1,choose:{chooseProductPhotos(product.id)},remove:{products.removeAll(where:{$0.id==product.id})})
     } } }.frame(maxHeight:190)
     Button("再添加一种物品",systemImage:"plus") { if products.count<12 { products.append(ProjectProductDraft()) } }.disabled(products.count>=12)
    }.padding(.top,8)
   }
   Text(notice.isEmpty ? "说明与参考图保存在本机；已生成的画面结果保留，新说明用于后续分析。" : notice).font(.caption).foregroundStyle(.secondary)
   HStack { Spacer();Button("取消") { state.showProjectContext=false }.keyboardShortcut(.cancelAction);Button("保存说明") {
    let entries:[[String:Any]]=products.map { ["name":$0.name,"variant":$0.variant,"notes":$0.notes,"reference_id":$0.referenceID,"image_ids":$0.imageIDs,"paths":$0.photos.map(\.path),"clear_reference":$0.clearReference] }
    state.saveContext(["project":project,"location":location,"background":background,"focus":focus],products:entries)
   }.keyboardShortcut(.defaultAction).buttonStyle(SiriButtonStyle()).disabled(!ready) }
  }.padding(24).frame(width:580)
   .onAppear { let d=state.contextDraft;project=d["project"] ?? "";location=d["location"] ?? "";background=d["background"] ?? "";focus=d["focus"] ?? "";loadProducts(d) }
 }
 private func loadProducts(_ d:[String:String]) {
  if let raw=d["product_catalog"]?.data(using:.utf8),let items=(try? JSONSerialization.jsonObject(with:raw)) as? [[String:Any]],!items.isEmpty {
   products=items.map { var item=ProjectProductDraft();item.name=$0["name"] as? String ?? "";item.variant=$0["variant"] as? String ?? "";item.notes=$0["notes"] as? String ?? "";item.referenceID=$0["reference_id"] as? String ?? "";item.imageIDs=$0["image_ids"] as? [String] ?? [];return item }
  } else if let name=d["product_model"],!name.isEmpty { var item=ProjectProductDraft();item.name=name;item.referenceID=d["reference_id"] ?? "";products=[item] } else { products=[ProjectProductDraft()] }
 }
 private func chooseProductPhotos(_ productID:UUID) {
  let p=NSOpenPanel();p.canChooseFiles=true;p.canChooseDirectories=false;p.allowsMultipleSelection=true;p.allowedContentTypes=[.image];p.message="选择最多 4 张这次项目的产品参考图"
  p.begin { response in guard response == .OK,let i=products.firstIndex(where:{$0.id==productID}) else { return };products[i].photos=Array(p.urls.prefix(4));products[i].clearReference=false;if p.urls.count>4 { notice="每款产品最多使用前 4 张参考图。" } }
 }
 private func importText() {
  let p=NSOpenPanel();p.canChooseFiles=true;p.canChooseDirectories=false;p.allowsMultipleSelection=false;p.allowedContentTypes=[.plainText,UTType(filenameExtension:"md") ?? .plainText]
  p.begin { response in guard response == .OK,let url=p.url else { return };do { let text=try String(contentsOf:url,encoding:.utf8);background=String(text.prefix(4000));notice=text.count>4000 ? "资料较长，已导入前 4000 个字符。" : "已导入 \(url.lastPathComponent)，可以继续修改。" } catch { notice="无法读取此文件，请使用 UTF-8 编码的 TXT 或 Markdown。" } }
 }
}
struct MaterialPage: View {
 @EnvironmentObject var state: LibraryState
 var body: some View {
  let filtered=state.filtered
  let pending=filtered.filter { ($0.needsQueue || (state.includeAudio && $0.needsAudio)) && (state.selection.isEmpty || state.selection.contains($0.id)) }
  VStack(spacing:0) {
   HStack(spacing:10) {
    Text(state.title).font(.title3.weight(.semibold))
    Text("\(filtered.count)").font(.caption.weight(.medium)).foregroundStyle(.secondary).padding(.horizontal,8).padding(.vertical,4).background(.quaternary,in:Capsule())
    Spacer(minLength:12)
    if !state.selection.isEmpty { Button("补充说明",systemImage:"text.badge.plus",action:state.editSelectedContext).disabled(state.busy) }
    AnalysisModePicker().labelsHidden().frame(width:115)
    Toggle("分析声音",isOn:$state.includeAudio).toggleStyle(.checkbox).help("可选：对音轨按重叠片段完整分析；会增加时间和内存占用。") .disabled((state.busy && state.taskKind != "analyze") || state.preparingAI)
    FilterButton()
    Picker("排序",selection:$state.sorting) { ForEach(["名称","相关程度","时长","文件大小","分辨率","帧率"],id:\.self) { Text($0) } }.labelsHidden().frame(width:110)
    if state.query.isEmpty && !pending.isEmpty { Button(state.busy ? "加入队列 \(pending.count) 项" : state.selection.isEmpty ? "AI 分析 \(pending.count) 项" : "分析待处理 \(pending.count) 项",systemImage:"sparkles",action:state.analyze).buttonStyle(SiriButtonStyle()).disabled((state.busy && state.taskKind != "analyze") || state.preparingAI) }
   }.padding(.horizontal,20).padding(.vertical,12)
   ZStack {
    if !state.query.isEmpty && (state.searching || state.searchDetail.hasPrefix("正在")) { SearchWaiting().transition(.opacity) }
    else if state.assets.isEmpty { ContentUnavailableView { Label(state.busy && state.taskKind == "scan" ? "正在发现素材" : "添加你的素材",systemImage:"folder.badge.plus") } description: { Text(state.busy && state.taskKind == "scan" ? "找到的素材会立即显示在这里。" : "照片和视频可以直接添加，整理后用一句话找回来。") } actions: { Button("添加素材",action:state.addFolder).buttonStyle(.borderedProminent).disabled(state.stopping) } }
    else if filtered.isEmpty { ContentUnavailableView { Label("没有找到匹配的素材",systemImage:"magnifyingglass") } description: { Text("试试其他描述或筛选条件。") }.transition(.opacity) }
    else { AssetCollection(assets:Array(filtered.dropFirst(state.page*200).prefix(200)),listMode:state.listView).transition(.opacity) }
   }.frame(maxWidth:.infinity,maxHeight:.infinity).clipped().animation(.timingCurve(0.22,1,0.36,1,duration:0.36),value:state.searching)
   if filtered.count>200 { HStack { Button("上一页") { state.page=max(0,state.page-1) }.disabled(state.page==0);Spacer();Text("\(state.page+1) / \((filtered.count+199)/200)").foregroundStyle(.secondary);Spacer();Button("下一页") { state.page+=1 }.disabled((state.page+1)*200>=filtered.count) }.padding(12) }
  }
  .onDrop(of:[UTType.fileURL.identifier],isTargeted:nil) { providers in
   guard !state.busy && !state.preparingAI else { return false }
   let group=DispatchGroup();let lock=NSLock();var urls:[URL]=[]
   for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
    group.enter();provider.loadItem(forTypeIdentifier:UTType.fileURL.identifier,options:nil) { item,_ in
     var url:URL?=nil
     if let data=item as? Data { url=URL(dataRepresentation:data,relativeTo:nil) }
     else if let value=item as? URL { url=value }
     if let url,url.isFileURL { lock.lock();urls.append(url);lock.unlock() }
     group.leave()
    }
   }
   group.notify(queue:.main) { state.importSources(urls) };return true
  }
 }
}
struct TaskMeter:View {
 var completed:Int;var total:Int;var paused:Bool
 @Environment(\.accessibilityReduceMotion) private var reduced
 var body:some View {
  TimelineView(.animation(minimumInterval:0.05,paused:paused || reduced)) { tick in
   GeometryReader { geo in
    let phase=tick.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy:2.0)/2.0
    let progress=total>0 ? min(1,max(0,Double(completed)/Double(total))) : 0
    ZStack(alignment:.leading) {
     Capsule().fill(Color.secondary.opacity(0.13))
     if total>0 { Capsule().fill(LinearGradient(colors:[.cyan,.blue,.purple,.pink,.orange],startPoint:.leading,endPoint:.trailing)).frame(width:geo.size.width*progress) }
     if !paused && !reduced { Capsule().fill(LinearGradient(colors:[.clear,.white.opacity(0.65),.clear],startPoint:.leading,endPoint:.trailing)).frame(width:geo.size.width*0.28).offset(x:geo.size.width*(phase*1.3-0.3)).mask(alignment:.leading) { Capsule().frame(width:total>0 ? geo.size.width*progress : geo.size.width) } }
    }.clipShape(Capsule())
   }
  }.frame(width:220,height:8).accessibilityLabel(total>0 ? "已完成 \(completed) / \(total)" : "正在处理")
 }
}
struct TaskBar: View {
 @EnvironmentObject var state: LibraryState
 @ObservedObject var task:TaskStatus
 var body: some View {
  HStack(spacing:14) {
   Text(task.message).font(.caption).foregroundStyle(.secondary).lineLimit(1).help(state.message)
   Spacer(minLength:8)
   if state.preparingAI { Button("停止",systemImage:"stop.fill",action:state.stop).buttonStyle(.glass) }
   if state.busy {
    TaskMeter(completed:task.completed,total:task.total,paused:state.paused || state.stopping)
    if task.total>0 { Text("\(task.completed) / \(task.total)").font(.caption.monospacedDigit()).foregroundStyle(.secondary) }
    if state.taskKind != "precise" { Text(task.eta.isEmpty ? "正在估算" : task.eta).font(.caption.monospacedDigit()).foregroundStyle(.secondary).frame(minWidth:72) }
    if state.taskKind == "analyze" { Text(task.batchETA.isEmpty ? "预计总用时：正在估算" : task.batchETA).font(.caption.monospacedDigit()).foregroundStyle(.secondary).lineLimit(1).help("按当前速度估算，口播、声音和视频复杂度会影响实际耗时。") }
    Button(state.paused ? "继续" : "暂停",systemImage:state.paused ? "play.fill" : "pause.fill",action:state.pause).buttonStyle(.glass).disabled(state.stopping)
    Button("停止",systemImage:"stop.fill",action:state.stop).buttonStyle(.glass).disabled(state.stopping)
   }
   if state.canUndo { Button("撤销") { state.send(["op":"undo"]) }.buttonStyle(.glass) }
  }.controlSize(.small).padding(.horizontal,20).padding(.vertical,10)
 }
}
struct WorkspaceSearchField:View {
 @EnvironmentObject var state:LibraryState
 var body:some View {
  HStack(spacing:8) {
   Image(systemName:"magnifyingglass").foregroundStyle(.secondary)
   TextField("搜索画面、标签或文件名",text:Binding(get:{state.query},set:{state.setQuery($0)})).textFieldStyle(.plain).onSubmit { state.searchChanged() }
   if !state.query.isEmpty { Button { state.setQuery("") } label: { Image(systemName:"xmark.circle.fill").foregroundStyle(.secondary) }.buttonStyle(.plain).help("清除搜索") }
  }.padding(.horizontal,12).frame(minWidth:220,idealWidth:650,maxWidth:.infinity,minHeight:30)
 }
}
struct SearchWaiting:View {
 @EnvironmentObject var state:LibraryState
 @Environment(\.accessibilityReduceMotion) var reduced
 var body:some View {
  VStack(spacing:18) {
   TimelineView(.animation(minimumInterval:1.0/30,paused:reduced)) { time in
    let angle=time.date.timeIntervalSinceReferenceDate*120
    ZStack {
     Circle().stroke(.secondary.opacity(0.12),lineWidth:5)
     Circle().trim(from:0.04,to:0.79).stroke(AngularGradient(colors:[.cyan,.blue,.purple,.pink,.orange],center:.center),style:StrokeStyle(lineWidth:5,lineCap:.round)).rotationEffect(.degrees(reduced ? 0 : angle))
     Image(systemName:"sparkles").font(.system(size:20,weight:.medium)).foregroundStyle(.tint)
    }.frame(width:58,height:58)
   }.frame(width:58,height:58)
   VStack(spacing:6) { Text("正在优化搜索结果").font(.headline);Text(state.searchDetail.isEmpty ? "正在理解画面描述" : state.searchDetail).font(.callout).foregroundStyle(.secondary) }
   Text("“\(state.query)”").font(.caption).foregroundStyle(.secondary).lineLimit(2).multilineTextAlignment(.center)
  }.padding(.horizontal,36).padding(.vertical,30).frame(minWidth:310)
   .glassEffect(.regular,in:RoundedRectangle(cornerRadius:24,style:.continuous))
   .accessibilityElement(children:.combine)
 }
}
struct FilterButton:View {
 @EnvironmentObject var state:LibraryState
 @State private var showing=false;@State private var advanced=false
 func choice(_ label:String,_ selection:Binding<String>,_ items:[String])->some View {
  HStack { Text(label).foregroundStyle(.secondary);Spacer(minLength:4);Picker(label,selection:selection) { ForEach(items,id:\.self) { Text($0).tag($0) } }.labelsHidden().frame(width:150) }.frame(maxWidth:.infinity)
 }
 var body:some View {
  Button { showing.toggle() } label: { Label(state.filterCount>0 ? "筛选 \(state.filterCount)" : "筛选",systemImage:"line.3.horizontal.decrease.circle") }
   .popover(isPresented:$showing,arrowEdge:.bottom) {
    VStack(alignment:.leading,spacing:16) {
     HStack { Text("筛选素材").font(.headline);Spacer();Button("清除筛选") { state.clearFilters() }.disabled(state.filterCount==0) }
     Grid(alignment:.leading,horizontalSpacing:24,verticalSpacing:12) {
      GridRow { choice("类型",$state.kind,["全部类型","视频","图片"]);choice("方向",$state.orientation,["全部方向","横向","竖向","方形"]) }
      GridRow { choice("分辨率",$state.resolution,["全部分辨率","4K 及以上","2.5K / 1440p","1080p","720p","720p 以下","未知分辨率"]);choice("时长",$state.durationFilter,["全部时长","少于 10 秒","10 秒至 1 分钟","1 至 5 分钟","5 分钟以上"]) }
      GridRow { choice("分析",$state.aiFilter,["全部分析状态","已分析","待分析","分析失败"]);choice("修改时间",$state.modifiedFilter,["全部日期","最近 7 天","最近 30 天","最近一年"]) }
     }
     DisclosureGroup("更多筛选",isExpanded:$advanced) {
      Grid(alignment:.leading,horizontalSpacing:24,verticalSpacing:12) {
      GridRow { choice("帧率",$state.fpsFilter,["全部帧率","低于 25 fps","25–30 fps","30–60 fps","高于 60 fps"]);choice("大小",$state.sizeFilter,["全部大小","小于 100 MB","100 MB–1 GB","1 GB 以上"]) }
      GridRow { choice("格式",$state.formatFilter,["全部格式"]+Array(Set(state.assets.map(\.format).filter{!$0.isEmpty})).sorted());choice("编码",$state.codecFilter,["全部编码"]+Array(Set(state.assets.map(\.codec).filter{!$0.isEmpty})).sorted()) }
      GridRow { choice("音频",$state.audioFilter,["全部音频","有音频","无音频","未知"]);choice("拍摄设备",$state.cameraFilter,["全部设备"]+Array(Set(state.assets.map(\.camera).filter{!$0.isEmpty})).sorted()) }
      }

     }
     Text("分辨率和颜色以文件中实际读取到的标记为准。").font(.caption).foregroundStyle(.secondary)
    }.padding(20).frame(width:610)
   }
 }
}
struct StorageAction:Identifiable {
 var id:String;var title:String;var message:String;var target:String;var project:String=""
}
struct StoragePage:View {
 @EnvironmentObject var state:LibraryState
 @State private var limitMB=2048;@State private var confirmation:StorageAction? = nil
 func amount(_ bytes:Int64)->String { ByteCountFormatter.string(fromByteCount:bytes,countStyle:.file) }
 var body:some View {
  ScrollView {
   VStack(alignment:.leading,spacing:18) {
    HStack { VStack(alignment:.leading,spacing:4) { Text("存储管理").font(.title2.weight(.semibold));Text("原视频留在素材目录；下面是软件保存在这台电脑上的数据。") .foregroundStyle(.secondary) };Spacer();Button("刷新") { state.send(["op":"storageStats"]) } }
    if let info=state.storage {
     GroupBox("数据位置") { HStack { Text(info.root).font(.callout).textSelection(.enabled);Spacer();Button("打开文件夹") { NSWorkspace.shared.open(URL(fileURLWithPath:info.root)) } }.padding(5) }
     GroupBox("占用空间") {
      VStack(alignment:.leading,spacing:10) {
       HStack { Text("分析数据库（含索引和共享开销）");Spacer();Text(amount(info.database)) }
       HStack { Text("扫看预览缓存");Spacer();Text(amount(info.preview));Button("清理") { confirmation=StorageAction(id:"preview",title:"清理扫看预览缓存？",message:"预览会在需要时重新生成；分析结果和原视频保留。",target:"preview") }.disabled(state.busy) }
       HStack { Text("视频兼容预览缓存");Spacer();Text(amount(info.playback));Button("清理") { confirmation=StorageAction(id:"playback",title:"清理视频兼容预览缓存？",message:"需要时会重新生成预览；分析结果和原视频保留。",target:"playback") }.disabled(state.busy) }
       HStack { Text("缩略图及抽帧缓存");Spacer();Text(amount(info.thumbnails));Button("清理") { confirmation=StorageAction(id:"thumbnails",title:"清理缩略图缓存？",message:"缩略图会暂时消失，之后同步素材目录可重新生成；分析结果和原视频保留。",target:"thumbnails") }.disabled(state.busy) }
       HStack { Text("本地模型");Spacer();Text(amount(info.models)) }
       HStack { Text("声音运行组件");Spacer();Text(amount(info.audioRuntime)) }
       HStack { Text("人物与物品参考图");Spacer();Text(amount(info.references)) }
       HStack { Text("每类预览缓存上限");TextField("MB",value:$limitMB,format:.number).frame(width:90).textFieldStyle(.roundedBorder);Text("MB").foregroundStyle(.secondary);Button("保存") { state.send(["op":"storageLimit","megabytes":limitMB]) }.disabled(state.busy || limitMB<128 || limitMB>1048576);Spacer() }
      }.padding(5)
     }
     Text("素材分析数据").font(.headline)
     Text("按保存的画面、声音和搜索索引内容估算；数据库公共空间不分摊。删除分析数据后，对应素材需要重新分析，原视频与手动标签保留。") .font(.caption).foregroundStyle(.secondary)
     ForEach(info.projects) { project in
      HStack(alignment:.center,spacing:12) {
       VStack(alignment:.leading,spacing:3) { Text(project.name).fontWeight(.medium);Text("\(project.count) 项素材").font(.caption).foregroundStyle(.secondary) }
       Spacer();Text(amount(project.bytes)).monospacedDigit();Button("删除分析数据") { confirmation=StorageAction(id:project.id,title:"删除“\(project.name)”的分析数据？",message:"将清除这些素材的画面和声音分析结果及断点；以后需要重新分析。原视频、手动标签和参考图片保留。",target:"analysis",project:project.id) }.disabled(state.busy)
      }.padding(12).background(.quaternary.opacity(0.45),in:RoundedRectangle(cornerRadius:10))
     }
     Text("删除数据库中的分析数据后，磁盘文件可能不会立即缩小。") .font(.caption).foregroundStyle(.secondary)
    } else { ProgressView("正在读取存储信息…") }
   }.padding(24).frame(maxWidth:950,alignment:.leading)
  }
  .onAppear { state.send(["op":"storageStats"]) }
  .onChange(of:state.storage?.limit,initial:true) { _,value in if let value { limitMB=value } }
  .alert(item:$confirmation) { action in Alert(title:Text(action.title),message:Text(action.message),primaryButton:.destructive(Text("确认清理")) { state.send(["op":"storageClear","target":action.target,"project":action.project]) },secondaryButton:.cancel()) }
 }
}
struct SidebarRow:View {
 @EnvironmentObject var state:LibraryState
 @Environment(\.controlActiveState) private var controlState
 var name:String;var symbol:String;var count:Int?=nil;var selectionKey:String?=nil
 var selected:Bool { state.scope == (selectionKey ?? name) }
 var iconStyle:AnyShapeStyle {
  if selected { return AnyShapeStyle(controlState == .key ? Color.white : Color.primary) }
  if symbol == "sparkles" || symbol == "cpu" { return AnyShapeStyle(SiriPalette.gradient) }
  return AnyShapeStyle(Color.accentColor)
 }
 var body:some View {
  HStack(spacing:10) {
   Image(systemName:symbol).font(.system(size:15,weight:.medium)).foregroundStyle(iconStyle).frame(width:22)
   Text(name).lineLimit(1)
   Spacer(minLength:4)
   if let count { Text("\(count)").font(.caption.monospacedDigit()).foregroundStyle(.secondary) }
  }.padding(.vertical,6).contentShape(Rectangle())
 }
}
struct SidebarPanel:View {
 @EnvironmentObject var state:LibraryState
 let sections=[("全部素材","square.grid.2x2"),("收藏夹","heart"),("待 AI 分析","sparkles"),("分析失败","exclamationmark.circle")]
 var body:some View {
   List(selection:$state.scope) {
    Section("素材库") { ForEach(sections,id:\.0) { name,symbol in
     SidebarRow(name:name,symbol:symbol,count:state.scopeCount(name)).tag(name)
    } }
    if !state.roots.isEmpty { Section("文件夹") { ForEach(state.roots) { root in SidebarRow(name:URL(fileURLWithPath:root.path).lastPathComponent,symbol:root.isNetwork ? "network" : "folder",selectionKey:"folder:"+root.path).tag("folder:"+root.path).help(root.path+" · "+root.message) } } }
    let collections=Array(Set(state.assets.compactMap{$0.context?["project"]}.filter{!$0.isEmpty})).sorted()
    if !collections.isEmpty { Section("素材集") { ForEach(collections,id:\.self) { name in SidebarRow(name:name,symbol:"rectangle.stack",selectionKey:"collection:"+name).tag("collection:"+name) } } }
    let categories=Array(Set(state.assets.map(\.category).filter{!$0.isEmpty})).sorted()
    if !categories.isEmpty { Section("分类") { ForEach(categories,id:\.self) { category in SidebarRow(name:category,symbol:"tag",selectionKey:"category:"+category).tag("category:"+category) } } }
    Section("管理") { SidebarRow(name:"AI 设置",symbol:"cpu").tag("AI 设置");SidebarRow(name:"素材文件夹",symbol:"folder.badge.gearshape",count:state.roots.count).tag("素材文件夹");SidebarRow(name:"存储管理",symbol:"internaldrive").tag("存储管理") }
   }.listStyle(.sidebar).navigationSplitViewColumnWidth(min:220,ideal:240,max:300)
   .safeAreaInset(edge:.top) {
    HStack(spacing:10) { Image(nsImage:NSApplication.shared.applicationIconImage).resizable().interpolation(.high).scaledToFit().frame(width:32,height:32);Text("FrameShelf 个人版").font(.headline);Spacer() }.padding(.horizontal,16).padding(.vertical,14)
   }
   .safeAreaInset(edge:.bottom) { VStack(alignment:.leading,spacing:8) { Divider();HStack { Text("\(state.assets.count) 项素材 · 本地处理").font(.caption).foregroundStyle(.secondary);Spacer();Button { state.send(["op":"scan"]) } label: { Image(systemName:"arrow.triangle.2.circlepath") }.help("立即同步；打开期间会自动检查目录变化").disabled(state.busy || state.preparingAI || state.assets.isEmpty) } }.padding(.horizontal,16).padding(.bottom,14) }
 }
}
struct ContentView: View {
 @EnvironmentObject var state: LibraryState
 @AppStorage("personalWelcomeCompleted") private var welcomeCompleted=false
 @State private var welcome=false
 var body: some View {
  NavigationSplitView {
   SidebarPanel()
  } detail: {
   VStack(spacing:0) {
    Group { if state.scope=="AI 设置" { ModelPage() } else if state.scope=="素材文件夹" { RootsPage() } else if state.scope=="存储管理" { StoragePage() } else { MaterialPage() } }
     .frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.top)
   }
   .frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.top)
   .safeAreaInset(edge:.bottom,spacing:0) { TaskBar(task:state.taskStatus) }
   .inspector(isPresented:Binding(get:{state.inspector && state.materialPage},set:{state.inspector=$0})) { InspectorView(skim:state.skim,playback:state.playback).inspectorColumnWidth(min:300,ideal:340,max:460) }
   .overlay { MarqueeHost(active:state.marquee,paused:state.paused).frame(maxWidth:.infinity,maxHeight:.infinity) }
   .overlay { ShockwaveHost(trigger:state.glowStarted,enabled:state.glow,onFinished:state.waveFinished).frame(maxWidth:.infinity,maxHeight:.infinity) }
   .toolbar {
    ToolbarItem(placement:.principal) { WorkspaceSearchField() }
    ToolbarSpacer(.fixed,placement:.primaryAction)
    ToolbarItem(placement:.primaryAction) { Button(action:state.precise) { Image(systemName:"sparkles").foregroundStyle(SiriPalette.gradient) }.disabled(state.busy || state.preparingAI || state.query.isEmpty).help("AI 搜索").accessibilityLabel("AI 搜索") }
    ToolbarSpacer(.fixed,placement:.primaryAction)
    ToolbarItem(placement:.primaryAction) { Button(action:state.addFolder) { Image(systemName:"folder.badge.plus") }.disabled(state.stopping || state.preparingAI).help("添加素材").accessibilityLabel("添加素材") }
    if state.materialPage {
     ToolbarSpacer(.fixed,placement:.primaryAction)
     ToolbarItem(placement:.primaryAction) { Button { state.listView.toggle() } label: { Image(systemName:state.listView ? "square.grid.2x2" : "list.bullet") }.help(state.listView ? "切换到网格" : "切换到列表").accessibilityLabel(state.listView ? "切换到网格" : "切换到列表") }
     ToolbarSpacer(.fixed,placement:.primaryAction)
     ToolbarItem(placement:.primaryAction) { Button { state.inspector.toggle() } label: { Image(systemName:"sidebar.right") }.help("显示或隐藏素材信息").accessibilityLabel("显示或隐藏素材信息") }
    }
   }
  }
  .onChange(of:state.scope) { _,_ in state.playback.stop();state.clearSelection();state.page=0;state.leaveSkim() }
  .onChange(of:state.inspector) { _,visible in if !visible { state.playback.stop();state.leaveSkim() } }
  .onChange(of:state.filterFingerprint) { _,_ in state.page=0 }
  .onAppear { welcome = !welcomeCompleted }
  .sheet(isPresented:$welcome) {
   VStack(alignment:.leading,spacing:20) {
    Label("FrameShelf 个人版",systemImage:"square.stack.3d.up.fill").font(.title.weight(.semibold))
    Text("把照片和视频放进自己的素材库，用一句话找回想要的画面。") .font(.title3)
    Label("直接添加文件或文件夹，原片保留在原位置",systemImage:"folder.badge.plus")
    Label("启用本地 AI 后生成描述和标签",systemImage:"sparkles")
    Label("搜索画面或声音，并跳到对应位置",systemImage:"magnifyingglass")
    Text("背景说明与参考照片都可稍后补充，声音分析按需开启。") .font(.callout).foregroundStyle(.secondary)
    HStack { Button("先浏览软件") { welcomeCompleted=true;welcome=false };Spacer();Button("添加照片和视频") { welcomeCompleted=true;welcome=false;DispatchQueue.main.asyncAfter(deadline:.now()+0.25) { state.addFolder() } }.buttonStyle(SiriButtonStyle()) }
   }.padding(32).frame(width:540)
  }
  .sheet(isPresented:$state.showProjectContext) { ProjectContextSheet().environmentObject(state) }
  .alert("发现待扫描的素材",isPresented:$state.showChanges) {
   Button("扫描变化",action:state.scanChanged);Button("稍后",role:.cancel) {}
  } message: { Text(state.changes.map { "\(URL(fileURLWithPath:$0.root).lastPathComponent)：新增 \($0.added)，变化 \($0.changed)，移除 \($0.removed)，待读取 \($0.pending)" }.joined(separator:"\n")) }
  .alert("FrameShelf 个人版",isPresented:Binding(get:{state.error != nil},set:{if !$0 { state.error=nil }})) { Button("知道了",role:.cancel) { state.error=nil } } message: { Text(state.error ?? "") }
  .frame(minWidth:1100,minHeight:720)
 }
}
@MainActor final class AppDelegate: NSObject,NSApplicationDelegate {
 static weak var state: LibraryState?
 func applicationShouldTerminate(_ sender:NSApplication) -> NSApplication.TerminateReply {
  if let state=Self.state,state.busy || state.downloading {
   let alert=NSAlert();alert.messageText="停止后台任务并退出？";alert.informativeText="已完成的分析和下载断点会保留。";alert.addButton(withTitle:"停止并退出");alert.addButton(withTitle:"继续运行")
   if alert.runModal() != .alertFirstButtonReturn { return .terminateCancel }
  }
  Self.state?.shutdown();return .terminateNow
 }
 func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication) -> Bool { true }
}
@main struct FrameShelfApp: App {
 @StateObject private var state=LibraryState();@NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
 var body: some Scene {
  Window("FrameShelf 个人版",id:"library") {
   ContentView().environmentObject(state).task { AppDelegate.state=state;state.start() }
  }.defaultSize(width:1440,height:900)
   .commands { CommandGroup(after:.newItem) { Button("添加照片和视频…",action:state.addFolder).keyboardShortcut("o").disabled(state.stopping) };CommandGroup(after:.toolbar) { Button("显示检查器") { state.inspector.toggle() }.keyboardShortcut("i",modifiers:[.command,.option]).disabled(!state.materialPage) } }
 }
}
