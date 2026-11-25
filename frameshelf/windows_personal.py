"""Personal Windows shell over the shared, isolated local library backend."""
import html,json,os,uuid
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QUrl
from PySide6.QtGui import QDesktopServices,QPixmap
from PySide6.QtWidgets import (QApplication,QCheckBox,QComboBox,QDialog,QFileDialog,QHBoxLayout,QInputDialog,QLabel,QLineEdit,QListWidget,QListWidgetItem,QMenu,QMessageBox,QPlainTextEdit,QPushButton,QScrollArea,QSpinBox,QTextBrowser,QVBoxLayout,QWidget)
from .windows_desktop import LibraryWindow,NavRow
from .project_context import products
from .core import default_data

PROFILES=[('快速整理 · 每 3 秒一帧','timeline3'),('细致查找 · 每 1 秒一帧','timeline1'),('简要 · 1 张关键帧','quick'),('简要 · 3 张关键帧','detail'),('每 0.5 秒一帧','timeline05'),('每 30 秒一帧','timeline30')]
def eligible(a,audio=False):return a.get('aiStatus') not in ('ready','queued','analyzing','waiting') or (audio and a.get('kind')=='video' and a.get('audioStatus') not in ('ready','none','queued','analyzing','waiting'))
def length(value):
 n=max(0,int(value or 0));return f'{n//3600:d}:{n%3600//60:02d}:{n%60:02d}' if n>=3600 else f'{n//60:02d}:{n%60:02d}'
def amount(value):return f'{value/1024**3:.2f} GB' if value>=1024**3 else f'{value/1024**2:.1f} MB'

class PersonalLibraryWindow(LibraryWindow):
 def __init__(self):
  self.match_times={};self.metadata_event={};self.expanded_notes=False;self.reference_people=[];self.reference_products=[];self.playback_ticket='';self.playback_pending=None;self.compatible_id=None;self.storage_data={}
  super().__init__();self.setWindowTitle('FrameShelf 个人版');self.setAcceptDrops(True)
  for label in self.sidebar.findChildren(QLabel):
   if label.text()=='FrameShelf':label.setText('FrameShelf 个人版');label.setStyleSheet('font-size:15px;font-weight:600;')
  self.query.setPlaceholderText('描述想找的画面、声音，或搜索文件名')
  self.add_folder.setToolTip('添加照片、视频或文件夹')
  self.pages.addWidget(self.make_storage_page());self.bridge.send({'op':'refresh'})
 def apply_theme(self,*args):
  super().apply_theme(*args);self.setStyleSheet(self.styleSheet()+'\nQWidget {font-family:"Microsoft YaHei UI","Segoe UI";font-size:13px;}')
 def make_material_page(self):
  page=super().make_material_page();header=page.layout().itemAt(0).layout()
  self.include_audio=QCheckBox('分析声音');self.include_audio.setToolTip('可选：覆盖整个音轨，识别声音类别并保留时间。会增加运算时间。');self.include_audio.toggled.connect(self.update_actions);header.insertWidget(3,self.include_audio)
  self.context_button=self.button('补充说明',self.edit_selected);header.insertWidget(4,self.context_button)
  return page
 def make_model_page(self):
  page=super().make_model_page()
  for label in page.findChildren(QLabel):
   text=label.text()
   if text=='团队通用参考':label.setText('我的常用参考')
   elif '团队常用' in text:label.setText('选填常用物品名称、术语和整理习惯；仅保存在本机。')
   elif '最多 120 帧' in text:label.setText('精度用于后台搜索时间点，画面描述显示几句话概述。稳定长口播会自动简览；可右键要求逐秒。')
  self.reference_edit.setPlaceholderText('选填常用术语和整理偏好，最多 1200 字')
  self.profile_combo.blockSignals(True);self.profile_combo.clear()
  for label,value in PROFILES:self.profile_combo.addItem(label,value)
  self.profile_combo.blockSignals(False)
  row=QHBoxLayout();row.addWidget(self.button('人物照片…',lambda:self.manage_references(False)));row.addWidget(self.button('常用物品照片…',lambda:self.manage_references(True)));row.addStretch();page.layout().insertLayout(page.layout().count()-1,row)
  note=QLabel('声音：内置约 91 MB 的 AudioSet 本地分类模型，覆盖整条音轨；可识别鸟叫、音乐、说话等类别，不转写台词。未达门槛的声音不会当作已确认事实。');note.setWordWrap(True);note.setObjectName('muted');page.layout().insertWidget(page.layout().count()-1,note)
  return page
 def make_roots_page(self):
  page=super().make_roots_page()
  for button in page.findChildren(QPushButton):
   if button.text()=='编辑项目背景':button.setText('编辑补充说明')
  return page
 def make_inspector(self):
  panel=super().make_inspector();self.sound=QTextBrowser();self.sound.setOpenLinks(False);self.sound.anchorClicked.connect(self.jump_link);self.tabs.insertTab(1,self.sound,'声音')
  self.information.setOpenLinks(False);self.information.anchorClicked.connect(self.info_link)
  controls=QHBoxLayout();self.jump_button=self.button('跳到命中位置',self.jump_match);self.jump_button.hide();controls.addWidget(self.jump_button);controls.addStretch();panel.layout().insertLayout(3,controls)
  return panel
 def make_storage_page(self):
  page=QWidget();v=QVBoxLayout(page);v.setContentsMargins(24,22,24,24);title=QLabel('存储管理');title.setObjectName('heading');v.addWidget(title)
  self.storage_summary=QTextBrowser();self.storage_summary.setOpenLinks(False);self.storage_summary.anchorClicked.connect(self.storage_link);v.addWidget(self.storage_summary,1)
  row=QHBoxLayout();row.addWidget(QLabel('扫看预览缓存上限'));self.cache_limit=QSpinBox();self.cache_limit.setRange(128,1048576);self.cache_limit.setSuffix(' MB');row.addWidget(self.cache_limit);row.addWidget(self.button('保存上限',lambda:self.bridge.send({'op':'storageLimit','megabytes':self.cache_limit.value()})));row.addStretch();v.addLayout(row)
  row=QHBoxLayout()
  for label,target in [('清理扫看缓存','preview'),('清理兼容预览','playback'),('清理缩略图','thumbnails')]:row.addWidget(self.button(label,lambda checked=False,t=target:self.clear_cache(t)))
  row.addWidget(self.button('打开数据文件夹',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(default_data())))));row.addWidget(self.button('刷新',lambda:self.bridge.send({'op':'storageStats'})));row.addStretch();v.addLayout(row)
  note=QLabel('清理预览缓存保留 AI 分析，下次预览会重新生成。删除素材集的分析数据后，需要重新分析才能按画面或声音搜索。原照片和视频始终保留。');note.setWordWrap(True);v.addWidget(note);return page
 def change_scope(self,scope):
  if scope=='存储管理':
   self.stop_preview();self.scope=scope;self.pages.setCurrentIndex(3);self.inspect.hide();self.bridge.send({'op':'storageStats'})
   for key,row in self.nav_rows.items():row.set_selected(key==scope)
   return
  super().change_scope(scope)
 def refresh_grid(self,*args):
  if self.scope=='存储管理':return
  super().refresh_grid(*args)
  if self.scope.startswith('collection:'):self.heading.setText(self.scope[11:])
 def rebuild_nav(self):
  super().rebuild_nav()
  collections=sorted({a.get('context',{}).get('project') for a in self.assets.values() if a.get('context',{}).get('project')})
  if collections:
   label=QLabel('素材集');label.setObjectName('muted');self.nav_layout.insertWidget(self.nav_layout.count()-1,label)
   for name in collections:
    key='collection:'+name;row=NavRow(name,'folder',key,sum(a.get('context',{}).get('project')==name for a in self.assets.values()));row.clicked.connect(self.change_scope);row.set_selected(key==self.scope);self.nav_rows[key]=row;self.nav_layout.insertWidget(self.nav_layout.count()-1,row)
  if self.nav_rows:
   values=list(self.assets.values())
   self.nav_rows['分析失败'].count.setText(str(sum(a.get('status')=='error' or a.get('aiStatus')=='error' or a.get('audioStatus')=='error' for a in values)))
 def update_actions(self,*args):
  super().update_actions()
  if not hasattr(self,'include_audio'):return
  ids=self.selected_ids();rows=[a for a in self.filtered() if eligible(a,self.include_audio.isChecked()) and (not ids or a['id'] in ids)]
  self.analyze_button.setVisible(bool(rows) and not self.query.text());self.analyze_button.setText(f'分析 {len(rows)} 项');self.analyze_button.setEnabled(not self.preparing and (not self.busy or self.kind=='analyze'));self.context_button.setEnabled(bool(ids) and not self.busy)
 def choose_folder(self):
  menu=QMenu(self)
  menu.addAction('添加照片或视频…',self.choose_files);menu.addAction('添加文件夹…',self.import_folder);menu.exec(self.add_folder.mapToGlobal(self.add_folder.rect().bottomLeft()))
 def choose_files(self):
  paths,_=QFileDialog.getOpenFileNames(self,'选择照片或视频','','照片和视频 (*.jpg *.jpeg *.png *.heic *.webp *.tif *.tiff *.mp4 *.mov *.mkv *.m4v *.avi *.webm *.mts *.mxf);;所有文件 (*)')
  if paths:self.import_paths(paths)
 def import_folder(self):
  path=QFileDialog.getExistingDirectory(self,'选择素材文件夹')
  if path:self.import_paths([path])
 def import_paths(self,paths):
  self.change_scope('全部素材');self.query.clear();self.bridge.send({'op':'importSources','paths':paths})
 def dragEnterEvent(self,event):
  if event.mimeData().hasUrls():event.acceptProposedAction()
 def dropEvent(self,event):
  paths=[u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
  if paths:self.import_paths(paths);event.acceptProposedAction()
 def project_context_dialog(self,folder,initial=None):
  initial=initial or {};dialog=QDialog(self);dialog.setWindowTitle('补充说明（选填）');dialog.resize(660,670);v=QVBoxLayout(dialog);v.addWidget(QLabel('给素材补充说明，方便以后查找。所有内容均可留空。'))
  fields={}
  for key,label in [('project','素材集名称'),('location','拍摄地点'),('focus','希望重点区分的内容')]:
   row=QHBoxLayout();row.addWidget(QLabel(label));entry=QLineEdit(initial.get(key,''));row.addWidget(entry,1);v.addLayout(row);fields[key]=entry
  background=QPlainTextEdit(initial.get('background',''));background.setPlaceholderText('选填说明或脚本，最多 4000 字');background.setMaximumHeight(130);v.addWidget(background)
  script=QPushButton('导入说明…');v.addWidget(script)
  def load():
   filename,_=QFileDialog.getOpenFileName(dialog,'选择说明','','文本 (*.txt *.md)')
   if filename:
    try:background.setPlainText(Path(filename).read_text(encoding='utf-8')[:4000])
    except (OSError,UnicodeError) as error:QMessageBox.warning(dialog,'无法读取',str(error))
  script.clicked.connect(load)
  scroll=QScrollArea();scroll.setWidgetResizable(True);inner=QWidget();rows=QVBoxLayout(inner);scroll.setWidget(inner);v.addWidget(scroll,1);editors=[]
  def add_product(value=None):
   if len(editors)>=12:return
   value=dict(value or {});box=QWidget();bv=QVBoxLayout(box);line=QHBoxLayout();name=QLineEdit(value.get('name',''));name.setPlaceholderText('物品名称，例如 MacBook Pro M4 Pro');variant=QLineEdit(value.get('variant',''));variant.setPlaceholderText('颜色 / 款式');line.addWidget(name,2);line.addWidget(variant,1);bv.addLayout(line)
   notes=QLineEdit(value.get('notes',''));notes.setPlaceholderText('外观区分线索（选填）');bv.addWidget(notes);refs=QLabel('保留已保存的参考图' if value.get('reference_id') else '还没有参考图');refs.setWordWrap(True);bv.addWidget(refs);actions=QHBoxLayout();photos=QPushButton('选择此物品参考图…');actions.addWidget(photos);remove=QPushButton('移除此物品');actions.addWidget(remove);bv.addLayout(actions)
   entry=dict(value=value,name=name,variant=variant,notes=notes,paths=[],box=box);editors.append(entry);rows.addWidget(box)
   def select():
    paths,_=QFileDialog.getOpenFileNames(dialog,'此物品的参考照片（最多 4 张）','','图片 (*.jpg *.jpeg *.png *.webp *.heic)')
    if paths:entry['paths']=paths[:4];refs.setText('；'.join(Path(p).name for p in paths[:4]))
   def delete():editors.remove(entry);box.deleteLater()
   photos.clicked.connect(select);remove.clicked.connect(delete)
  for value in products(initial):add_product(value)
  add=QPushButton('添加一个物品及参考图');add.clicked.connect(lambda:add_product());v.addWidget(add)
  actions=QHBoxLayout();actions.addStretch();cancel=QPushButton('取消');cancel.clicked.connect(dialog.reject);save=QPushButton('保存');actions.addWidget(cancel);actions.addWidget(save);v.addLayout(actions)
  def accept():
   if len(background.toPlainText())>4000:return QMessageBox.information(dialog,'说明太长','请缩短至 4000 字以内。')
   if any(e['paths'] and not e['name'].text().strip() for e in editors):return QMessageBox.information(dialog,'请填写名称','每组照片需要对应一个物品名称。')
   dialog.accept()
  save.clicked.connect(accept)
  if dialog.exec()!=QDialog.DialogCode.Accepted:return None
  return {'context':{**{k:w.text() for k,w in fields.items()},'background':background.toPlainText()},'products':[{**e['value'],'name':e['name'].text(),'variant':e['variant'].text(),'notes':e['notes'].text(),'paths':e['paths']} for e in editors if e['name'].text().strip()]}
 def edit_selected(self):
  ids=self.selected_ids()
  if not ids:return
  value=self.project_context_dialog('',self.assets[next(iter(ids))].get('context',{}))
  if value is not None:self.bridge.send({'op':'saveAssetContext','ids':list(ids),**value})
 def edit_project_context(self):
  item=self.roots_list.currentItem()
  if not item:return
  path=item.data(Qt.ItemDataRole.UserRole);root=next((r for r in self.roots if r['path']==path),{});value=self.project_context_dialog(path,json.loads(root.get('project_context') or '{}'))
  if value is not None:self.bridge.send({'op':'saveContext','path':path,**value})
 def save_reference(self):
  text=self.reference_edit.toPlainText()
  if len(text)>1200:return QMessageBox.information(self,'参考太长','请缩短至 1200 字以内。')
  self.bridge.send({'op':'saveReference','value':text})
 def import_reference(self):
  filename,_=QFileDialog.getOpenFileName(self,'选择个人参考','','文本 (*.txt *.md)')
  if filename:
   try:self.reference_edit.setPlainText(Path(filename).read_text(encoding='utf-8')[:1200])
   except (OSError,UnicodeError) as error:QMessageBox.warning(self,'无法读取',str(error))
 def manage_references(self,objects):
  dialog=QDialog(self);dialog.setWindowTitle('常用物品参考' if objects else '人物参考');dialog.resize(490,410);v=QVBoxLayout(dialog);v.addWidget(QLabel('参考照片仅在本机保存；请使用已获本人同意的照片。' if not objects else '每个物品的照片与名称单独对应。'));items=QListWidget();v.addWidget(items,1)
  for ref in (self.reference_products if objects else self.reference_people):
   item=QListWidgetItem(ref.get('name',''));item.setData(Qt.ItemDataRole.UserRole,ref.get('id'));items.addItem(item)
  row=QHBoxLayout();v.addLayout(row)
  def add():
   name,ok=QInputDialog.getText(dialog,'添加参考','物品名称' if objects else '这个人的名字')
   if not ok or not name.strip():return
   paths,_=QFileDialog.getOpenFileNames(dialog,'选择参考照片','','照片 (*.jpg *.jpeg *.png *.webp *.heic)')
   if paths:self.bridge.send({'op':'addTeamProduct' if objects else 'addPerson','name':name,'paths':paths[:6]});dialog.accept()
  def remove():
   item=items.currentItem()
   if item:self.bridge.send({'op':'removeTeamProduct' if objects else 'removePerson','id':item.data(Qt.ItemDataRole.UserRole)});dialog.accept()
  row.addWidget(self.button('添加照片…',add));row.addWidget(self.button('移除所选参考',remove));row.addStretch();row.addWidget(self.button('关闭',dialog.accept));dialog.exec()
 def analyze(self):
  ids=self.selected_ids();rows=[a for a in self.filtered() if eligible(a,self.include_audio.isChecked()) and (not ids or a['id'] in ids)]
  if any(a.get('aiStatus')!='ready' for a in rows) and not self.model:return self.ask_model()
  request={'op':'analyze','paths':[a['path'] for a in rows],'include_audio':self.include_audio.isChecked()}
  if rows:
   if self.busy:self.bridge.send(request)
   else:self.prepare_ai(request)
 def analyze_one(self,a,force=False):
  if not self.model and (force or a.get('aiStatus')!='ready'):return self.ask_model()
  self.prepare_ai({'op':'analyze','paths':[a['path']],'force':force,'include_audio':self.include_audio.isChecked()})
 def grid_menu(self,point):
  item=self.grid.itemAt(point)
  if not item:return
  a=item.data(Qt.ItemDataRole.UserRole);menu=QMenu(self);action=menu.addAction('重新分析此素材' if a.get('aiStatus')=='ready' else '分析此素材');action.setEnabled(not self.busy);action.triggered.connect(lambda:self.analyze_one(a,a.get('aiStatus')=='ready'));menu.addAction('补充说明…',self.edit_selected)
  precision=menu.addMenu('此素材的分析精度')
  for label,value in [('跟随全局设置',''),('口播也逐秒','timeline1force'),*PROFILES]:precision.addAction(label,lambda checked=False,p=value:self.bridge.send({'op':'assetProfile','ids':list(self.selected_ids() or {a['id']}),'value':p}))
  menu.addAction('在文件管理器中显示',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(a['path']).parent))))
  def hide():
   if QMessageBox.question(self,'移出素材库','仅移出索引，原文件保留。可以撤销。')==QMessageBox.StandardButton.Yes:self.bridge.send({'op':'hideAssets','ids':list(self.selected_ids() or {a['id']})})
  menu.addAction('移出素材库',hide);menu.exec(self.grid.viewport().mapToGlobal(point))
 def display_current(self):
  self.expanded_notes=False;self.playback_ticket='';self.playback_pending=None;self.compatible_id=None;super().display_current();self.jump_button.setVisible(self.current_id in self.match_times);self.render_sound([])
 def apply_asset_deltas(self,updates):
  super().apply_asset_deltas(updates)
  a=self.assets.get(self.current_id)
  if a and any(x['id']==self.current_id for x in updates):
   self.description.setPlainText(a.get('description') or a.get('error') or '尚未分析画面。');self.bridge.send({'op':'metadata','id':a['id']})
 def jump_match(self):
  matches=self.match_times.get(self.current_id)
  if isinstance(matches,(int,float)):self.seek(matches)
  elif isinstance(matches,list) and matches:self.seek(matches[0].get('time',0) if isinstance(matches[0],dict) else matches[0])
 def jump_link(self,url):
  try:self.seek(float(url.toString().split(':')[-1]))
  except ValueError:pass
 def seek(self,seconds):self.preview.setCurrentWidget(self.video);self.player.setPosition(int(float(seconds)*1000));self.player.play();self.play_button.setText('暂停')
 def info_link(self,url):
  value=url.toString()
  if value=='notes:toggle':self.expanded_notes=not self.expanded_notes;self.render_metadata(self.metadata_event)
 def render_metadata(self,event):
  parts=[]
  for group in event.get('groups',[]):
   parts.append('<h3>'+html.escape(group.get('name',''))+'</h3>')
   for row in group.get('rows',[]):
    label=html.escape(str(row.get('name','')));text=str(row.get('value',''))
    if len(text)>200 and label in ('补充说明','本批素材背景'):
     parts.append(f'<p><a href="notes:toggle">{label} · {len(text)} 字 · '+('收起' if self.expanded_notes else '展开')+'</a></p>')
     if self.expanded_notes:parts.append('<p>'+html.escape(text).replace('\n','<br>')+'</p>')
    else:parts.append('<p><b>'+label+'：</b> '+html.escape(text)+'</p>')
  for group in event.get('references',[]):
   parts.append('<h3>'+html.escape(group.get('name',''))+'</h3>')
   for photo in group.get('photos',[]):parts.append('<img width="112" src="'+html.escape(QUrl.fromLocalFile(photo['path']).toString())+'"> ')
  a=self.assets.get(self.current_id,{})
  parts.append('<p>'+html.escape(a.get('path',''))+'</p><p>未记录字段不作猜测；预览不自动套用 Log LUT。</p>');self.information.setHtml(''.join(parts))
 def render_sound(self,segments):
  a=self.assets.get(self.current_id,{})
  text=a.get('audioSummary') or a.get('audioError') or ('没有音轨' if a.get('audioStatus')=='none' else '勾选“分析声音”后，可识别完整音轨并保留命中时间。')
  parts=['<p>'+html.escape(text)+'</p>']
  for segment in segments:
   at=float(segment.get('time',0));parts.append(f'<p><a href="seek:{at}">{length(at)}</a>　'+html.escape(segment.get('text',''))+'</p>')
  self.sound.setHtml(''.join(parts))
 def receive(self,event):
  name=event.get('event')
  if name=='metadata' and event.get('id')==self.current_id:
   self.metadata_event=event;self.render_metadata(event);self.render_sound(event.get('audioSegments',[]));return
  if name=='snapshot':self.reference_people=event.get('people',[]);self.reference_products=event.get('teamProducts',[])
  if name=='search' and event.get('generation')==self.generation:
   self.match_times={int(k):v for k,v in event.get('hits',{}).items()} if isinstance(event.get('hits'),dict) else {}
  if name=='playback_prepared':
   if event.get('id')!=self.current_id or event.get('ticket')!=self.playback_ticket:return
   if event.get('error'):self.message.setText('兼容预览生成失败：'+event['error']);return
   self.compatible_id=self.current_id;self.player.setSource(QUrl.fromLocalFile(event['path']));self.player.play();self.preview.setCurrentWidget(self.video);return
  if name=='storage':self.render_storage(event['data']);return
  super().receive(event)
 def player_position(self,value):
  super().player_position(value);a=self.assets.get(self.current_id,{});self.time_label.setText(length(value/1000)+' / '+length(a.get('duration')))
 def player_duration(self,value):
  super().player_duration(value)
  a=self.assets.get(self.current_id,{})
  if value>0 and a.get('duration',0)>value/1000+max(2,a.get('duration',0)*.05):self.prepare_playback()
 def player_error(self,*args):
  if self.current_id is not None:self.prepare_playback()
 def prepare_playback(self):
  if self.compatible_id==self.current_id or self.playback_pending==self.current_id:return
  self.playback_ticket=uuid.uuid4().hex;self.playback_pending=self.current_id;self.message.setText('正在生成完整兼容预览，首次需要等待…');self.bridge.send({'op':'preparePlayback','id':self.current_id,'ticket':self.playback_ticket})
 def update_task(self,event):
  super().update_task(event)
  if self.busy:
   if event.get('paused') is not None:self.paused=bool(event['paused']);self.pause_button.setText('继续' if self.paused else '暂停')
   total=event.get('batchTotal');remaining=event.get('batchRemaining')
   if isinstance(total,(int,float)) and isinstance(remaining,(int,float)):self.eta.setText(('已暂停 · ' if self.paused else '')+'预计总用时 '+length(total)+' · 剩余 '+length(remaining))
  elif hasattr(self,'storage_summary') and self.scope=='存储管理':self.bridge.send({'op':'storageStats'})
 def clear_cache(self,target,project=None):
  warning='删除后需要重新分析，原文件和人工标签保留。' if target=='analysis' else '只清理生成的预览，AI 分析与原文件保留。'
  if QMessageBox.question(self,'确认清理',warning)==QMessageBox.StandardButton.Yes:self.bridge.send({'op':'storageClear','target':target,**({'project':project} if project else {})})
 def storage_link(self,url):
  value=url.toString()
  if value.startswith('clear:'):self.clear_cache('analysis',value[6:])
 def render_storage(self,data):
  self.storage_data=data;parts=['<p>数据位置：'+html.escape(data['root'])+'</p>']
  for label,key in [('数据库','database'),('扫看预览','preview'),('兼容视频预览','playback'),('缩略图','thumbnails'),('模型','models'),('声音运行组件','audioRuntime'),('参考照片','references')]:parts.append('<p>'+label+'：'+amount(data.get(key,0))+'</p>')
  parts.append('<h3>各素材集的分析数据</h3><p>以下为文本、逐帧索引和声音结果的内容大小，数据库本身另计。</p>')
  for group in data.get('projects',[]):parts.append('<p><b>'+html.escape(group['name'])+'</b>　'+str(group['count'])+' 项 · '+amount(group['bytes'])+'　<a href="clear:'+group['id']+'">删除分析数据</a></p>')
  self.storage_summary.setHtml(''.join(parts));self.cache_limit.setValue(data.get('limit',2048))
