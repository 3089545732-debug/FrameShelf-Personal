"""FrameShelf Windows ARM64 workspace using the same local backend as the Mac app."""
import base64,html,json,os,queue,sys,threading,time,uuid
from pathlib import Path
from PySide6.QtCore import Qt,QObject,QRect,QSize,QTimer,QUrl,Signal,QPropertyAnimation,QEasingCurve,QRectF,QPointF
from PySide6.QtGui import QAction,QColor,QGuiApplication,QIcon,QKeySequence,QPixmap,QPainter,QPainterPath,QRegion,QShortcut,QLinearGradient,QFont,QPen
from PySide6.QtWidgets import (QAbstractItemView,QApplication,QCheckBox,QComboBox,QDialog,QFileDialog,QFrame,QGridLayout,QGraphicsOpacityEffect,QHBoxLayout,QLabel,QLineEdit,QListView,QListWidget,QListWidgetItem,QMainWindow,QMenu,QMessageBox,QPlainTextEdit,QPushButton,QRubberBand,QScrollArea,QSizePolicy,QSlider,QSplitter,QStackedWidget,QTabWidget,QTextBrowser,QTextEdit,QToolButton,QVBoxLayout,QWidget,QWidgetAction,QStyle)
from PySide6.QtMultimedia import QAudioOutput,QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from .native_backend import Backend
from .windows_logic import NAV,MANAGE,FILTERS,SORTS,merge_page_selection,pending,select_rows
from .windows_glass import AnalysisLight,SearchSpinner,set_backdrop,configure_window,hit_test
from .windows_runtime import ARCH as RUNTIME_ARCH,SIZE as RUNTIME_SIZE,RuntimeDownload,runtime_executable
from .core import default_data,tool
from .design import MediaDelegate,TaskProgress
from .windows_icons import icon
from .windows_layout import popup_rect,preview_height
from .desktop import ModelDelegate
from .skimming import SkimGrid

RESOURCES=Path(__file__).resolve().parents[1]/'resources'

def siri_icon(symbol,size=20):
 return icon(symbol,'siri',size)

class FluentCombo(QComboBox):
 def paintEvent(self,event):
  super().paintEvent(event);owner=self.parentWidget()
  while owner and not hasattr(owner,'is_dark'):owner=owner.parentWidget()
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setPen(QColor('#adb2bc' if owner and owner.is_dark() else '#5f6874'))
  x=self.width()-16;y=self.height()/2;p.drawLine(QPointF(x-3.5,y-2),QPointF(x,y+1.5));p.drawLine(QPointF(x,y+1.5),QPointF(x+3.5,y-2));p.end()

class WindowsModelDelegate(ModelDelegate):
 def sizeHint(self,option,index):return QSize(460,86 if index.data(Qt.ItemDataRole.UserRole) else 42)
 def paint(self,painter,option,index):
  card=index.data(Qt.ItemDataRole.UserRole) or {};dark=self.parent().window().is_dark();painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
  selected=bool(option.state & QStyle.StateFlag.State_Selected);painter.fillRect(option.rect,QColor('#24262c' if dark else '#ffffff'))
  if selected and card:painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor('#303f5c' if dark else '#e8f0ff'));painter.drawRoundedRect(QRectF(option.rect).adjusted(3,2,-3,-2),8,8)
  rect=option.rect.adjusted(14,8,-14,-8)
  if card:
   chosen=self.parent().currentData() or {};checked=chosen.get('id')==card.get('id');circle=QRectF(rect.left(),rect.top()+2,16,16);painter.setPen(QPen(QColor('#1680f8' if checked else '#98a2af'),1.3));painter.setBrush(QColor('#1680f8') if checked else Qt.BrushStyle.NoBrush);painter.drawEllipse(circle)
   if checked:painter.setPen(QPen(QColor('#ffffff'),1.5));painter.drawLine(QPointF(circle.left()+4,circle.top()+8),QPointF(circle.left()+7,circle.top()+11));painter.drawLine(QPointF(circle.left()+7,circle.top()+11),QPointF(circle.left()+12,circle.top()+5))
   rect=rect.adjusted(26,0,0,0)
  painter.setPen(QColor('#f3f4f8' if dark else '#20232a'));font=QFont(option.font);font.setBold(bool(card));painter.setFont(font)
  painter.drawText(rect,Qt.AlignmentFlag.AlignTop,('推荐 · ' if card.get('recommended') else '')+(card.get('name') or '点击选择本地模型'))
  if card:
   painter.setFont(option.font);painter.setPen(QColor('#9a9da9' if dark else '#777e8b'));painter.drawText(rect.adjusted(0,24,0,0),Qt.AlignmentFlag.AlignTop,card.get('use','')[:65]);painter.drawText(rect.adjusted(0,46,0,0),Qt.AlignmentFlag.AlignTop,('已安装' if card.get('installed') else '待下载')+f" · 建议内存 {card.get('minimum_ram_gb',0)} GB 起 · {card.get('size',0)/1e9:.1f} GB")
  painter.restore()

class PopupSurface(QFrame):
 """Paint the entire popup opaque so the workspace never shows through."""
 def __init__(self,parent,surface,border):
  super().__init__(parent,Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
  self.surface=QColor(surface);self.border=QColor(border);self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent,True)
 def resizeEvent(self,event):
  super().resizeEvent(event);path=QPainterPath();path.addRoundedRect(QRectF(self.rect()),12,12);self.setMask(QRegion(path.toFillPolygon().toPolygon()))
 def paintEvent(self,event):
  painter=QPainter(self);painter.fillRect(self.rect(),self.surface);painter.setRenderHint(QPainter.RenderHint.Antialiasing);painter.setBrush(Qt.BrushStyle.NoBrush);painter.setPen(QPen(self.border,1));painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),12,12);painter.end()

class AnchoredCombo(FluentCombo):
 """A compact popup placed beside the control instead of over the page."""
 def __init__(self,parent=None,model_cards=False):
  super().__init__(parent);self.model_cards=model_cards;self._popup=None
 def showPopup(self):
  if not self.count():return
  owner=self.parentWidget()
  while owner and not hasattr(owner,'is_dark'):owner=owner.parentWidget()
  dark=bool(owner and owner.is_dark());surface='#24262c' if dark else '#ffffff';ink='#f3f4f8' if dark else '#20232a';muted='#aaaeb9' if dark else '#737e8b';selected='#303f5c' if dark else '#e8f0ff';border='#50535c' if dark else '#d8dce3'
  popup=PopupSurface(self.window(),surface,border);self._popup=popup;popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose,True)
  popup.setStyleSheet(f'''QLabel {{background:transparent;border:0;color:{ink};font-size:13px;font-weight:600;}} QListWidget {{background:transparent;color:{ink};border:0;outline:0;padding:0;}} QListWidget::item {{border:0;border-radius:7px;padding:7px;min-height:22px;}} QListWidget::item:selected {{background:{selected};color:{ink};}} QScrollBar:vertical {{background:transparent;width:8px;margin:4px 0;}} QScrollBar::handle:vertical {{background:{muted};min-height:25px;border-radius:4px;}} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}''')
  layout=QVBoxLayout(popup);layout.setContentsMargins(8,8,8,8);layout.setSpacing(6)
  if self.model_cards:
   heading=QLabel('选择视觉模型');heading.setContentsMargins(9,3,0,3);layout.addWidget(heading)
  listing=QListWidget(popup);listing.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);listing.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel);layout.addWidget(listing,1)
  if self.model_cards:listing.setItemDelegate(WindowsModelDelegate(self))
  first=1 if self.model_cards else 0
  for index in range(first,self.count()):
   item=QListWidgetItem(self.itemText(index));item.setData(Qt.ItemDataRole.UserRole,self.itemData(index));item.setData(Qt.ItemDataRole.UserRole+1,index);listing.addItem(item)
  if listing.count():listing.setCurrentRow(max(0,min(listing.count()-1,self.currentIndex()-first)))
  def choose(item):
   if not popup.isVisible():return
   index=item.data(Qt.ItemDataRole.UserRole+1);self.setCurrentIndex(index);self.activated.emit(index);popup.close();self.setFocus(Qt.FocusReason.PopupFocusReason)
  listing.itemClicked.connect(choose);listing.itemActivated.connect(choose)
  def clear_popup(*_):
   if self._popup is popup:self._popup=None
  popup.destroyed.connect(clear_popup)
  anchor=self.mapToGlobal(self.rect().topLeft());screen=QGuiApplication.screenAt(self.mapToGlobal(self.rect().center())) or self.window().screen() or QGuiApplication.primaryScreen();available=screen.availableGeometry()
  desired=(max(self.width(),380) if self.model_cards else self.width(),min(470,48+86*listing.count()) if self.model_cards else min(320,18+36*listing.count()))
  popup.setGeometry(*popup_rect((anchor.x(),anchor.y(),self.width(),self.height()),desired,(available.x(),available.y(),available.width(),available.height())))
  popup.show();listing.setFocus(Qt.FocusReason.PopupFocusReason)
  if listing.currentItem():listing.scrollToItem(listing.currentItem(),QAbstractItemView.ScrollHint.PositionAtCenter)

class SelectableSkimGrid(SkimGrid):
 replace_selection=Signal()
 def __init__(self):
  super().__init__();self.band=QRubberBand(QRubberBand.Shape.Rectangle,self.viewport());self.band_origin=None;self.band_base=set();self.band_active=False
 def mousePressEvent(self,event):
  if event.button()==Qt.MouseButton.LeftButton:
   modifiers=event.modifiers();additive=bool(modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
   before={item.data(Qt.ItemDataRole.UserRole)['id'] for item in self.selectedItems()}
   if not additive:self.replace_selection.emit()
   point=event.position().toPoint();index=self.indexAt(point);blank=not index.isValid() or not self.visualRect(index).adjusted(6,5,-6,-5).contains(point)
   if blank:
    self.band_origin=point;self.band_base=before if additive else set();self.band_active=False
    if not additive:self.clearSelection()
    self.setFocus(Qt.FocusReason.MouseFocusReason);self.clear_skim();event.accept();return
  super().mousePressEvent(event)
 def mouseMoveEvent(self,event):
  if self.band_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
   point=event.position().toPoint()
   if not self.band_active and (point-self.band_origin).manhattanLength()>=QApplication.startDragDistance():self.band_active=True;self.clear_skim();self.band.show()
   if self.band_active:
    rect=QRect(self.band_origin,point).normalized();self.band.setGeometry(rect);self.blockSignals(True)
    for i in range(self.count()):
     item=self.item(i);ident=item.data(Qt.ItemDataRole.UserRole)['id'];item.setSelected(ident in self.band_base or self.visualItemRect(item).adjusted(6,5,-6,-5).intersects(rect))
    self.blockSignals(False);self.itemSelectionChanged.emit()
   event.accept();return
  super().mouseMoveEvent(event)
 def mouseReleaseEvent(self,event):
  if self.band_origin is not None:
   self.band_origin=None;self.band_active=False;self.band.hide();event.accept();return
  super().mouseReleaseEvent(event)

class AspectPreview(QStackedWidget):
 def __init__(self,parent=None):
  super().__init__(parent);self.media_width=0;self.media_height=0;self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed);self.setFixedHeight(preview_height(280))
 def set_media_dimensions(self,width,height):
  self.media_width=width;self.media_height=height;self.update_height()
 def update_height(self):
  height=preview_height(self.width(),self.media_width,self.media_height)
  if self.height()!=height:self.setFixedHeight(height)
 def resizeEvent(self,event):
  super().resizeEvent(event);self.update_height()

class PosterLabel(QLabel):
 def __init__(self,parent=None):
  super().__init__(parent);self.poster=QPixmap()
 def set_poster(self,path):
  self.poster=QPixmap(path);self.update_poster()
 def update_poster(self):
  self.setPixmap(self.poster.scaled(self.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation) if not self.poster.isNull() else QPixmap())
 def resizeEvent(self,event):
  super().resizeEvent(event);self.update_poster()

class BackendBridge(QObject):
 event=Signal(object)
 def __init__(self,parent=None):
  super().__init__(parent);self.backend=Backend();self.backend.emit=self.emit_event;self.commands=queue.Queue();self.closed=False
  self.worker=threading.Thread(target=self.work,daemon=True,name='FrameShelf Windows bridge');self.worker.start()
 def emit_event(self,event,**payload):
  if event=='task':
   payload['paused']=bool(payload.get('state')=='running' and self.backend.pipeline and self.backend.pipeline.paused.is_set())
   try:(self.backend.store.root/'native-task-state.json').write_text(json.dumps(dict(pid=os.getpid(),busy=payload.get('state')=='running',paused=payload['paused'],updated=time.time())))
   except OSError:pass
  # A task may finish while the window and its Qt objects are being destroyed.
  # Keep persisting task state, but never send a late signal to a deleted UI.
  if self.closed:return
  try:self.event.emit(dict(event=event,**payload))
  except RuntimeError as error:
   if 'deleted' not in str(error).lower():raise
 def work(self):
  while True:
   item=self.commands.get()
   if item is None or self.closed:return
   try:self.backend.command(item)
   except Exception as error:self.emit_event('error',message=str(error))
 def send(self,item):
  if self.closed:return
  if item.get('op') in ('pause','stop','cancel_search'):
   try:self.backend.command(item)
   except Exception as error:self.emit_event('error',message=str(error))
  else:self.commands.put(item)
 def close(self):
  if self.closed:return
  self.closed=True;self.backend.stopping.set();self.commands.put(None);self.backend.close()

class NavRow(QFrame):
 clicked=Signal(str)
 def __init__(self,name,symbol,key,count=None,parent=None):
  super().__init__(parent);self.key=key;self.symbol=symbol;self.selected=False;self.setObjectName('navRow');self.setProperty('selected',False);self.setFixedHeight(40);self.setCursor(Qt.CursorShape.PointingHandCursor)
  row=QHBoxLayout(self);row.setContentsMargins(10,0,10,0);row.setSpacing(10)
  self.image=QLabel();self.image.setFixedSize(22,22);row.addWidget(self.image);self.title=QLabel(name);row.addWidget(self.title,1)
  self.count=QLabel('' if count is None else str(count));self.count.setObjectName('muted');row.addWidget(self.count);self.set_selected(False)
 def set_selected(self,value):
  if self.selected!=value:self.selected=value;self.setProperty('selected',value);self.style().unpolish(self);self.style().polish(self)
  image=siri_icon(self.symbol,20) if self.symbol=='sparkle' else icon(self.symbol,'#1c74e8',20);self.image.setPixmap(image.pixmap(QSize(20,20),self.devicePixelRatioF()))
 def mouseReleaseEvent(self,event):
  if event.button()==Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):self.clicked.emit(self.key)
  super().mouseReleaseEvent(event)

class FilterPopup(QMenu):
 changed=Signal()
 def __init__(self,parent):
  super().__init__(parent);self.setObjectName('filterPopup');self.controls={};panel=QWidget(self);panel.setMinimumWidth(590);layout=QVBoxLayout(panel);layout.setContentsMargins(18,16,18,16);layout.setSpacing(10)
  top=QHBoxLayout();title=QLabel('筛选素材');title.setObjectName('subheading');top.addWidget(title);top.addStretch();clear=QPushButton('清除筛选');clear.clicked.connect(self.clear_all);top.addWidget(clear);layout.addLayout(top)
  grid=QGridLayout();grid.setHorizontalSpacing(20);grid.setVerticalSpacing(10)
  for index,(name,values) in enumerate(FILTERS.items()):
   label=QLabel(name);label.setObjectName('muted');combo=AnchoredCombo();combo.addItems(values);combo.setMinimumWidth(150);combo.currentIndexChanged.connect(self.changed);self.controls[name]=combo
   column=(index%2)*2;row=index//2;grid.addWidget(label,row,column);grid.addWidget(combo,row,column+1)
  layout.addLayout(grid);note=QLabel('分辨率和颜色以文件中实际读取到的信息为准。');note.setObjectName('muted');layout.addWidget(note)
  action=QWidgetAction(self);action.setDefaultWidget(panel);self.addAction(action)
 def values(self):return {name:combo.currentText() for name,combo in self.controls.items()}
 def clear_all(self):
  for combo in self.controls.values():combo.setCurrentIndex(0)
 def refresh_dynamic(self,assets):
  for name,key in [('格式','format'),('编码','codec'),('拍摄设备','camera')]:
   combo=self.controls[name];old=combo.currentText();values=[FILTERS[name][0]]+sorted({str(a.get(key,'')) for a in assets if a.get(key)})
   combo.blockSignals(True);combo.clear();combo.addItems(values);index=combo.findText(old);combo.setCurrentIndex(max(0,index));combo.blockSignals(False)

class LibraryWindow(QMainWindow):
 def __init__(self):
  super().__init__()
  if os.name=='nt':self.setWindowFlag(Qt.WindowType.FramelessWindowHint,True);self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,True)
  self.setWindowTitle('FrameShelf');self.setMinimumSize(1100,720);self.resize(1440,900)
  self.setWindowIcon(QIcon(str(RESOURCES/'AppIcon.png')))
  self.bridge=BackendBridge(self);self.bridge.event.connect(self.receive)
  self.assets={};self.roots=[];self.models=[];self.model='';self.profile='quick';self.scope='全部素材';self.results=None;self.generation=0;self.search_started=0.;self.search_query='';self.query_debounce=QTimer(self);self.query_debounce.setSingleShot(True);self.query_debounce.timeout.connect(self.dispatch_search)
  self.busy=False;self.paused=False;self.stopping=False;self.kind='';self.preparing=False;self.pending_request=None;self.wave_token=0;self.completed_count=0;self.total_count=0;self.last_count=0;self.last_time=None;self.avg_time=0.;self.active_item=None;self.inspector_visible=True;self.list_mode=False;self.page=0;self.changes=[];self.skipped_signature='';self.initial_check=True;self.downloading=False;self.download_state='idle';self.download_model='';self.download_revision=-1;self.runtime_job=None;self.can_undo=False;self.nav_rows={};self.grid_items={};self.selected_asset_ids=set();self.metadata={};self.skim_key='';self.skim_id=None;self.skim_target=None;self.current_id=None;self.dark=self.is_dark();self._closing=False;self.glass_available=False
  self.build_ui();self.apply_theme();self.bridge.send({'op':'refresh'});self.bridge.send({'op':'models'});self.bridge.send({'op':'check','initial':True})
  self.select_all_shortcut=QShortcut(QKeySequence(QKeySequence.StandardKey.SelectAll),self);self.select_all_shortcut.setContext(Qt.ShortcutContext.WindowShortcut);self.select_all_shortcut.activated.connect(self.select_all)
  self.auto_timer=QTimer(self);self.auto_timer.setInterval(15000);self.auto_timer.timeout.connect(self.automatic_check);self.auto_timer.start()
  self.model_timer=QTimer(self);self.model_timer.setInterval(3500);self.model_timer.timeout.connect(self.poll_download)
  try:QGuiApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
  except (AttributeError,RuntimeError):pass
 def is_dark(self):
  try:return QGuiApplication.styleHints().colorScheme()==Qt.ColorScheme.Dark
  except (AttributeError,RuntimeError):return self.palette().window().color().lightness()<128
 def button(self,text,callback=None,kind='glass',symbol=None):
  b=QPushButton(text);b.setObjectName(kind);b.setCursor(Qt.CursorShape.PointingHandCursor);b.setMinimumHeight(34)
  if symbol:b.setIcon(icon(symbol,'#ffffff' if kind=='aiButton' else ('#e8eaf0' if self.dark else '#29313a'),18));b.setIconSize(QSize(18,18))
  if callback:b.clicked.connect(callback)
  return b
 def toolbutton(self,symbol,tip,callback):
  b=QToolButton();b.setObjectName('glassTool');b.setToolTip(tip);b.setAccessibleName(tip);b.setIcon(icon(symbol,'#e8eaf0' if self.dark else '#29313a',19));b.setIconSize(QSize(19,19));b.setFixedSize(38,34);b.clicked.connect(callback);return b
 def build_ui(self):
  base=QWidget();base.setObjectName('windowRoot');self.setCentralWidget(base);outer=QHBoxLayout(base);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
  self.sidebar=QFrame();self.sidebar.setObjectName('sidebar');self.sidebar.setFixedWidth(208);side=QVBoxLayout(self.sidebar);side.setContentsMargins(12,16,12,12);side.setSpacing(8)
  brand=QHBoxLayout();mark=QLabel();mark.setPixmap(QIcon(str(RESOURCES/'AppIcon.png')).pixmap(32,32));brand.addWidget(mark);label=QLabel('FrameShelf');label.setObjectName('brand');brand.addWidget(label);brand.addStretch();side.addLayout(brand);side.addSpacing(12)
  self.nav_container=QWidget();self.nav_layout=QVBoxLayout(self.nav_container);self.nav_layout.setContentsMargins(0,0,0,0);self.nav_layout.setSpacing(3);side.addWidget(self.nav_container,1)
  bottom=QHBoxLayout();self.roots_count=QLabel('0 个目录 · 本地处理');self.roots_count.setObjectName('muted');bottom.addWidget(self.roots_count,1);self.refresh_button=self.toolbutton('scan','立即同步目录',self.refresh_roots);bottom.addWidget(self.refresh_button);side.addLayout(bottom);outer.addWidget(self.sidebar)
  self.workspace=QWidget();self.workspace.setObjectName('workspace');outer.addWidget(self.workspace,1);body=QHBoxLayout(self.workspace);body.setContentsMargins(0,0,0,0);body.setSpacing(0)
  self.content=QFrame();self.content.setObjectName('content');content=QVBoxLayout(self.content);content.setContentsMargins(0,0,0,0);content.setSpacing(0)
  toolbar=QFrame();toolbar.setObjectName('toolbar');top=QHBoxLayout(toolbar);self.toolbar_layout=top;top.setContentsMargins(18,10,18,10);top.setSpacing(8)
  self.query=QLineEdit();self.query.setObjectName('search');self.query.setClearButtonEnabled(True);self.query.setPlaceholderText('搜索画面、标签或文件名');self.query.addAction(icon('search','#8c919c',17),QLineEdit.ActionPosition.LeadingPosition);self.query.textChanged.connect(self.search_changed);top.addWidget(self.query,1)
  self.precise=self.toolbutton('sparkle','AI 搜索',self.precise_search);self.precise.setObjectName('aiTool');self.precise.setIcon(icon('sparkle','#ffffff',19));top.addWidget(self.precise)
  self.add_folder=self.toolbutton('folder_add','添加目录',self.choose_folder);top.addWidget(self.add_folder)
  self.view_button=self.toolbutton('list','切换到列表',self.toggle_view);top.addWidget(self.view_button)
  self.inspect_button=self.toolbutton('sidebar_right','显示或隐藏素材信息',self.toggle_inspector);top.addWidget(self.inspect_button);content.addWidget(toolbar)
  self.pages=QStackedWidget();self.pages.addWidget(self.make_material_page());self.pages.addWidget(self.make_model_page());self.pages.addWidget(self.make_roots_page());content.addWidget(self.pages,1)
  self.footer=QFrame();self.footer.setObjectName('footer');foot=QHBoxLayout(self.footer);foot.setContentsMargins(18,8,18,8);foot.setSpacing(10);self.message=QLabel('就绪');self.message.setObjectName('muted');foot.addWidget(self.message,1)
  self.progress=TaskProgress(self.is_dark);self.progress.hide();foot.addWidget(self.progress);self.count_task=QLabel();self.count_task.setObjectName('muted');foot.addWidget(self.count_task);self.eta=QLabel();self.eta.setObjectName('muted');foot.addWidget(self.eta)
  self.pause_button=self.button('暂停',self.pause_task);self.pause_button.hide();foot.addWidget(self.pause_button);self.stop_button=self.button('停止',self.stop_task);self.stop_button.hide();foot.addWidget(self.stop_button);content.addWidget(self.footer)
  self.inspect=self.make_inspector();self.split=QSplitter(Qt.Orientation.Horizontal);self.split.setChildrenCollapsible(False);self.split.addWidget(self.content);self.split.addWidget(self.inspect);self.split.setStretchFactor(0,1);self.split.setStretchFactor(1,0);self.split.setSizes([1000,340]);body.addWidget(self.split)
  self.caption_host=QWidget(base);self.caption_host.setObjectName('captionHost');caption=QHBoxLayout(self.caption_host);caption.setContentsMargins(0,0,0,0);caption.setSpacing(0)
  self.caption_min=self.toolbutton('minimize','最小化',self.showMinimized);self.caption_max=self.toolbutton('maximize','最大化或还原',self.toggle_maximized);self.caption_close=self.toolbutton('close','关闭',self.close)
  for button in (self.caption_min,self.caption_max,self.caption_close):button.setObjectName('captionButton');button.setFixedSize(44,34);caption.addWidget(button)
  self.caption_close.setObjectName('captionClose');self.caption_host.setGeometry(max(0,self.width()-140),6,132,34);self.caption_host.raise_()
  self.light=AnalysisLight(self.workspace);self.light.completed.connect(self.wave_finished);self.hover_timer=QTimer(self);self.hover_timer.setSingleShot(True);self.hover_timer.setInterval(55);self.hover_timer.timeout.connect(self.send_hover)
  self.grid_refresh_timer=QTimer(self);self.grid_refresh_timer.setSingleShot(True);self.grid_refresh_timer.setInterval(70);self.grid_refresh_timer.timeout.connect(self.refresh_grid)
  self.rebuild_nav();self.update_actions()
 def make_material_page(self):
  page=QWidget();page.setObjectName('materialPage');layout=QVBoxLayout(page);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
  header=QHBoxLayout();header.setContentsMargins(20,12,20,12);header.setSpacing(10);self.heading=QLabel('全部素材');self.heading.setObjectName('heading');header.addWidget(self.heading);self.result_count=QLabel('0');self.result_count.setObjectName('count');header.addWidget(self.result_count);header.addStretch()
  self.filter_button=self.button('筛选',symbol='settings');self.filter_popup=FilterPopup(self);self.filter_popup.changed.connect(self.filters_changed);self.filter_button.clicked.connect(lambda:self.filter_popup.popup(self.filter_button.mapToGlobal(self.filter_button.rect().bottomLeft())));header.addWidget(self.filter_button)
  self.sort=AnchoredCombo();self.sort.addItems(SORTS);self.sort.setMinimumWidth(115);self.sort.currentIndexChanged.connect(self.refresh_grid);header.addWidget(self.sort)
  self.analyze_button=self.button('AI 分析',self.analyze,'aiButton','sparkle');header.addWidget(self.analyze_button);layout.addLayout(header)
  self.search_stack=QStackedWidget();self.grid=SelectableSkimGrid();self.grid.setObjectName('assetGrid');self.grid.setViewMode(QListView.ViewMode.IconMode);self.grid.setResizeMode(QListView.ResizeMode.Adjust);self.grid.setMovement(QListView.Movement.Static);self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.grid.setGridSize(QSize(240,195));self.grid.setIconSize(QSize(220,124));self.grid.setSpacing(2);self.grid.setItemDelegate(MediaDelegate(self.grid,self.is_dark));self.grid.itemSelectionChanged.connect(self.selection_changed);self.grid.replace_selection.connect(self.clear_off_page_selection);self.grid.itemDoubleClicked.connect(self.open_item);self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu);self.grid.customContextMenuRequested.connect(self.grid_menu);self.grid.skim.connect(self.hover);self.grid.skim_left.connect(self.leave_hover);self.search_stack.addWidget(self.grid)
  wait=QWidget();wv=QVBoxLayout(wait);wv.addStretch();line=QHBoxLayout();line.addStretch();card=QFrame();card.setObjectName('searchCard');card.setMinimumWidth(300);cv=QVBoxLayout(card);cv.setContentsMargins(32,28,32,28);cv.setSpacing(10);cv.addWidget(SearchSpinner(card),0,Qt.AlignmentFlag.AlignHCenter);self.wait_label=QLabel('正在优化搜索结果');self.wait_label.setObjectName('waiting');self.wait_label.setAlignment(Qt.AlignmentFlag.AlignCenter);cv.addWidget(self.wait_label);self.wait_detail=QLabel('正在理解画面描述');self.wait_detail.setObjectName('muted');self.wait_detail.setAlignment(Qt.AlignmentFlag.AlignCenter);cv.addWidget(self.wait_detail);line.addWidget(card);line.addStretch();wv.addLayout(line);wv.addStretch();self.search_stack.addWidget(wait);layout.addWidget(self.search_stack,1)
  self.page_bar=QFrame();pages=QHBoxLayout(self.page_bar);pages.setContentsMargins(16,4,16,6);prev=self.button('上一页',lambda:self.page_change(-1));self.next_page=self.button('下一页',lambda:self.page_change(1));self.page_number=QLabel('');pages.addWidget(prev);pages.addStretch();pages.addWidget(self.page_number);pages.addStretch();pages.addWidget(self.next_page);layout.addWidget(self.page_bar);self.page_bar.hide();return page
 def make_model_page(self):
  page=QWidget();page.setObjectName('modelPage');outer=QVBoxLayout(page);outer.setContentsMargins(24,22,24,24);title=QLabel('本地 AI');title.setObjectName('heading');outer.addWidget(title);subtitle=QLabel('选择模型后才能开始分析。所有推理都在本机完成。');subtitle.setObjectName('muted');outer.addWidget(subtitle)
  cards=QHBoxLayout();cards.setSpacing(16)
  left=QFrame();left.setObjectName('card');lv=QVBoxLayout(left);lv.setContentsMargins(18,18,18,18);label=QLabel('视觉模型');label.setObjectName('subheading');lv.addWidget(label)
  self.model_combo=AnchoredCombo(model_cards=True);self.model_combo.setMinimumHeight(46);self.model_combo.currentIndexChanged.connect(self.model_chosen);self.model_combo.activated.connect(self.model_activated);lv.addWidget(self.model_combo)
  self.model_description=QLabel('展开查看模型用途、内存和安装状态');self.model_description.setObjectName('muted');self.model_description.setWordWrap(True);lv.addWidget(self.model_description)
  row=QHBoxLayout();self.model_action=self.button('下载此模型',self.model_command,'aiButton');row.addWidget(self.model_action);self.model_cancel=self.button('暂停下载',lambda:self.bridge.send({'op':'model','action':'cancel'}));row.addWidget(self.model_cancel);row.addStretch();lv.addLayout(row);self.download_label=QLabel('');self.download_label.setObjectName('muted');self.download_label.setWordWrap(True);lv.addWidget(self.download_label)
  progressrow=QHBoxLayout();self.model_progress=TaskProgress(self.is_dark);self.model_progress.setFixedWidth(240);self.model_progress.hide();progressrow.addWidget(self.model_progress);self.model_progress_text=QLabel('');self.model_progress_text.setObjectName('muted');progressrow.addWidget(self.model_progress_text);progressrow.addStretch();lv.addLayout(progressrow);lv.addStretch();cards.addWidget(left,1)
  right=QFrame();right.setObjectName('card');rv=QVBoxLayout(right);rv.setContentsMargins(18,18,18,18);t=QLabel('分析偏好');t.setObjectName('subheading');rv.addWidget(t);pr=QHBoxLayout();pr.addWidget(QLabel('识别精度'));pr.addStretch();self.profile_combo=AnchoredCombo();self.profile_combo.addItem('快速 · 1 张关键帧','quick');self.profile_combo.addItem('细致 · 3 张关键帧','detail');self.profile_combo.addItem('长视频 · 约 30 秒一帧','timeline30');self.profile_combo.addItem('密集 · 约 3 秒一帧','timeline3');self.profile_combo.currentIndexChanged.connect(self.profile_changed);pr.addWidget(self.profile_combo);rv.addLayout(pr)
  timeline_note=QLabel('长视频按时间抽帧，最多 120 帧；超过上限时自动拉大间隔，分析时间随帧数增加。');timeline_note.setWordWrap(True);timeline_note.setObjectName('muted');rv.addWidget(timeline_note)
  rv.addSpacing(14);st=QLabel('快速语义搜索');st.setObjectName('subheading');rv.addWidget(st);desc=QLabel('内置中文小模型在后台建立画面描述索引，输入完整描述时直接显示语义搜索结果。');desc.setWordWrap(True);desc.setObjectName('muted');rv.addWidget(desc);m=QLabel('智源 BGE-small-zh-v1.5 · F16 · 本机约 48 MB');m.setObjectName('muted');rv.addWidget(m)
  rv.addSpacing(14);rt=QLabel('团队通用参考');rt.setObjectName('subheading');rv.addWidget(rt);rn=QLabel('保存团队常用的产品名称、术语和分类习惯；分析时作为参考，不据此判断人物身份。');rn.setWordWrap(True);rn.setObjectName('muted');rv.addWidget(rn)
  self.reference_edit=QPlainTextEdit();self.reference_edit.setMaximumHeight(110);self.reference_edit.setPlaceholderText('输入团队术语和分类习惯，最多 1200 字');rv.addWidget(self.reference_edit)
  reference_actions=QHBoxLayout();reference_actions.addWidget(self.button('导入资料…',self.import_reference));reference_actions.addWidget(self.button('保存参考',self.save_reference,'aiButton'));reference_actions.addStretch();rv.addLayout(reference_actions)
  self.runtime_label=QLabel('');self.runtime_label.setWordWrap(True);self.runtime_label.setObjectName('muted');rv.addWidget(self.runtime_label);self.runtime_button=self.button('安装本地 AI 运行环境',self.install_runtime,'aiButton');rv.addWidget(self.runtime_button,0,Qt.AlignmentFlag.AlignLeft);rv.addStretch();cards.addWidget(right,1);outer.addLayout(cards);outer.addStretch();return page
 def make_roots_page(self):
  page=QWidget();page.setObjectName('rootsPage');v=QVBoxLayout(page);v.setContentsMargins(24,22,24,24);v.setSpacing(14);title=QLabel('素材目录');title.setObjectName('heading');v.addWidget(title);note=QLabel('支持本机文件夹和已连接的 NAS 共享。断线时保留索引，重新连接后检查变化；网络目录约每 2 分钟检查一次。');note.setObjectName('muted');note.setWordWrap(True);v.addWidget(note)
  from PySide6.QtWidgets import QListWidget
  self.roots_list=QListWidget();self.roots_list.setObjectName('rootsList');v.addWidget(self.roots_list,1);row=QHBoxLayout();row.addWidget(self.button('添加目录',self.choose_folder));row.addWidget(self.button('编辑项目背景',self.edit_project_context));row.addWidget(self.button('移出素材库',self.forget_folder));self.undo_button=self.button('撤销移出',lambda:self.bridge.send({'op':'undo'}));row.addWidget(self.undo_button);row.addStretch();v.addLayout(row);return page
 def make_inspector(self):
  panel=QFrame();panel.setObjectName('inspector');panel.setMinimumWidth(300);panel.setMaximumWidth(460);v=QVBoxLayout(panel);v.setContentsMargins(20,52,20,18);v.setSpacing(12)
  self.inspect_title=QLabel('选择一个素材');self.inspect_title.setObjectName('subheading');self.inspect_title.setWordWrap(True);v.addWidget(self.inspect_title)
  self.preview=AspectPreview();self.image=PosterLabel();self.image.setAlignment(Qt.AlignmentFlag.AlignCenter);self.image.setObjectName('preview');self.video=QVideoWidget();self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio);self.preview.addWidget(self.image);self.preview.addWidget(self.video);v.addWidget(self.preview)
  self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio);self.player.setVideoOutput(self.video);self.player.positionChanged.connect(self.player_position);self.player.durationChanged.connect(self.player_duration);self.player.errorOccurred.connect(self.player_error)
  controls=QHBoxLayout();self.play_button=self.button('播放',self.toggle_play);controls.addWidget(self.play_button);self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(0,1);self.slider.sliderMoved.connect(self.player.setPosition);controls.addWidget(self.slider,1);self.time_label=QLabel('00:00');controls.addWidget(self.time_label);v.addLayout(controls)
  self.tabs=QTabWidget();self.description=QTextBrowser();self.description.setOpenExternalLinks(False);self.tabs.addTab(self.description,'画面')
  tags=QWidget();tv=QVBoxLayout(tags);tv.addWidget(QLabel('自定义标签（逗号分隔）'));self.tag_edit=QLineEdit();tv.addWidget(self.tag_edit);tv.addWidget(QLabel('分类'));self.category_edit=QLineEdit();tv.addWidget(self.category_edit);self.favorite=QCheckBox('收藏');tv.addWidget(self.favorite);self.save_button=self.button('保存标记',self.save_tags);tv.addWidget(self.save_button);tv.addStretch();self.tabs.addTab(tags,'标签')
  self.information=QTextBrowser();self.tabs.addTab(self.information,'文件信息');v.addWidget(self.tabs,1);return panel
 def apply_theme(self,*_):
  self.dark=self.is_dark();self.glass_available=set_backdrop(self,self.dark);glass=os.name=='nt' and self.glass_available
  text='#f4f5f8' if self.dark else '#1c2633';muted='#a8afba' if self.dark else '#667487';line='rgba(180,190,210,45)' if self.dark else 'rgba(55,72,95,32)'
  root='transparent' if glass else ('#20232a' if self.dark else '#e9eef5');sidebar=('rgba(29,34,43,155)' if self.dark else 'rgba(232,239,247,145)') if glass else ('#242a33' if self.dark else '#e7edf4')
  toolbar=('rgba(34,39,48,100)' if self.dark else 'rgba(248,251,255,110)') if glass else ('#252a32' if self.dark else '#f5f8fc')
  content=('rgba(27,30,36,222)' if self.dark else 'rgba(251,252,254,226)') if glass else ('#1c2027' if self.dark else '#fbfcfe')
  surface='#282d36' if self.dark else '#ffffff';card='rgba(54,60,72,180)' if self.dark else 'rgba(255,255,255,180)';control='rgba(88,98,115,95)' if self.dark else 'rgba(255,255,255,150)';selected='rgba(105,135,180,65)' if self.dark else 'rgba(65,112,175,28)'
  self.setStyleSheet(f'''QMainWindow,QWidget#windowRoot,QWidget#workspace,QFrame#content {{background:{root};color:{text};font-family:"Segoe UI Variable","Microsoft YaHei UI","Segoe UI";font-size:13px;}}
QWidget#captionHost {{background:transparent;}} QFrame#sidebar {{background:{sidebar};border:0;}} QFrame#toolbar,QFrame#footer {{background:{toolbar};border:0;}} QWidget#materialPage,QWidget#modelPage,QWidget#rootsPage {{background:{content};}} QFrame#inspector {{background:{content};border:0;border-left:1px solid {line};}} QFrame#card,QFrame#searchCard {{background:{card};border:1px solid {line};border-radius:20px;}}
QLabel#brand {{font-size:16px;font-weight:650;}} QLabel#heading {{font-size:19px;font-weight:650;}} QLabel#subheading {{font-size:15px;font-weight:600;}} QLabel#muted {{color:{muted};font-size:11px;}} QLabel#count {{background:{selected};color:{muted};padding:4px 9px;border-radius:10px;}} QLabel#waiting {{font-size:16px;font-weight:600;color:{text};}}
QFrame#navRow {{border:0;border-radius:9px;background:transparent;}} QFrame#navRow:hover {{background:rgba(120,145,180,32);}} QFrame#navRow[selected="true"] {{background:{selected};border-left:3px solid #1680f8;}} QFrame#navRow[selected="true"] QLabel {{color:{text};}}
QLineEdit#search {{background:{control};color:{text};border:1px solid {line};border-radius:17px;padding:0 12px;min-height:34px;}} QLineEdit,QComboBox {{background:{control};color:{text};border:1px solid {line};border-radius:8px;padding:7px 30px 7px 10px;min-height:20px;}} QComboBox::drop-down {{subcontrol-origin:padding;subcontrol-position:top right;width:28px;border:0;background:transparent;}} QComboBox::down-arrow {{image:none;width:0;height:0;}} QComboBox QAbstractItemView {{background:{surface};color:{text};selection-background-color:{selected};outline:0;border:1px solid {line};padding:4px;}}
QPushButton#glass,QToolButton#glassTool {{background:{control};color:{text};border:1px solid {line};border-radius:16px;padding:4px 12px;}} QToolButton#glassTool {{padding:0;}} QPushButton#glass:hover,QToolButton#glassTool:hover {{background:rgba(116,150,190,65);}} QPushButton#glass:pressed,QToolButton#glassTool:pressed {{background:rgba(116,150,190,95);}} QPushButton#aiButton,QToolButton#aiTool {{color:white;border:0;border-radius:16px;padding:6px 14px;background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #35a5ff,stop:.35 #755dff,stop:.68 #db5ee8,stop:1 #ff8d75);}} QToolButton#aiTool {{padding:0;}} QPushButton:disabled,QToolButton:disabled {{color:{muted};}}
QToolButton#captionButton,QToolButton#captionClose {{background:transparent;border:0;border-radius:6px;padding:0;}} QToolButton#captionButton:hover {{background:rgba(120,140,170,45);}} QToolButton#captionClose:hover {{background:#e84b4b;}}
QListWidget#assetGrid,QListWidget#rootsList {{background:transparent;border:0;outline:0;}} QListWidget#assetGrid::item {{border:0;}} QSplitter::handle {{background:{line};width:1px;}} QLabel#preview {{background:#101114;border-radius:8px;color:#888;}} QTextBrowser {{background:transparent;color:{text};border:0;padding:4px;}} QTabWidget::pane {{background:transparent;border:0;}} QTabBar::tab {{background:transparent;border:0;padding:8px 12px;color:{muted};}} QTabBar::tab:selected {{background:transparent;color:{text};border:0;border-bottom:2px solid #1680f8;}} QMenu#filterPopup {{background:{surface};border:1px solid {line};border-radius:16px;}}
QSlider::groove:horizontal {{height:4px;background:{line};border:0;border-radius:2px;}} QSlider::sub-page:horizontal {{background:#1978e7;border-radius:2px;}} QSlider::handle:horizontal {{background:#1978e7;border:3px solid {surface};width:12px;height:12px;margin:-6px 0;border-radius:9px;}} QScrollBar:vertical {{background:transparent;width:8px;margin:4px 0;}} QScrollBar::handle:vertical {{background:rgba(130,145,165,90);min-height:24px;border-radius:4px;}} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}''')
  ink='#f2f4f8' if self.dark else '#263443'
  for button,name in ((self.add_folder,'folder_add'),(self.view_button,'grid' if self.list_mode else 'list'),(self.inspect_button,'sidebar_right'),(self.refresh_button,'scan'),(self.caption_min,'minimize'),(self.caption_max,'restore' if self.isMaximized() else 'maximize'),(self.caption_close,'close')):button.setIcon(icon(name,ink,19))
  self.precise.setIcon(icon('sparkle','#ffffff',19));self.grid.viewport().update();self.rebuild_nav()
 def showEvent(self,event):
  super().showEvent(event);configure_window(self);QTimer.singleShot(0,self.apply_theme)
 def resizeEvent(self,event):
  super().resizeEvent(event)
  if hasattr(self,'caption_host'):self.caption_host.setGeometry(max(0,self.width()-140),6,132,34);self.caption_host.raise_()
 def nativeEvent(self,event_type,message):
  result=hit_test(self,message)
  if result is not None:return True,result
  return super().nativeEvent(event_type,message)
 def toggle_maximized(self):
  if self.isMaximized():self.showNormal()
  else:self.showMaximized()
  self.caption_max.setIcon(icon('restore' if self.isMaximized() else 'maximize','#f2f4f8' if self.dark else '#263443',19))
 def clear_layout(self,layout):
  while layout.count():
   item=layout.takeAt(0)
   if item.widget():item.widget().deleteLater()
   elif item.layout():self.clear_layout(item.layout())
 def rebuild_nav(self):
  self.clear_layout(self.nav_layout);self.nav_rows={}
  def section(title):
   label=QLabel(title);label.setObjectName('muted');self.nav_layout.addSpacing(7);self.nav_layout.addWidget(label)
  def add(name,symbol,key,count=None):
   row=NavRow(name,symbol,key,count);row.clicked.connect(self.change_scope);row.set_selected(key==self.scope);self.nav_rows[key]=row;self.nav_layout.addWidget(row)
  section('素材库')
  values=list(self.assets.values());counts={'全部素材':len(values),'收藏夹':sum(bool(a.get('favorite')) for a in values),'待 AI 分析':sum(a.get('aiStatus') not in ('ready','error') and a.get('status')!='error' for a in values),'分析失败':sum(a.get('aiStatus')=='error' or a.get('status')=='error' for a in values)}
  for name,symbol in NAV:add(name,symbol,name,counts[name])
  if self.roots:
   section('文件夹')
   for root in self.roots:add(Path(root['path']).name or root['path'],'network' if root.get('network_kind') else 'folder','folder:'+root['path'])
  categories=sorted({a.get('category','') for a in values if a.get('category')})
  if categories:
   section('分类')
   for category in categories:add(category,'settings','category:'+category)
  section('管理')
  for name,symbol in MANAGE:add(name,symbol,name,len(self.roots) if name=='素材目录' else None)
  self.nav_layout.addStretch();self.roots_count.setText(f'{len(self.roots)} 个目录 · 本地处理')
 def change_scope(self,scope):
  if scope!=self.scope:self.stop_preview();self.selected_asset_ids.clear();self.grid.clearSelection();self.current_id=None
  self.scope=scope;self.page=0;self.leave_hover()
  for key,row in self.nav_rows.items():row.set_selected(key==scope)
  self.pages.setCurrentIndex(1 if scope=='本地 AI' else 2 if scope=='素材目录' else 0);self.sync_inspector();self.refresh_grid()
 def selected_ids(self):return set(self.selected_asset_ids)
 def clear_off_page_selection(self):self.selected_asset_ids.intersection_update(self.grid_items.keys())
 def select_all(self):
  focus=QApplication.focusWidget()
  if isinstance(focus,(QLineEdit,QTextEdit,QPlainTextEdit)):focus.selectAll();return
  if self.scope in ('本地 AI','素材目录') or self.search_stack.currentWidget() is not self.grid:return
  self.selected_asset_ids={a['id'] for a in self.filtered()};self.grid.blockSignals(True);self.grid.selectAll();self.grid.blockSignals(False);self.selection_changed()
 def filtered(self):return select_rows(list(self.assets.values()),self.scope,self.filter_popup.values(),self.results,self.sort.currentText())
 def enrich(self,a):
  row=dict(a);row['ai_tags']=json.dumps(a.get('aiTags',[]),ensure_ascii=False);row['user_tags']=json.dumps(a.get('userTags',[]),ensure_ascii=False);row['ai_status']=a.get('aiStatus','pending');row['meta']=json.dumps({'ffprobe':{'format':{'duration':a.get('duration',0)}}});return row
 def refresh_grid(self,*_):
  if not hasattr(self,'grid') or self.scope in ('本地 AI','素材目录'):return
  scroll=self.grid.verticalScrollBar().value();rows=self.filtered();self.selected_asset_ids.intersection_update(a['id'] for a in rows);selected=self.selected_ids()
  if self.current_id is not None and self.current_id not in selected:self.current_id=None;self.stop_preview()
  self.page=max(0,min(self.page,max(0,(len(rows)-1)//200)));shown=rows[self.page*200:(self.page+1)*200];self.grid.blockSignals(True);self.grid.clear();self.grid_items={}
  for a in shown:
   row=self.enrich(a);item=QListWidgetItem(QIcon(a.get('thumb','')) if a.get('thumb') else QIcon(),a.get('name',''));item.setData(Qt.ItemDataRole.UserRole,row);item.setToolTip(a.get('name',''));self.grid.addItem(item);self.grid_items[a['id']]=item
   if a['id'] in selected:item.setSelected(True)
  self.grid.blockSignals(False);self.grid.verticalScrollBar().setValue(scroll);title=Path(self.scope[7:]).name if self.scope.startswith('folder:') else self.scope[9:] if self.scope.startswith('category:') else self.scope;self.heading.setText(title);self.result_count.setText(str(len(rows)));self.page_bar.setVisible(len(rows)>200);self.page_number.setText(f'{self.page+1} / {(len(rows)+199)//200}' if rows else '');self.next_page.setEnabled((self.page+1)*200<len(rows));self.update_actions()
 def page_change(self,direction):self.page=max(0,self.page+direction);self.refresh_grid()
 def filters_changed(self):self.page=0;self.refresh_grid()
 def update_actions(self):
  if not hasattr(self,'analyze_button'):return
  ids=self.selected_ids();eligible=[a for a in self.filtered() if pending(a) and (not ids or a['id'] in ids)]
  self.analyze_button.setVisible(not bool(self.query.text()) and bool(eligible));self.analyze_button.setText(('分析待处理 ' if ids else 'AI 分析 ')+str(len(eligible))+' 项');self.analyze_button.setEnabled(not self.busy and not self.preparing)
  self.precise.setEnabled(bool(self.query.text()) and not self.busy and not self.preparing);self.add_folder.setEnabled(not self.stopping and not self.preparing);self.refresh_button.setEnabled(bool(self.roots) and not self.busy and not self.preparing);self.save_button.setEnabled(self.current_id is not None and not self.busy)
 def apply_asset_deltas(self,updates):
  rebuild=False
  for a in updates:
   previous=self.assets.get(a['id']);self.assets[a['id']]=a;item=self.grid_items.get(a['id'])
   if previous is None:rebuild=True
   if item:
    item.setData(Qt.ItemDataRole.UserRole,self.enrich(a))
    if not previous or previous.get('thumb')!=a.get('thumb'):item.setIcon(QIcon(a.get('thumb','')) if a.get('thumb') else QIcon())
   if self.scope in ('待 AI 分析','分析失败') or self.filter_popup.values()['分析']!='全部分析状态':rebuild=True
  self.rebuild_nav();self.filter_popup.refresh_dynamic(list(self.assets.values()))
  if rebuild:
   if not self.grid_refresh_timer.isActive():self.grid_refresh_timer.start()
  else:self.grid.viewport().update();self.result_count.setText(str(len(self.filtered())));self.update_actions()
 def selection_changed(self):
  self.selected_asset_ids=merge_page_selection(self.selected_asset_ids,self.grid_items.keys(),(item.data(Qt.ItemDataRole.UserRole)['id'] for item in self.grid.selectedItems() if item.data(Qt.ItemDataRole.UserRole)));ids=self.selected_ids();old=self.current_id;self.current_id=next(iter(ids)) if len(ids)==1 else None
  self.update_actions()
  if self.current_id!=old:
   if self.current_id is not None:self.display_current()
   else:self.stop_preview()
 def open_item(self,item):
  a=item.data(Qt.ItemDataRole.UserRole)
  if not a:return
  self.selected_asset_ids.clear();self.grid.clearSelection();item.setSelected(True);self.grid.setCurrentItem(item);self.current_id=a['id'];self.inspector_visible=True;self.sync_inspector();self.display_current()
 def display_current(self):
  a=self.assets.get(self.current_id)
  if not a:return
  self.stop_preview();self.preview.set_media_dimensions(a.get('width',0),a.get('height',0));self.image.set_poster(a.get('thumb',''));self.inspect_title.setText(a.get('name',''));self.description.setPlainText(a.get('description','') or '素材尚未进行 AI 分析。');self.tag_edit.setText(', '.join(a.get('userTags',[])));self.category_edit.setText(a.get('category',''));self.favorite.setChecked(bool(a.get('favorite')));self.information.setPlainText('正在读取文件信息…');self.bridge.send({'op':'metadata','id':a['id']});self.play_button.setEnabled(a.get('kind')=='video');self.player.setSource(QUrl.fromLocalFile(a['path']) if a.get('kind')=='video' else QUrl())
 def stop_preview(self):
  self.player.stop();self.play_button.setText('播放');self.preview.setCurrentWidget(self.image)
 def save_tags(self):
  if self.current_id is None:return
  tags=[x.strip() for x in self.tag_edit.text().replace('，',',').split(',') if x.strip()];self.bridge.send({'op':'save','id':self.current_id,'tags':tags,'category':self.category_edit.text().strip(),'favorite':self.favorite.isChecked()})
 def toggle_play(self):
  if self.current_id is None:return
  if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:self.player.pause();self.play_button.setText('播放')
  else:self.preview.setCurrentWidget(self.video);self.player.play();self.play_button.setText('暂停')
 def player_position(self,value):
  if not self.slider.isSliderDown():self.slider.setValue(value)
  self.time_label.setText(f'{int(value/1000)//60:02}:{int(value/1000)%60:02}')
 def player_duration(self,value):self.slider.setRange(0,max(1,value))
 def player_error(self,*_):
  if self.player.error()!=QMediaPlayer.Error.NoError:self.preview.setCurrentWidget(self.image);self.message.setText('无法使用内置播放器打开；可在文件管理器中打开原文件')
 def sync_inspector(self):
  material=self.scope not in ('本地 AI','素材目录');visible=self.inspector_visible and material
  if not visible:self.stop_preview()
  self.view_button.setVisible(material);self.inspect_button.setVisible(material);self.inspect.setVisible(visible);self.toolbar_layout.setContentsMargins(18,10,18 if visible else 160,10)
 def toggle_inspector(self):self.inspector_visible=not self.inspector_visible;self.sync_inspector()
 def toggle_view(self):
  self.list_mode=not self.list_mode;self.grid.setViewMode(QListView.ViewMode.ListMode if self.list_mode else QListView.ViewMode.IconMode);self.grid.setGridSize(QSize(0,78) if self.list_mode else QSize(240,195));self.grid.setIconSize(QSize(100,64) if self.list_mode else QSize(220,124));self.view_button.setIcon(icon('grid' if self.list_mode else 'list','#e8eaf0' if self.dark else '#29313a',19));self.refresh_grid()
 def grid_menu(self,point):
  item=self.grid.itemAt(point)
  if not item:return
  a=item.data(Qt.ItemDataRole.UserRole);menu=QMenu(self);an=menu.addAction('分析此素材' if pending(a) else '重新分析此素材');an.setEnabled(not self.busy and not self.preparing);an.triggered.connect(lambda:self.analyze_one(a,not pending(a)));reveal=menu.addAction('在文件管理器中显示');reveal.triggered.connect(lambda:os.startfile(str(Path(a['path']).parent)));menu.exec(self.grid.viewport().mapToGlobal(point))
 def hover(self,row,ratio):
  if row.get('kind')!='video':return
  if self.skim_id!=row['id']:self.skim_id=row['id'];self.skim_key=uuid.uuid4().hex
  self.skim_target=(row['id'],row.get('duration',0)*ratio,self.skim_key)
  if not self.hover_timer.isActive():self.hover_timer.start()
 def send_hover(self):
  if self.skim_target:
   ident,seconds,key=self.skim_target;self.bridge.send({'op':'skim','id':ident,'seconds':seconds,'key':key})
 def leave_hover(self):self.hover_timer.stop();self.skim_id=None;self.skim_target=None;self.skim_key='';self.bridge.send({'op':'release'})
 def search_changed(self,value):
  self.generation+=1;self.query_debounce.stop();self.page=0
  if self.preparing and self.pending_request and self.pending_request.get('op')=='precise':self.cancel_preparation()
  if self.busy and self.kind=='precise':self.bridge.send({'op':'stop'})
  if not value:
   self.results=None;self.search_query='';self.search_stack.setCurrentWidget(self.grid);self.bridge.send({'op':'cancel_search'});self.sort.setCurrentText('名称');self.refresh_grid();return
  if self.scope in ('本地 AI','素材目录'):self.change_scope('全部素材')
  self.results=[];self.search_started=time.monotonic();self.search_query=value;self.wait_label.setText('正在优化搜索结果');self.wait_detail.setText('正在理解画面描述');self.search_stack.setCurrentIndex(1);self.sort.setCurrentText('相关程度');self.query_debounce.start(160);self.update_actions()
 def dispatch_search(self):self.bridge.send({'op':'search','query':self.search_query,'generation':self.generation})
 def reveal_search(self,generation,query,ids,mode):
  if generation!=self.generation or query!=self.query.text():return
  self.results=ids;self.message.setText(mode);self.page=0;self.refresh_grid();self.search_stack.setCurrentWidget(self.grid)
  fade=QGraphicsOpacityEffect(self.grid);self.grid.setGraphicsEffect(fade);self.fade=QPropertyAnimation(fade,b'opacity',self);self.fade.setDuration(360);self.fade.setStartValue(0.);self.fade.setEndValue(1.);self.fade.setEasingCurve(QEasingCurve.Type.OutCubic);self.fade.finished.connect(lambda:self.grid.setGraphicsEffect(None));self.fade.start()
 def precise_search(self):
  q=self.query.text().strip()
  if not q:return
  if not self.model:return self.ask_model()
  self.generation+=1;self.query_debounce.stop();self.bridge.send({'op':'cancel_search'});self.results=[];self.search_started=time.monotonic();self.search_query=q;self.search_stack.setCurrentIndex(1);self.wait_detail.setText('正在深入比较画面描述');self.prepare_ai({'op':'precise','query':q,'generation':self.generation})
 def ask_model(self):QMessageBox.information(self,'请选择视觉模型','请先在“本地 AI”中选择已安装的视觉模型。');self.change_scope('本地 AI')
 def analyze(self):
  if not self.model:return self.ask_model()
  ids=self.selected_ids();paths=[a['path'] for a in self.filtered() if pending(a) and (not ids or a['id'] in ids)]
  if paths:self.prepare_ai({'op':'analyze','paths':paths})
 def analyze_one(self,a,force=False):
  if not self.model:return self.ask_model()
  self.prepare_ai({'op':'analyze','paths':[a['path']],'force':force})
 def prepare_ai(self,request):
  if self.busy or self.preparing:return
  self.preparing=True;self.pending_request=request;self.wave_token+=1;token=self.wave_token;self.message.setText('正在准备 AI 搜索' if request['op']=='precise' else '正在准备 AI 分析');self.stop_button.show();self.light.begin();self.update_actions();QTimer.singleShot(2500,lambda:self.wave_timeout(token))
 def wave_timeout(self,token):
  if self.preparing and token==self.wave_token:self.wave_finished()
 def wave_finished(self):
  if self.preparing and self.pending_request:QTimer.singleShot(250,self.launch_ai)
 def launch_ai(self):
  if not self.preparing or not self.pending_request:return
  request=self.pending_request;self.pending_request=None;self.preparing=False;self.bridge.send(request);self.update_actions()
 def cancel_preparation(self):self.preparing=False;self.pending_request=None;self.wave_token+=1;self.light.finish();self.stop_button.hide();self.update_actions()
 def pause_task(self):self.paused=not self.paused;self.pause_button.setText('继续' if self.paused else '暂停');self.progress.setPaused(self.paused);self.light.set_paused(self.paused);self.bridge.send({'op':'pause','paused':self.paused})
 def stop_task(self):
  if self.preparing:self.cancel_preparation();self.message.setText('已停止');return
  self.stopping=True;self.light.finish();self.bridge.send({'op':'stop'});self.message.setText('正在停止，已完成的结果会保留')
 def choose_folder(self):
  folder=QFileDialog.getExistingDirectory(self,'选择要管理的素材文件夹')
  if folder:
   context=self.project_context_dialog(folder)
   if context is not None:self.change_scope('全部素材');self.query.clear();self.bridge.send({'op':'addFolders','paths':[folder],'context':context})
 def edit_project_context(self):
  item=self.roots_list.currentItem()
  if not item:return QMessageBox.information(self,'选择素材目录','请先选中要编辑的目录。')
  if self.busy:return QMessageBox.information(self,'任务进行中','请先停止任务，再修改项目背景。')
  folder=item.data(Qt.ItemDataRole.UserRole);root=next((r for r in self.roots if r['path']==folder),{})
  try:initial=json.loads(root.get('project_context') or '{}')
  except (ValueError,TypeError):initial={}
  context=self.project_context_dialog(folder,initial)
  if context is not None:self.bridge.send({'op':'saveContext','path':folder,'context':context})
 def project_context_dialog(self,folder,initial=None):
  editing=initial is not None;initial=initial or {};dialog=QDialog(self);dialog.setWindowTitle('编辑素材背景' if editing else '为这批素材补充背景');dialog.resize(610,560)
  outer=QVBoxLayout(dialog);outer.setContentsMargins(24,24,24,24);outer.setSpacing(10)
  title=QLabel('为这批素材补充背景');title.setObjectName('heading');outer.addWidget(title)
  note=QLabel('让 AI 了解项目和拍摄目的，也方便以后按项目搜索。背景只保存在本机。');note.setWordWrap(True);note.setObjectName('muted');outer.addWidget(note)
  name=QLabel(Path(folder).name or folder);name.setObjectName('muted');outer.addWidget(name)
  fields={}
  for key,label,placeholder in [('project','项目名称 *','例如：手机横竖屏对比测评'),('uploader','整理人','例如：小乔（不代表画面中出镜）'),('location','拍摄地点','例如：工作室、展会'),('focus','分类重点','例如：区分横屏、竖屏和不同产品界面')]:
   row=QHBoxLayout();label_widget=QLabel(label);label_widget.setFixedWidth(80);row.addWidget(label_widget);entry=QLineEdit(initial.get(key,''));entry.setPlaceholderText(placeholder);row.addWidget(entry,1);fields[key]=entry;outer.addLayout(row)
  row=QHBoxLayout();row.addWidget(QLabel('本批素材背景 *'));row.addStretch();load=QPushButton('导入脚本或说明…');row.addWidget(load);outer.addLayout(row)
  background=QPlainTextEdit();background.setPlainText(initial.get('background',''));background.setPlaceholderText('描述这批素材的内容、拍摄目的或产品信息，也可以导入 TXT / Markdown 脚本。');outer.addWidget(background,1)
  hint=QLabel('* 必填，背景最多 4000 字。AI 将背景作为参考，不能据此猜测画面中人物的身份。');hint.setObjectName('muted');hint.setWordWrap(True);outer.addWidget(hint)
  def read_script():
   filename,_=QFileDialog.getOpenFileName(dialog,'选择脚本或说明','','文本或 Markdown (*.txt *.md *.markdown)')
   if not filename:return
   try:
    content=Path(filename).read_text(encoding='utf-8');background.setPlainText(content[:4000]);hint.setText('已导入，可继续修改。' if len(content)<=4000 else '资料较长，已导入前 4000 个字符。')
   except (OSError,UnicodeError):QMessageBox.warning(dialog,'无法读取','请使用 UTF-8 编码的 TXT 或 Markdown。')
  load.clicked.connect(read_script)
  actions=QHBoxLayout();actions.addStretch();cancel=QPushButton('取消');save=QPushButton('保存背景' if editing else '添加素材');save.setObjectName('aiButton');cancel.clicked.connect(dialog.reject)
  def accept():
   if not fields['project'].text().strip() or not background.toPlainText().strip():return QMessageBox.information(dialog,'请补充背景','请填写项目名称和本批素材背景。')
   if len(background.toPlainText())>4000:return QMessageBox.information(dialog,'背景内容过长','请将背景精简至 4000 字以内。')
   dialog.accept()
  save.clicked.connect(accept);actions.addWidget(cancel);actions.addWidget(save);outer.addLayout(actions)
  if dialog.exec()!=QDialog.DialogCode.Accepted:return None
  return {**{key:value.text() for key,value in fields.items()},'background':background.toPlainText()}
 def save_reference(self):
  value=self.reference_edit.toPlainText()
  if len(value)>1200:return QMessageBox.information(self,'资料过长','请将团队通用参考精简至 1200 字以内。')
  self.bridge.send({'op':'saveReference','value':value});self.message.setText('团队参考资料已保存，将用于后续分析')
 def import_reference(self):
  filename,_=QFileDialog.getOpenFileName(self,'选择团队参考资料','','文本或 Markdown (*.txt *.md *.markdown)')
  if not filename:return
  try:
   value=Path(filename).read_text(encoding='utf-8');self.reference_edit.setPlainText(value[:1200])
   if len(value)>1200:QMessageBox.information(self,'资料已截取','资料较长，已导入前 1200 个字符，请检查后保存。')
  except (OSError,UnicodeError):QMessageBox.warning(self,'无法读取','请使用 UTF-8 编码的 TXT 或 Markdown。')
 def refresh_roots(self):self.bridge.send({'op':'scan'})
 def forget_folder(self):
  item=self.roots_list.currentItem()
  if item:self.bridge.send({'op':'forget','path':item.data(Qt.ItemDataRole.UserRole)})
 def automatic_check(self):
  if not self.busy and not self.preparing:self.bridge.send({'op':'check'})
 def poll_download(self):
  if self.downloading:self.bridge.send({'op':'models'})
  else:self.model_timer.stop()
 def profile_changed(self):
  value=self.profile_combo.currentData()
  if value:self.profile=value;self.bridge.send({'op':'profile','value':value})
 def model_chosen(self,index):
  if index<0:return
  card=self.model_combo.itemData(index)
  if not card:self.model_description.setText('展开查看模型用途、内存和安装状态');self.model_action.hide();return
  self.model_description.setText(f"{card.get('use','')}\n建议内存 {card.get('minimum_ram_gb',0)} GB 起 · {card.get('size',0)/1e9:.1f} GB · "+('已安装' if card.get('installed') else '待下载'))
  self.model_action.setText('使用此模型' if card.get('installed') else ('继续下载' if self.download_state=='paused' and self.download_model==card.get('id') else '下载此模型'));self.model_action.setVisible(not (card.get('installed') and card.get('tag')==self.model));self.model_action.setEnabled(not self.downloading)
 def model_activated(self,index):
  card=self.model_combo.itemData(index)
  if card and card.get('installed') and card.get('tag')!=self.model:self.bridge.send({'op':'model','action':'select','id':card['id']})
  elif card and not card.get('installed') and self.model:self.bridge.send({'op':'model','action':'clear'})
 def model_command(self):
  card=self.model_combo.currentData()
  if card:self.bridge.send({'op':'model','action':'select' if card.get('installed') else 'download','id':card['id']})
 def update_download(self,status):
  revision=int(status.get('revision',0))
  if revision<self.download_revision:return
  self.download_revision=revision;previous=self.download_state;self.download_state=status.get('state','idle');self.download_model=status.get('model_id','');self.downloading=self.download_state in ('downloading','verifying','installing');self.download_label.setText(status.get('message',''));self.model_cancel.setVisible(self.download_state in ('downloading','verifying'));self.model_cancel.setEnabled(not status.get('cancel_requested',False))
  if self.download_state=='downloading':done,total=int(status.get('completed',0)),int(status.get('total',0))
  elif self.download_state=='verifying':done,total=int(status.get('phase_completed',0)),int(status.get('phase_total',0))
  else:done,total=0,0
  self.model_progress.setVisible(self.downloading);self.model_progress.setRange(0,(1000 if total else 0) if self.downloading else 1);self.model_progress.setValue(min(1000,int(1000*done/total)) if total else 0)
  if total:
   detail=f'{100*done/total:.0f}% · {done/1e9:.2f} / {total/1e9:.2f} GB';speed=float(status.get('speed_mbps',0))
   if self.download_state=='downloading' and speed>0:detail+=f' · {speed:.1f} MB/s'
   self.model_progress_text.setText(detail)
  else:self.model_progress_text.setText('正在注册模型…' if self.download_state=='installing' else '')
  if hasattr(self,'model_combo'):self.model_chosen(self.model_combo.currentIndex())
  if self.download_state=='ready' and previous!='ready':self.bridge.send({'op':'models'})
 def install_runtime(self):
  if self.runtime_job and self.runtime_job.isRunning():return
  if tool('ollama'):
   self.runtime_label.setText('正在启动本地 AI 运行环境…');self.bridge.send({'op':'models'});return
  if QMessageBox.question(self,'安装本地 AI 运行环境',f'需要下载约 {RUNTIME_SIZE/1e9:.1f} GB 的 {RUNTIME_ARCH.upper()} 运行环境，并校验官方 SHA-256。是否继续？')!=QMessageBox.StandardButton.Yes:return
  self.runtime_button.setEnabled(False);self.runtime_job=RuntimeDownload(self);self.runtime_job.progress.connect(lambda done,total:self.runtime_label.setText(f'正在下载运行环境 {done/1e6:.0f} / {total/1e6:.0f} MB'));self.runtime_job.message.connect(self.runtime_label.setText);self.runtime_job.completed.connect(self.runtime_done);self.runtime_job.start()
 def runtime_done(self,ok,message):
  self.runtime_button.setEnabled(True);self.runtime_label.setText(message)
  if ok:self.runtime_button.hide();self.bridge.send({'op':'models'})
 def receive(self,event):
  name=event.get('event')
  if name=='snapshot':
   self.assets={a['id']:a for a in event.get('assets',[])};self.roots=event.get('roots',[]);self.model=event.get('model','');self.profile=event.get('profile','quick');self.can_undo=event.get('canUndo',False);catalog=event.get('catalog',{});self.models=catalog.get('models',self.models);self.update_download(event.get('download',{}))
   if not self.reference_edit.hasFocus():self.reference_edit.setPlainText(event.get('reference',''))
   ready=bool(catalog.get('runtime_ready',False));available=bool(runtime_executable(default_data()/'runtime')) or bool(tool('ollama'));self.runtime_button.setVisible(not ready);self.runtime_button.setText('重试启动' if available else '安装本地 AI 运行环境');self.runtime_label.setText('本地 AI 运行环境已就绪' if ready else ('本地 AI 运行环境尚未启动。' if available else '需要先安装本地 AI 运行环境。'))
   self.model_combo.blockSignals(True);old=self.model_combo.currentData();oldid=old.get('id') if old else None;self.model_combo.clear();self.model_combo.addItem('点击选择本地模型',None)
   for card in self.models:self.model_combo.addItem(('推荐 · ' if card.get('recommended') else '')+card['name']+(' · 已安装' if card.get('installed') else ' · 待下载'),card)
   selected=next((i for i in range(1,self.model_combo.count()) if self.model_combo.itemData(i).get('id')==oldid),next((i for i in range(1,self.model_combo.count()) if self.model_combo.itemData(i).get('tag')==self.model),0));self.model_combo.setCurrentIndex(selected);self.model_combo.blockSignals(False);self.model_chosen(selected)
   self.profile_combo.blockSignals(True);self.profile_combo.setCurrentIndex(max(0,self.profile_combo.findData(self.profile)));self.profile_combo.blockSignals(False)
   self.roots_list.clear()
   for root in self.roots:
    item=QListWidgetItem((Path(root['path']).name or root['path'])+'\n'+root['path']+'\n'+('NAS · ' if root.get('network_kind') else '')+root.get('message',''));item.setData(Qt.ItemDataRole.UserRole,root['path']);item.setSizeHint(QSize(300,68));self.roots_list.addItem(item)
   self.undo_button.setVisible(self.can_undo);self.filter_popup.refresh_dynamic(list(self.assets.values()));self.rebuild_nav();self.refresh_grid()
   if self.query.text() and self.kind!='precise' and not self.busy:self.search_changed(self.query.text())
  elif name=='model_status':self.update_download(event.get('status',{}))
  elif name=='assets_delta':self.apply_asset_deltas(event.get('assets',[]))
  elif name=='roots':self.roots=event.get('roots',[]);self.rebuild_nav()
  elif name=='metadata' and event.get('id')==self.current_id:
   groups=event.get('groups',[]);parts=[]
   for group in groups:
    parts.append('<h3>'+html.escape(group.get('name',''))+'</h3>')
    for row in group.get('rows',[]):parts.append('<p><b>'+html.escape(row.get('name',''))+'：</b> '+html.escape(row.get('value',''))+'</p>')
   self.information.setHtml(''.join(parts))
  elif name=='search_progress' and event.get('generation')==self.generation:
   done,total=event.get('done',0),event.get('total',0)
   if done<total:self.wait_detail.setText(f'正在准备画面索引 {done} / {total}')
  elif name=='search' and event.get('generation')==self.generation and event.get('query')==self.query.text():
   delay=max(0,int((.85-(time.monotonic()-self.search_started))*1000));g=self.generation;q=self.query.text();ids=event.get('ids',[]);mode=event.get('mode','');QTimer.singleShot(delay,lambda:self.reveal_search(g,q,ids,mode))
  elif name=='task':self.update_task(event)
  elif name=='asset':self.active_item=event.get('id') if event.get('phase')=='started' else None
  elif name=='changes':
   changes=event.get('changes',[]);sig=event.get('signature','')
   if event.get('initial'):
    self.skipped_signature=sig
    if changes:
     summary='\n'.join(f"{Path(c['root']).name}：新增 {c['added']}，变化 {c['changed']}，移除 {c['removed']}" for c in changes)
     if QMessageBox.question(self,'发现待扫描的素材',summary+'\n\n现在扫描变化？')==QMessageBox.StandardButton.Yes:self.bridge.send({'op':'scan','roots':[c['root'] for c in changes]})
   elif changes and sig!=self.skipped_signature and not self.busy:self.skipped_signature=sig;self.bridge.send({'op':'scan','roots':[c['root'] for c in changes]})
  elif name=='frame' and event.get('id')==self.skim_id and event.get('key')==self.skim_key:
   try:pix=QPixmap();pix.loadFromData(base64.b64decode(event['jpeg']));self.grid.skim_pixmap=pix;self.grid.viewport().update()
   except (ValueError,KeyError):pass
  elif name=='log':self.message.setText(event.get('message',''))
  elif name=='error':self.light.finish();self.message.setText(event.get('message',''));QMessageBox.warning(self,'FrameShelf',event.get('message',''))
 def update_task(self,event):
  state=event.get('state','');was=self.busy;self.busy=state=='running';self.kind=event.get('kind','');self.completed_count=int(event.get('completed',0));self.total_count=int(event.get('total',0));self.message.setText(event.get('message',''))
  if self.busy and not was:self.last_count=0;self.last_time=None;self.avg_time=0;self.paused=False;self.progress.setPaused(False);self.stopping=False
  if self.busy and not self.paused and self.completed_count>self.last_count:
   now=time.monotonic()
   if self.last_time is not None:
    step=(now-self.last_time)/(self.completed_count-self.last_count);self.avg_time=step if not self.avg_time else .7*self.avg_time+.3*step
   self.last_time=now;self.last_count=self.completed_count
  self.progress.setVisible(self.busy);self.pause_button.setVisible(self.busy);self.stop_button.setVisible(self.busy or self.preparing)
  if self.busy:
   self.progress.setRange(0,self.total_count if self.total_count else 0);self.progress.setValue(self.completed_count);self.count_task.setText(f'{self.completed_count} / {self.total_count}' if self.total_count else '')
   remaining=self.avg_time*max(0,self.total_count-self.completed_count);self.eta.setText('' if self.kind=='precise' else ('已暂停' if self.paused else ('约 '+str(max(1,int((remaining+59)//60)))+' 分钟' if remaining>=60 else '约 '+str(max(1,int(remaining)))+' 秒' if remaining>0 else '正在估算')))
  else:self.progress.hide();self.count_task.clear();self.eta.clear();self.paused=False;self.stopping=False;self.light.finish()
  if state=='error':QMessageBox.warning(self,'FrameShelf',event.get('message',''))
  self.update_actions()
 def closeEvent(self,event):
  if not self._closing and (self.busy or self.preparing or self.downloading) and QMessageBox.question(self,'停止任务并退出？','已完成的结果会保留。')!=QMessageBox.StandardButton.Yes:event.ignore();return
  self._closing=True;self.stop_preview()
  self.auto_timer.stop();self.model_timer.stop();self.hover_timer.stop();self.light.finish()
  if self.runtime_job and self.runtime_job.isRunning():
   self.runtime_job.cancel();self.runtime_label.setText('正在结束运行环境下载…');self.runtime_job.finished.connect(self.close);event.ignore();return
  self.bridge.close();super().closeEvent(event)

def main():
 from .windows_personal import PersonalLibraryWindow
 app=QApplication(sys.argv);app.setStyle('Fusion');app.setApplicationName('FrameShelf 个人版');app.setOrganizationName('FrameShelf Personal');app.setWindowIcon(QIcon(str(RESOURCES/'AppIcon.png')));window=PersonalLibraryWindow();window.show();sys.exit(app.exec())
