"""Normal cross-platform local library window. No editor SDK or floating helper startup."""
import json,sys,time,os
from collections import OrderedDict
from pathlib import Path
from PySide6.QtCore import Qt,QSize,QRectF,QThread,Signal,QTimer,QUrl
from PySide6.QtGui import QIcon,QPixmap,QDesktopServices,QAction,QPainter,QColor,QFont
from PySide6.QtWidgets import *
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from .app import Window,ModelsWork,SearchWork
from .core import Store,Pipeline,Cancelled,search,task_requests
from .library import LocalLibrary
from .models import ModelManager
from .design import MaterialSurface,MediaDelegate,AnalysisEdges,Choice,Check,icon,stylesheet,colors,system_reduced_motion,TaskProgress,TagEditor
from .metadata import metadata_html
from .fast_search import ContentIndex

class LibraryWork(QThread):
 message=Signal(str);finished_work=Signal(str);asset_event=Signal(int,str);task_progress=Signal(int,int,str)
 def __init__(self,library,roots,model='',embedding='',profile='detail',manual_ai=False,limit=0,selected_paths=None):
  super().__init__();self.library=library;self.roots=roots;self.model=model;self.embedding=embedding;self.profile=profile;self.manual_ai=manual_ai;self.limit=limit;self.pipeline=Pipeline(library.store);self.last_notice=0.;self.selected_paths=selected_paths
 def report(self,text):
  now=time.monotonic()
  if (' · ' in text or text.startswith('发现 ')) and now-self.last_notice<.15:return
  self.last_notice=now;self.message.emit(text)
 def run(self):
  with task_requests(self.pipeline):self.execute()
 def execute(self):
  try:
   if self.manual_ai:
    paths={r['path'] for r in self.library.rows() if Path(r['path']).is_file() and (self.selected_paths is None or r['path'] in self.selected_paths)}
    result=self.pipeline.execute(asset_paths=paths,model=self.model,embedding_model=self.embedding,analysis_profile=self.profile,progress=self.report,asset_event=self.asset_event.emit,task_progress=self.task_progress.emit)
    remaining=sum(r['ai_status']!='ready' or r['ai_model']!=self.model or (self.profile=='detail' and r['ai_profile']=='quick') for r in self.library.rows() if r['path'] in paths)
    self.finished_work.emit(f"本次识别 {result['ai']} 项 · 剩余 {remaining} 项 · 失败 {result['errors']} 项");return
   count=0
   for root in self.roots:
    self.pipeline.gate();paths=self.library.discover(root['path'],self.limit,self.pipeline.gate,self.report)
    if paths is None:self.message.emit('硬盘离线，已保留原有索引');continue
    result=self.pipeline.execute(asset_paths=set(paths),progress=self.report,task_progress=self.task_progress.emit);count+=len(paths)
    if root['auto_ai'] and self.model:
     pending={r['path'] for r in self.library.rows() if r['path'] in paths and r['status']=='ready' and r['ai_status']=='pending'}
     self.pipeline.execute(asset_paths=pending,model=self.model,analysis_profile='quick',progress=self.report,asset_event=self.asset_event.emit,task_progress=self.task_progress.emit)
   self.finished_work.emit(f'扫描完成 · 检查 {count} 项，未变化的文件已跳过')
  except Cancelled:self.finished_work.emit('已停止 · 已完成的索引和识别结果已保留')
  except Exception as error:self.finished_work.emit('任务未完成：'+str(error))

class LibrarySearchWork(SearchWork):
 message=Signal(str)
 def __init__(self,*args):
  super().__init__(*args);self.pipeline=Pipeline(None)
 def run(self):
  try:
   with task_requests(self.pipeline):
    try:rows,mode=search(self.rows,self.q,self.model,self.vision)
    except Cancelled:raise
    except Exception:
     rows,mode=search(self.rows,self.q);mode='AI 暂不可用 · 已使用文件名、标签和画面描述搜索'
    self.pipeline.gate();self.ready.emit(rows,mode)
  except Cancelled:self.message.emit('AI 精找已停止')

class InventoryWork(QThread):
 ready=Signal(object)
 def __init__(self,library):super().__init__();self.library=library
 def run(self):
  results=[]
  for root in self.library.roots():
   if self.isInterruptionRequested():return
   try:results.append(self.library.changes(root['path'],lambda: self.gate()))
   except Cancelled:return
   except Exception as error:results.append(dict(root=root['path'],error=str(error),total=0))
  self.ready.emit(results)
 def gate(self):
  if self.isInterruptionRequested():raise Cancelled()

class CatalogWork(QThread):
 ready=Signal(object)
 def __init__(self,manager):super().__init__();self.manager=manager
 def run(self):
  try:self.ready.emit(self.manager.catalog())
  except Exception as error:self.ready.emit({'error':str(error)})

class ModelDelegate(QStyledItemDelegate):
 def sizeHint(self,option,index):return QSize(460,76)
 def paint(self,painter,option,index):
  painter.save();selected=bool(option.state & QStyle.StateFlag.State_Selected)
  dark=self.parent().window().is_dark()
  c=colors(dark);painter.fillRect(option.rect,QColor(c['surface']));painter.setRenderHint(QPainter.RenderHint.Antialiasing);painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor(c['selected'] if selected else c['surface']));painter.drawRoundedRect(QRectF(option.rect).adjusted(3,2,-3,-2),8,8)
  card=index.data(Qt.ItemDataRole.UserRole) or {};rect=option.rect.adjusted(14,8,-14,-8)
  painter.setPen(QColor(c['text']));font=QFont(option.font);font.setBold(True);painter.setFont(font)
  painter.drawText(rect,Qt.AlignmentFlag.AlignTop,('推荐 · ' if card.get('recommended') else '')+card.get('name',''))
  painter.setFont(option.font);painter.setPen(QColor(c['muted']));painter.drawText(rect.adjusted(0,24,0,0),Qt.TextFlag.TextWordWrap,card.get('use','')[:110]);painter.restore()

class RootDialog(QDialog):
 def __init__(self,parent,existing=None):
  super().__init__(parent);self.setWindowTitle('工作素材目录');self.resize(560,380);self.existing=existing
  layout=QVBoxLayout(self);intro=QLabel('只管理工作素材所在的目录');intro.setObjectName('heading');layout.addWidget(intro)
  hint=QLabel('管理所选文件夹及其子文件夹里的视频和图片，原文件保持只读。');hint.setWordWrap(True);layout.addWidget(hint)
  row=QHBoxLayout();self.folder=QLineEdit(existing['path'] if existing else '');self.folder.setReadOnly(True);row.addWidget(self.folder,1);choose=QPushButton('选择目录');choose.clicked.connect(self.choose);choose.setEnabled(existing is None);row.addWidget(choose);layout.addLayout(row)
  self.auto=Check('扫描后自动快速识别新增素材（需本地模型）');self.auto.setChecked(bool(existing and existing['auto_ai']));layout.addWidget(self.auto)
  layout.addStretch();buttons=QDialogButtonBox();buttons.addButton('取消',QDialogButtonBox.ButtonRole.RejectRole);button=buttons.addButton('保存设置' if existing else '添加并扫描',QDialogButtonBox.ButtonRole.AcceptRole);button.setObjectName('primary');buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
 def choose(self):
  folder=QFileDialog.getExistingDirectory(self,'选择硬盘内的工作素材文件夹')
  if folder:self.folder.setText(folder)

class LibraryWindow(Window):
 def __init__(self,store,autostart=True):
  QMainWindow.__init__(self)
  self.store=store;self.library=LocalLibrary(store);self.manager=ModelManager(store);self.worker=None;self.searcher=None;self.current=None;self.scope='全部素材';self.scope_value='';self.project_paths=None;self.resolve_project='';self.resolve_job=None;self.model_jobs=[];self.catalog_job=None;self.pending_search=False;self.logs=[];self.page_offset=0;self.cached_rows=[];self.cached_mode='';self.query_signature=None;self.source_rows=None;self.content_index=None;self.index_revision=0;self.semantic_cache=OrderedDict();self.search_generation=0;self.inventory_job=None;self.initial_inventory=True;self.inventory_signatures={};self.undo_action=None;self.task_total=0;self.task_completed=0;self.task_label=""
  self.software_preview=None;self.preview_frame_index=-1;self.software_position=0;self.software_pause_once=False
  self.setWindowTitle('FrameShelf · 本地素材库');self.resize(1440,900);self.setMinimumSize(1100,720)
  self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio)
  self.models=Choice();self.models.addItem('不启用 AI','');self.models.currentIndexChanged.connect(lambda:self.store.set_setting('vision_model',self.models.currentData() or ''))
  self.embeddings=Choice();self.embeddings.addItem('当前视觉模型','');self.embeddings.currentIndexChanged.connect(lambda:self.store.set_setting('embedding_model',self.embeddings.currentData() or ''))
  host=QWidget();self.setCentralWidget(host);outer=QVBoxLayout(host);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
  self.theme=Choice();self.theme.addItems(['深色','浅色']);self.theme.setFixedWidth(96);self.theme.hide()
  dark=self.is_dark
  top=MaterialSurface(dark);top.setObjectName('top');tl=QHBoxLayout(top);tl.setContentsMargins(22,12,20,12);tl.setSpacing(12)
  mark=QLabel();mark.setPixmap(icon('grid','#6699ff',23).pixmap(23,23));tl.addWidget(mark);brand=QLabel('FrameShelf');brand.setObjectName('brand');brand.setFixedWidth(136);tl.addWidget(brand)
  self.query=QLineEdit();self.query.setObjectName('search');self.query.setPlaceholderText('搜索画面，例如：连接电脑充电线的特写');self.query.setClearButtonEnabled(True);self.query.setMinimumWidth(290);self.query.addAction(icon('search'),QLineEdit.ActionPosition.LeadingPosition);tl.addWidget(self.query,1)
  self.precise=self.button('AI 精找',self.semantic_search);self.precise.setIcon(icon('sparkle'));self.precise.setToolTip('让本地模型理解查询并比较已识别的画面描述，耗时较长');tl.addWidget(self.precise);tl.addWidget(self.button('添加目录',self.import_folder));outer.addWidget(top)
  self.search_debounce=QTimer(self);self.search_debounce.setSingleShot(True);self.search_debounce.setInterval(160);self.search_debounce.timeout.connect(self.refresh);self.query.textChanged.connect(self.search_changed);self.query.returnPressed.connect(self.refresh)
  shortcut=QAction(self);shortcut.setShortcut('Meta+K' if sys.platform=='darwin' else 'Ctrl+K');shortcut.triggered.connect(self.query.setFocus);self.addAction(shortcut)
  self.split=QSplitter();self.split.setChildrenCollapsible(False);outer.addWidget(self.split,1)
  left=MaterialSurface(dark);left.setMinimumWidth(184);left.setMaximumWidth(220);ll=QVBoxLayout(left);ll.setContentsMargins(12,22,12,16);ll.setSpacing(8)
  caption=QLabel('  素材库');caption.setObjectName('muted');ll.addWidget(caption);self.nav=QListWidget();self.nav.setObjectName('nav');self.nav.setIconSize(QSize(18,18))
  for label,symbol in [('全部素材','grid'),('收藏夹','heart'),('待 AI 分析','sparkle'),('分析失败','info'),('自定义分类','list'),('文件夹','folder'),('AI 识别','settings'),('目录与扫描','scan')]:
   item=QListWidgetItem(icon(symbol),label);item.setSizeHint(QSize(150,42));self.nav.addItem(item)
  self.nav.setCurrentRow(0);self.nav.currentTextChanged.connect(self.change_scope);ll.addWidget(self.nav,1)
  self.sources_hint=QLabel();self.sources_hint.setObjectName('muted');self.sources_hint.setWordWrap(True);ll.addWidget(self.sources_hint);scan=self.button('扫描新增',self.rescan);scan.setIcon(icon('scan'));ll.addWidget(scan);self.split.addWidget(left)
  self.pages=QStackedWidget();self.split.addWidget(self.pages)
  center=QWidget();cl=QVBoxLayout(center);cl.setContentsMargins(22,23,22,12);cl.setSpacing(14)
  heading=QHBoxLayout();heading.setSpacing(10);self.heading=QLabel('全部素材');self.heading.setObjectName('heading');heading.addWidget(self.heading);self.count=QLabel();self.count.setObjectName('count');heading.addWidget(self.count);heading.addStretch()
  self.identify=self.button('AI 分析',self.resume,'primary');self.identify.setIcon(icon('sparkle','#ffffff'));self.identify.setToolTip('选中素材时分析所选项；未选择时分析当前搜索和筛选结果');heading.addWidget(self.identify);cl.addLayout(heading)
  filters=QHBoxLayout();filters.setSpacing(8);self.kind=Choice();self.kind.addItems(['全部类型','视频','图片']);self.kind.currentIndexChanged.connect(self.refresh);filters.addWidget(self.kind)
  self.sort=Choice();self.sort.addItems(['相关程度','拍摄时间','视频时长']);self.sort.currentIndexChanged.connect(self.refresh);filters.addWidget(self.sort);filters.addStretch();self.layout_btn=self.button('列表',self.toggle_view,'quiet');self.layout_btn.setIcon(icon('list'));filters.addWidget(self.layout_btn);cl.addLayout(filters)
  self.search_mode=QLabel();self.search_mode.setObjectName('muted');cl.addWidget(self.search_mode)
  from .skimming import SkimGrid,DesktopSkimmer
  self.grid=SkimGrid();self.grid.setObjectName('media');self.grid.setViewMode(QListWidget.ViewMode.IconMode);self.grid.setResizeMode(QListWidget.ResizeMode.Adjust);self.grid.setMovement(QListWidget.Movement.Static);self.grid.setIconSize(QSize(192,108));self.grid.setGridSize(QSize(218,184));self.grid.setSpacing(0);self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.grid.currentItemChanged.connect(self.select);self.grid.itemDoubleClicked.connect(lambda item:self.play());self.grid.itemSelectionChanged.connect(self.update_analysis_label);self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu);self.grid.customContextMenuRequested.connect(self.grid_menu);self.grid.setItemDelegate(MediaDelegate(self.grid,dark));cl.addWidget(self.grid,1)
  self.empty=QLabel('还没有工作素材\n添加一个素材目录，即可开始整理与搜索');self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter);self.empty.setObjectName('empty');cl.addWidget(self.empty,1)
  paging=QHBoxLayout();self.previous_page=self.button('上一页',lambda:self.change_page(-1),'quiet');self.next_page=self.button('下一页',lambda:self.change_page(1),'quiet');self.page_label=QLabel();self.page_label.setObjectName('muted');paging.addWidget(self.previous_page);paging.addStretch();paging.addWidget(self.page_label);paging.addStretch();paging.addWidget(self.next_page);cl.addLayout(paging)
  self.pages.addWidget(center);self.pages.addWidget(self.make_ai_page());self.pages.addWidget(self.make_roots_page())
  right=MaterialSurface(dark);right.setObjectName('inspector');right.setMinimumWidth(282);right.setMaximumWidth(338);rl=QVBoxLayout(right);rl.setContentsMargins(18,24,18,16);rl.setSpacing(11)
  label=QLabel('素材信息');label.setObjectName('muted');rl.addWidget(label);self.title=QLabel('选择一个素材');self.title.setObjectName('section');self.title.setWordWrap(True);rl.addWidget(self.title)
  self.preview=QStackedWidget();self.preview.setFixedHeight(164);self.image=QLabel('在左侧选择素材');self.image.setObjectName('preview');self.image.setAlignment(Qt.AlignmentFlag.AlignCenter);self.preview.addWidget(self.image);self.video=QVideoWidget();self.preview.addWidget(self.video);self.player.setVideoOutput(self.video);self.video.videoSink().videoFrameChanged.connect(self.native_frame);self.native_failed=False;self.player.errorOccurred.connect(self.native_error);rl.addWidget(self.preview)
  controls=QHBoxLayout();play=self.button('播放',self.play);play.setIcon(icon('play'));controls.addWidget(play);controls.addWidget(self.button('外部打开',self.open_file,'quiet'));rl.addLayout(controls)
  self.seek=QSlider(Qt.Orientation.Horizontal);self.seek.sliderMoved.connect(self.seek_preview);self.seek.sliderPressed.connect(self.begin_scrub);self.seek.sliderReleased.connect(self.end_scrub);self.player.durationChanged.connect(lambda d:self.seek.setRange(0,int(d)));self.player.positionChanged.connect(lambda p:self.seek.setValue(int(p)) if not self.seek.isSliderDown() else None);rl.addWidget(self.seek)
  self.inspector_tabs=QTabWidget();rl.addWidget(self.inspector_tabs,1)
  details=QWidget();dv=QVBoxLayout(details);dv.setContentsMargins(2,14,2,0);dv.setSpacing(10);self.desc=QTextEdit();self.desc.setPlaceholderText('AI 识别后，这里会显示画面描述');self.desc.setReadOnly(True);dv.addWidget(self.desc,1);self.inspector_tabs.addTab(details,'画面描述');details=QWidget();dv=QVBoxLayout(details);dv.setContentsMargins(4,16,4,0);dv.setSpacing(12)
  label=QLabel('AI 标签');label.setObjectName('muted');dv.addWidget(label);self.tags=TagEditor();self.tags.setPlaceholderText('暂无标签');dv.addWidget(self.tags)
  label=QLabel('我的标记');label.setObjectName('muted');dv.addWidget(label);self.manual=TagEditor();self.manual.setPlaceholderText('添加标签，以逗号分隔');dv.addWidget(self.manual);self.category=QLineEdit();self.category.setPlaceholderText('分类');dv.addWidget(self.category)
  row=QHBoxLayout();self.favorite=Check('收藏');row.addWidget(self.favorite);row.addStretch();row.addWidget(self.button('保存',self.save));dv.addLayout(row);dv.addStretch();self.inspector_tabs.addTab(details,'标签')
  info=QWidget();iv=QVBoxLayout(info);iv.setContentsMargins(4,16,4,0);self.meta=QTextBrowser();self.meta.setOpenExternalLinks(False);iv.addWidget(self.meta,1);self.path=QLabel();self.path.setObjectName('muted');self.path.setWordWrap(True);self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse);iv.addWidget(self.path);self.inspector_tabs.addTab(info,'文件信息')
  rl.addWidget(self.button('在访达中显示' if sys.platform=='darwin' else '在文件夹中显示',self.reveal));self.right_pane=right;self.split.addWidget(right);self.split.setSizes([192,930,318])
  bottom=QWidget();bl=QHBoxLayout(bottom);bl.setContentsMargins(20,8,18,8);self.note=QLabel('就绪');self.note.setObjectName('muted');bl.addWidget(self.note,1);self.progress=TaskProgress(dark);self.progress.setTextVisible(False);self.progress.setRange(0,1);bl.addWidget(self.progress);self.pause=self.button('暂停',self.pause_task,'quiet');self.stop=self.button('停止',self.stop_task,'quiet');self.pause.setEnabled(False);self.stop.setEnabled(False);bl.addWidget(self.pause);bl.addWidget(self.stop);self.undo_button=self.button('撤销',self.undo_last,'quiet');self.undo_button.hide();bl.addWidget(self.undo_button);bl.addWidget(self.button('任务',self.show_log,'quiet'));outer.addWidget(bottom)
  self.halo=AnalysisEdges(self.grid,dark);self.skimmer=DesktopSkimmer(self.grid,self.store,self);self.grid.skim.connect(self.skimmer.hover);self.grid.skim_left.connect(self.skimmer.leave)
  self.preload_timer=QTimer(self);self.preload_timer.setSingleShot(True);self.preload_timer.setInterval(250);self.preload_timer.timeout.connect(self.prepare_player)
  self.seek_timer=QTimer(self);self.seek_timer.setSingleShot(True);self.seek_timer.setInterval(70);self.seek_timer.timeout.connect(lambda:self.player.setPosition(self.pending_seek));self.pending_seek=0;self.skimmer.inspector_frame.connect(self.show_skim_frame)
  self.timer=QTimer(self);self.timer.timeout.connect(self.refresh_during_work);self.timer.start(4000)
  self.schedule_timer=QTimer(self);self.schedule_timer.timeout.connect(self.scheduled_scan)
  self.model_timer=QTimer(self);self.model_timer.timeout.connect(self.load_models)
  self.preview_timer=QTimer(self);self.preview_timer.timeout.connect(self.draw_software_preview);self.preview_timer.start(40)
  self.apply_theme();self.refresh();self.update_roots()
  QApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
  if autostart:self.load_models();self.schedule_timer.start(15000);self.model_timer.start(30000);QTimer.singleShot(100,self.skimmer.warm);QTimer.singleShot(800,self.scheduled_scan)
 def is_dark(self):return QApplication.styleHints().colorScheme()==Qt.ColorScheme.Dark
 def apply_theme(self,*args):
  dark=self.is_dark();self.theme.setCurrentIndex(0 if dark else 1);self.setStyleSheet(stylesheet(dark)+QTabWidgetStyle(dark));palette=self.palette();palette.setColor(palette.ColorRole.Window,QColor(colors(dark)['bg']));palette.setColor(palette.ColorRole.Text,QColor(colors(dark)['text']));palette.setColor(palette.ColorRole.Base,QColor(colors(dark)['surface']));self.setPalette(palette)
  for widget in self.findChildren(QWidget):widget.update()
 def log(self,text):
  self.logs.append(text);self.logs=self.logs[-500:];self.note.setText(text);self.note.setToolTip(text)
  if hasattr(self,'log_text'):self.log_text.setPlainText('\n'.join(self.logs))
 def show_log(self):
  if not hasattr(self,'log_dock'):
   self.log_dock=QDockWidget('任务记录',self);self.log_dock.setAllowedAreas(Qt.DockWidgetArea.BottomDockWidgetArea);self.log_text=QTextEdit();self.log_text.setReadOnly(True);self.log_dock.setWidget(self.log_text);self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea,self.log_dock)
   self.log_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
  self.log_text.setPlainText('\n'.join(self.logs) or '尚无任务');self.log_dock.show();self.log_text.setFocus()
 def offer_undo(self,callback):self.undo_action=callback;self.undo_button.show()
 def undo_last(self):
  if self.undo_action:self.undo_action();self.undo_action=None;self.undo_button.hide();self.update_roots();self.invalidate();self.refresh()
 def active_task(self):
  return next((job for job in (self.worker,self.searcher) if job and job.isRunning()),None)
 def begin_task(self,label,pausable=True):
  self.task_label=label;self.task_completed=0;self.task_total=0;self.progress.setRange(0,0);self.pause.setEnabled(pausable);self.pause.setText('暂停');self.stop.setEnabled(True);self.precise.setEnabled(False);self.identify.setEnabled(False);self.log(label+' · 正在准备')
 def task_progressed(self,completed,total,phase):
  self.task_completed=completed;self.task_total=total
  if total:self.progress.setRange(0,total);self.progress.setValue(completed)
  self.log(f'{self.task_label} · {phase} {completed}/{total}')
 def finish_task(self):
  self.pause.setEnabled(False);self.stop.setEnabled(False);self.pause.setText('暂停');self.precise.setEnabled(True);self.identify.setEnabled(True);self.progress.setRange(0,1);self.progress.setValue(1);self.halo.finish()
 def pause_task(self):
  job=self.active_task()
  if not job:return
  if job.pipeline.paused.is_set():job.pipeline.paused.clear();self.pause.setText('暂停');self.log('任务继续')
  else:job.pipeline.paused.set();self.pause.setText('继续');self.log('已暂停队列 · 当前调用结束后暂停；可随时停止')
 def stop_task(self):
  job=self.active_task()
  if not job:return
  job.pipeline.cancelled.set();job.pipeline.paused.clear();self.pause.setEnabled(False);self.stop.setEnabled(False);self.log('正在停止任务，已完成的结果会保留')
 def make_ai_page(self):
  page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(30,28,30,24);layout.setSpacing(18)
  title=QLabel('本地 AI');title.setObjectName('heading');layout.addWidget(title);subtitle=QLabel('选择适合你电脑的模型。素材识别和搜索都在本机完成。');subtitle.setObjectName('muted');layout.addWidget(subtitle)
  card=QWidget();card.setObjectName('card');form=QVBoxLayout(card);form.setContentsMargins(22,22,22,22);form.setSpacing(14);label=QLabel('视觉模型');label.setObjectName('section');form.addWidget(label)
  self.catalog_combo=Choice();self.catalog_combo.setItemDelegate(ModelDelegate(self.catalog_combo));self.catalog_combo.setMinimumHeight(42);self.catalog_combo.setMaxVisibleItems(6);self.catalog_combo.view().setMinimumWidth(540);form.addWidget(self.catalog_combo)
  self.model_detail=QLabel('正在检测已安装的模型…');self.model_detail.setObjectName('muted');self.model_detail.setWordWrap(True);form.addWidget(self.model_detail)
  actions=QHBoxLayout();self.model_action=self.button('使用模型',self.model_command,'primary');actions.addWidget(self.model_action);self.model_cancel=self.button('暂停下载',lambda:self.manager.command({'action':'cancel'}));self.model_cancel.setEnabled(False);actions.addWidget(self.model_cancel);actions.addStretch();form.addLayout(actions)
  self.download_status=QLabel('仅在点击下载后获取模型');self.download_status.setObjectName('muted');self.download_status.setWordWrap(True);form.addWidget(self.download_status);layout.addWidget(card)
  options=QWidget();options.setObjectName('card');v=QVBoxLayout(options);v.setContentsMargins(22,22,22,22);v.setSpacing(14);label=QLabel('分析偏好');label.setObjectName('section');v.addWidget(label)
  self.profile=Choice();self.profile.addItem('快速识别 · 每条视频 1 张关键帧','quick');self.profile.addItem('细致识别 · 每条视频 3 张关键帧','detail');self.profile.setCurrentIndex(max(0,self.profile.findData(self.store.setting('analysis_profile','detail'))));self.profile.currentIndexChanged.connect(lambda:self.store.set_setting('analysis_profile',self.profile.currentData()));v.addWidget(self.profile)
  self.reduce_motion=Check('减少动态效果');self.reduce_motion.setChecked(self.store.setting('reduce_motion','0')=='1');self.reduce_motion.toggled.connect(lambda on:self.store.set_setting('reduce_motion','1' if on else '0'));v.addWidget(self.reduce_motion)
  self.ai_start=self.button('返回素材，开始分析',lambda:self.nav.setCurrentRow(0));v.addWidget(self.ai_start,0,Qt.AlignmentFlag.AlignLeft);layout.addWidget(options);layout.addStretch();self.catalog_combo.currentIndexChanged.connect(self.catalog_selected);return page
 def make_roots_page(self):
  page=QWidget();v=QVBoxLayout(page);v.setContentsMargins(30,28,30,24);v.setSpacing(18);label=QLabel('素材目录');label.setObjectName('heading');v.addWidget(label)
  hint=QLabel('管理你添加的文件夹及其子文件夹；打开时检查变化，使用期间同步新增、删除和改名。');hint.setObjectName('muted');hint.setWordWrap(True);v.addWidget(hint)
  self.roots_list=QListWidget();self.roots_list.setObjectName('roots');self.roots_list.setWordWrap(True);v.addWidget(self.roots_list,1)
  row=QHBoxLayout();row.addWidget(self.button('添加目录',self.import_folder,'primary'));row.addWidget(self.button('扫描设置',self.edit_root));row.addWidget(self.button('移出素材库',self.forget_root));row.addStretch();v.addLayout(row);v.addWidget(self.button('恢复忽略的素材',self.restore_hidden,'quiet'),0,Qt.AlignmentFlag.AlignLeft);return page
 def update_roots(self):
  self.roots_list.clear();roots=self.library.roots()
  for root in roots:
   item=QListWidgetItem(Path(root['path']).name+'\n'+root['path']+'\n'+'自动检测文件变化'+' · '+root['message']);item.setData(Qt.ItemDataRole.UserRole,root);self.roots_list.addItem(item)
  self.sources_hint.setText(f'{len(roots)} 个工作目录\n原文件只读 · 所有分析留在本机')
 def configure_root(self,existing=None):
  if self.worker and self.worker.isRunning():return self.log('请先停止当前任务，再调整扫描范围')
  dialog=RootDialog(self,existing)
  if dialog.exec()!=QDialog.DialogCode.Accepted:return
  try:
   root=self.library.configure(dialog.folder.text(),(),1800,True,dialog.auto.isChecked());self.update_roots();self.invalidate();self.refresh()
   if existing is None:self.start(folder=root,limit=0)
  except Exception as error:QMessageBox.warning(self,'目录未添加',str(error))
 def import_folder(self):self.configure_root()
 def edit_root(self):
  item=self.roots_list.currentItem()
  if item:self.configure_root(item.data(Qt.ItemDataRole.UserRole))
 def forget_root(self):
  if self.worker and self.worker.isRunning():return self.log('请先停止任务再调整目录')
  item=self.roots_list.currentItem()
  if item:
   root=item.data(Qt.ItemDataRole.UserRole);self.offer_undo(lambda:self.library.configure(root['path'],(),root['interval'],bool(root['scheduled']),bool(root['auto_ai'])));self.library.forget(root['path']);self.update_roots();self.invalidate();self.refresh();self.log('已停止管理，索引标签与原文件均保留')
 def restore_hidden(self):self.library.restore_hidden();self.invalidate();self.refresh();self.log('已恢复目录内此前忽略的素材')
 def unhide(self,paths):
  with self.store.connect() as c:c.executemany("DELETE FROM library_hidden WHERE path=?",[(p,) for p in paths])
 def grid_menu(self,point):
  menu=QMenu(self);action=menu.addAction('忽略所选素材（保留原文件）');chosen=menu.exec(self.grid.mapToGlobal(point))
  if chosen==action:
   if self.worker and self.worker.isRunning():return self.log('请先停止任务再调整范围')
   paths=[i.data(Qt.ItemDataRole.UserRole)['path'] for i in self.grid.selectedItems()];self.library.hide(paths);self.offer_undo(lambda:self.unhide(paths));self.invalidate();self.refresh()
 def change_scope(self,text):
  self.right_pane.setVisible(text not in ('AI 识别','目录与扫描'))
  if text in ('AI 识别','目录与扫描'):self.pages.setCurrentIndex(1 if text=='AI 识别' else 2);self.update_roots();return
  self.pages.setCurrentIndex(0);self.scope=text;self.scope_value=''
  if text in ('文件夹','自定义分类'):
   values=[r['path'] for r in self.library.roots()] if text=='文件夹' else sorted({r['category'] for r in self.library.rows() if r['category']})
   if values:
    menu=QMenu(self);actions={menu.addAction(value):value for value in ['全部']+values};item=self.nav.currentItem();chosen=menu.exec(self.nav.viewport().mapToGlobal(self.nav.visualItemRect(item).bottomLeft()))
    if chosen in actions and actions[chosen]!='全部':self.scope_value=actions[chosen]
  self.heading.setText(Path(self.scope_value).name if text=='文件夹' and self.scope_value else self.scope_value or text);self.refresh()
 def search_changed(self):
  if self.query.text().strip() and self.pages.currentIndex()!=0:self.nav.setCurrentRow(0)
  self.search_debounce.start()
 def invalidate(self):
  self.source_rows=None;self.semantic_cache.clear();self.index_revision+=1
 def save(self):
  self.invalidate();Window.save(self)
 def filtered_rows(self):
  if self.source_rows is None:self.source_rows=self.library.rows();self.content_index=ContentIndex(self.source_rows)
  rows=self.source_rows;scope=self.scope
  if scope=='收藏夹':rows=[r for r in rows if r['favorite']]
  elif scope=='待 AI 分析':rows=[r for r in rows if r['ai_status']!='ready']
  elif scope=='分析失败':rows=[r for r in rows if r['status']=='error' or r['ai_status']=='error']
  elif scope=='文件夹' and self.scope_value:rows=[r for r in rows if Path(r['path']).is_relative_to(self.scope_value)]
  elif scope=='自定义分类' and self.scope_value:rows=[r for r in rows if r['category']==self.scope_value]
  if scope!='分析失败':rows=[r for r in rows if r['status']!='error']
  if self.kind.currentIndex():rows=[r for r in rows if r['kind']==('video' if self.kind.currentIndex()==1 else 'image')]
  return rows
 def refresh(self):
  if not hasattr(self,'query') or not hasattr(self,'grid'):return
  self.search_generation+=1
  signature=(self.scope,self.scope_value,self.kind.currentIndex(),self.sort.currentIndex(),self.query.text())
  if signature!=self.query_signature:self.page_offset=0;self.query_signature=signature
  rows=self.filtered_rows();q=self.query.text().strip();start=time.monotonic()
  if q:rows=self.content_index.search(q,{r['id'] for r in rows})
  mode=f'本地画面检索 · {(time.monotonic()-start)*1000:.0f} ms' if q else '按住 ⌘ 多选' if sys.platform=='darwin' else '按住 Ctrl 多选'
  self.populate(rows,mode)
 def semantic_search(self):
  q=self.query.text().strip()
  if not q:return self.query.setFocus()
  model=self.models.currentData() or '';embedding=self.embeddings.currentData() or ''
  if not model and not embedding:return self.log('请在本地 AI 页面选择一个已安装模型')
  if self.searcher and self.searcher.isRunning():return self.log('AI 精找正在进行；可以继续普通搜索')
  if self.active_task():return self.log('请先停止当前任务')
  rows=self.filtered_rows();key=(q,self.scope,self.scope_value,self.kind.currentIndex(),self.index_revision,model,embedding)
  self.search_generation+=1;generation=self.search_generation
  if key in self.semantic_cache:
   found,mode=self.semantic_cache[key];self.populate(list(found),mode+' · 已缓存');return
  self.begin_task('AI 精找');self.halo.trigger(reduced=self.reduce_motion.isChecked() or system_reduced_motion());self.search_mode.setText('AI 正在比较画面描述 · 本地结果仍可浏览')
  worker=LibrarySearchWork(rows,q,embedding,model);self.searcher=worker
  def ready(found,mode):
   if '暂不可用' not in mode:
    self.semantic_cache[key]=(found,mode)
    while len(self.semantic_cache)>16:self.semantic_cache.popitem(last=False)
   if generation==self.search_generation and q==self.query.text().strip():self.page_offset=0;self.populate(found,mode)
  worker.ready.connect(ready);worker.message.connect(self.log);worker.finished.connect(self.finish_task);worker.start()
 def change_page(self,direction):
  self.page_offset=max(0,self.page_offset+direction*200);self.populate(self.cached_rows,self.cached_mode)
 def populate(self,rows,mode):
  if self.sort.currentIndex()==1:rows.sort(key=lambda r:self.summary(r).get('date',''),reverse=True)
  if self.sort.currentIndex()==2:rows.sort(key=lambda r:self.summary(r)['duration'],reverse=True)
  self.cached_rows=rows;self.cached_mode=mode;total=len(rows);self.page_offset=min(self.page_offset,max(0,((total-1)//200)*200));page=rows[self.page_offset:self.page_offset+200]
  selected={i.data(Qt.ItemDataRole.UserRole)['id'] for i in self.grid.selectedItems()};self.grid.clear_skim();self.skimmer.leave();self.grid.blockSignals(True);self.grid.clear()
  for row in page:
   item=QListWidgetItem(QIcon(row['thumb']) if row['thumb'] else QIcon(),Path(row['path']).name);item.setData(Qt.ItemDataRole.UserRole,row);item.setToolTip(Path(row['path']).name);self.grid.addItem(item)
   if row['id'] in selected:item.setSelected(True)
  self.grid.blockSignals(False);self.count.setText(str(total)+' 项');self.empty.setVisible(not rows);self.empty.setText('没有找到匹配的画面' if self.query.text().strip() else '还没有工作素材\n添加一个素材目录，即可开始整理与搜索');self.grid.setVisible(bool(rows));self.search_mode.setText(mode)
  self.previous_page.setEnabled(self.page_offset>0);self.next_page.setEnabled(self.page_offset+200<total);self.page_label.setText(f'{self.page_offset//200+1} / {max(1,(total+199)//200)}');self.update_analysis_label()
 def update_analysis_label(self):
  n=len(self.grid.selectedItems());self.identify.setText(f'分析所选 {n} 项' if n else 'AI 分析')
 def select(self,item,old=None):
  if not item:return
  self.native_failed=False;self.preload_timer.stop();self.seek_timer.stop();self.skimmer.cancel()
  row=item.data(Qt.ItemDataRole.UserRole)
  if self.software_preview:self.software_preview.close();self.software_preview=None
  self.player.stop();self.preview_requested=False;self.current=row;self.title.setText(Path(row['path']).name);m=self.summary(row)
  pix=QPixmap(row['thumb'] or '');self.image.setPixmap(pix.scaled(self.image.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation));self.preview.setCurrentWidget(self.image)
  self.meta.setHtml(metadata_html(row))
  self.tags.setText(', '.join(json.loads(row['ai_tags'])));self.manual.setText(', '.join(json.loads(row['user_tags'])));self.category.setText(row['category']);self.favorite.setChecked(bool(row['favorite']));self.path.setText(row['path'])
  self.desc.setPlainText(self.description_text(row) or '识别后可查看画面描述，并通过自然语言查找素材。');self.seek.setRange(0,int(m['duration']*1000));self.seek.setValue(0);self.preload_timer.start()
 def prepare_player(self):
  if self.current and self.current['kind']=='video' and Path(self.current['path']).is_file():
   url=QUrl.fromLocalFile(self.current['path'])
   if self.player.source()!=url:self.player.setSource(url)
 def native_frame(self,frame):
  if frame.isValid() and self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState and self.current and self.player.source()==QUrl.fromLocalFile(self.current['path']):self.preview.setCurrentWidget(self.video)
 def native_error(self,*args):
  if self.current and not self.native_failed and self.player.source()==QUrl.fromLocalFile(self.current['path']):
   self.native_failed=True;self.player.stop();self.log('此格式可使用 FFmpeg 无声预览，也可外部打开')
   if getattr(self,'preview_requested',False):Window.play(self)
 def play(self):
  if not self.current or self.current['kind']!='video':return
  self.preview_requested=True;self.preload_timer.stop();self.skimmer.cancel()
  if self.native_failed:return Window.play(self)
  if self.software_preview:self.software_preview.close();self.software_preview=None
  if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:self.player.pause();return
  path=QUrl.fromLocalFile(self.current['path'])
  if self.player.source()!=path:self.player.setSource(path)
  self.player.play()
 def begin_scrub(self):
  self.was_playing=self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState;self.player.pause()
 def end_scrub(self):
  self.seek_timer.stop();self.player.setPosition(self.seek.value())
  if getattr(self,'was_playing',False):self.skimmer.cancel();self.player.play()
 def show_skim_frame(self,pix,seconds):
  if self.current and self.skimmer.ident==self.current['id']:
   self.image.setPixmap(pix.scaled(self.image.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation));self.preview.setCurrentWidget(self.image)
 def seek_preview(self,milliseconds):
  if not self.current or self.current['kind']!='video':return
  self.skimmer.seek(self.current,milliseconds/1000)
  if self.player.source().isLocalFile() and not self.native_failed:self.pending_seek=milliseconds;self.seek_timer.start()
 def toggle_view(self):
  is_grid=self.grid.viewMode()==QListWidget.ViewMode.IconMode;self.grid.setViewMode(QListWidget.ViewMode.ListMode if is_grid else QListWidget.ViewMode.IconMode);self.grid.setGridSize(QSize(0,78) if is_grid else QSize(218,184));self.grid.setIconSize(QSize(100,64) if is_grid else QSize(192,108));self.layout_btn.setText('网格' if is_grid else '列表')
 def rescan(self):
  roots=self.library.roots()
  if not roots:return self.import_folder()
  self.start()
 def scheduled_scan(self):
  if self.active_task() or (self.inventory_job and self.inventory_job.isRunning()):return
  job=InventoryWork(self.library);self.inventory_job=job;job.ready.connect(self.inventory_ready);job.start()
 def inventory_ready(self,results):
  changed=[r for r in results if r.get('total')];initial=self.initial_inventory;self.initial_inventory=False
  fresh=[r for r in changed if self.inventory_signatures.get(r['root'])!=r['signature']]
  for r in results:
   if r.get('error'):self.log('目录检查未完成：'+r['error'])
   elif r.get('offline'):self.library.status(r['root'],'离线 · 等待硬盘重新连接')
   else:self.inventory_signatures[r['root']]=r['signature']
  self.update_roots()
  if not changed or self.active_task():return
  if initial:
   summary='\n'.join(f"{Path(r['root']).name}：新增 {r['added']}，变化 {r['changed']}，移除 {r['removed']}，待读取 {r['pending']}" for r in changed)
   dialog=QMessageBox(self);dialog.setWindowTitle('发现待扫描的素材');dialog.setText(summary);scan=dialog.addButton('扫描变化',QMessageBox.ButtonRole.AcceptRole);dialog.addButton('稍后',QMessageBox.ButtonRole.RejectRole);dialog.exec()
   if dialog.clickedButton()!=scan:return
   fresh=changed
  if fresh:self.start(roots=[r for r in self.library.roots() if r['path'] in {c['root'] for c in fresh}])
 def resume(self):
  if not self.library.roots():return self.log('先添加专门存放工作素材的目录')
  if not self.models.currentData():self.nav.setCurrentRow(6);return self.log('请先选择已安装的本地视觉模型')
  paths={i.data(Qt.ItemDataRole.UserRole)['path'] for i in self.grid.selectedItems()} or {r['path'] for r in self.cached_rows}
  if not paths:return self.log('当前没有可分析的素材')
  self.start(manual_ai=True,selected_paths=paths)
 def start(self,folder=None,limit=0,roots=None,manual_ai=False,selected_paths=None):
  if self.active_task():self.log('当前任务尚未结束');return False
  selected=roots if roots is not None else [r for r in self.library.roots() if not folder or r['path']==folder]
  self.worker=LibraryWork(self.library,selected,self.models.currentData() or '',self.embeddings.currentData() or '',self.profile.currentData(),manual_ai,limit,selected_paths);self.worker.message.connect(self.log);self.worker.task_progress.connect(self.task_progressed);self.worker.asset_event.connect(self.halo.asset);self.worker.finished_work.connect(self.done);self.worker.finished.connect(self.update_roots);self.begin_task('AI 分析' if manual_ai else '扫描素材')
  if manual_ai or any(r['auto_ai'] for r in selected):self.halo.trigger(reduced=self.reduce_motion.isChecked() or system_reduced_motion())
  self.identify.setEnabled(False);self.worker.start();return True
 def done(self,text):
  self.finish_task();self.log(text);self.invalidate();self.refresh();self.update_roots()
 def load_models(self):
  Window.load_models(self)
 def models_loaded(self,names):
  Window.models_loaded(self,names)
  if self.catalog_job and self.catalog_job.isRunning():return
  job=CatalogWork(self.manager);job.ready.connect(self.catalog_loaded);self.catalog_job=job;self.model_jobs.append(job);job.start()
 def catalog_loaded(self,catalog):
  if 'error' in catalog:return self.log(catalog['error'])
  selected=self.catalog_combo.currentData();selected_id=selected.get('id') if selected else None;self.catalog_combo.blockSignals(True);self.catalog_combo.clear()
  for card in catalog['models']:self.catalog_combo.addItem(('推荐 · ' if card['recommended'] else '')+card['name'],card)
  index=next((i for i in range(self.catalog_combo.count()) if self.catalog_combo.itemData(i)['id']==selected_id),next((i for i in range(self.catalog_combo.count()) if self.catalog_combo.itemData(i).get('selected')),0));self.catalog_combo.setCurrentIndex(index);self.catalog_combo.blockSignals(False);self.catalog_selected()
 def catalog_selected(self):
  card=self.catalog_combo.currentData()
  if not card:return
  self.model_detail.setText(card['use']+f"\n建议内存 {card['minimum_ram_gb']} GB 起 · 下载约 {card['size']/1e9:.1f} GB")
  self.model_action.setText('使用此模型' if card['installed'] else '继续下载' if card.get('resume_available') else '下载此模型');self.model_action.setEnabled(not self.manager.running)
 def model_command(self):
  card=self.catalog_combo.currentData()
  if not card:return
  try:
   self.manager.command({'action':'select' if card['installed'] else 'download','id':card['id']})
   if card['installed']:
    i=self.models.findData(card['tag'])
    if i<0:self.models.addItem(card['tag'],card['tag']);i=self.models.count()-1
    self.models.setCurrentIndex(i);self.log('已选用本地模型 '+card['name'])
   else:self.log('已开始下载所选模型');self.model_action.setEnabled(False)
  except Exception as error:self.log(str(error))
 def refresh_during_work(self):
  if self.worker and self.worker.isRunning():self.invalidate()
  status=self.manager.status;self.model_cancel.setEnabled(self.manager.running)
  if self.manager.running:self.download_status.setText(status.get('message','')+f" · {status.get('completed',0)/1e9:.2f} / {status.get('total',1)/1e9:.2f} GB")
 def closeEvent(self,event):
  if any(j.isRunning() for j in self.model_jobs):event.ignore();self.log('正在完成模型检测，请稍后关闭');return
  if self.manager.running:self.manager.cancel.set();self.log('正在暂停模型下载，请稍后再关闭');event.ignore();return
  if self.worker and self.worker.isRunning():event.ignore();self.log('请先停止当前任务，再关闭窗口');return
  if self.searcher and self.searcher.isRunning():event.ignore();self.log('AI 精找结束后即可关闭窗口');return
  if self.inventory_job and self.inventory_job.isRunning():self.inventory_job.requestInterruption();event.ignore();self.log('正在结束目录检查，请稍后关闭');return
  self.preload_timer.stop();self.seek_timer.stop()
  if not self.skimmer.close():self.log('正在结束预览，请稍后关闭');event.ignore();return
  self.halo.stop();Window.closeEvent(self,event)

def QTabWidgetStyle(dark):
 c=colors(dark);return f"QTabWidget::pane {{border:0;}} QTabBar::tab {{padding:9px 12px;color:{c['muted']};border-bottom:2px solid transparent;}} QTabBar::tab:selected {{color:{c['text']};border-bottom:2px solid {c['accent']};}}"

def main():
 app=QApplication(sys.argv);app.setApplicationName('FrameShelf');app.setOrganizationName('FrameShelf');window=LibraryWindow(Store());window.show();sys.exit(app.exec())

def smoke_check():
 import tempfile
 app=QApplication.instance() or QApplication([])
 with tempfile.TemporaryDirectory() as tmp:
  window=LibraryWindow(Store(Path(tmp)/'index'),autostart=False);window.show();app.processEvents()
  result={'normal_window':window.isWindow(),'always_on_top':bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint),'configured_roots':len(window.library.roots()),'background_scan_started':bool(window.worker),'halo_idle':not window.halo.running,'editor_integration_started':window.resolve_job is not None}
  assert result['normal_window'] and not result['always_on_top'] and not result['background_scan_started'] and not result['editor_integration_started']
  from PIL import Image
  from .core import Pipeline
  import hashlib
  source=Path(tmp)/'work';source.mkdir();image=source/'fixture.png';Image.new('RGB',(32,24),'blue').save(image);before=hashlib.sha256(image.read_bytes()).hexdigest()
  root=window.library.configure(source);paths=window.library.discover(root);Pipeline(window.store).execute(asset_paths=set(paths));row=window.library.rows()[0]
  result['synthetic_metadata_ready']=row['status']=='ready';result['source_unchanged']=hashlib.sha256(image.read_bytes()).hexdigest()==before
  assert result['synthetic_metadata_ready'] and result['source_unchanged']
  window.close();print(json.dumps(result))
