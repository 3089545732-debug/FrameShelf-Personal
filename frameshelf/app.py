from __future__ import annotations
import json, os, subprocess, sys
from pathlib import Path
from PySide6.QtCore import Qt, QSize, QThread, Signal, QUrl, QTimer,QMimeData
from PySide6.QtGui import QDrag, QIcon, QPixmap, QDesktopServices, QColor, QPalette
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QHBoxLayout,QVBoxLayout,QLabel,QPushButton,QLineEdit,QComboBox,QListWidget,QListWidgetItem,QSplitter,QFileDialog,QMessageBox,QTextEdit,QStackedWidget,QSlider,QProgressBar,QDialog,QFormLayout,QSpinBox,QCheckBox,QAbstractItemView,QInputDialog)
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from .core import Store, Pipeline, Cancelled, local_api, search, tool, ensure_server

class MediaGrid(QListWidget):
    def __init__(self):
        super().__init__(); self.setDragEnabled(True)
    def startDrag(self,actions):
        urls=[QUrl.fromLocalFile(item.data(Qt.ItemDataRole.UserRole)['path']) for item in self.selectedItems()]
        if not urls:return
        mime=QMimeData(); mime.setUrls(urls)
        drag=QDrag(self); drag.setMimeData(mime)
        if self.currentItem():drag.setPixmap(self.currentItem().icon().pixmap(160,100))
        drag.exec(Qt.DropAction.CopyAction)

class Work(QThread):
    message=Signal(str); finished_work=Signal(str)
    def __init__(self,pipeline,**kwargs): super().__init__(); self.pipeline=pipeline; self.kwargs=kwargs
    def run(self):
        try:
            result=self.pipeline.execute(**self.kwargs,progress=self.message.emit)
            self.finished_work.emit(f"完成 · 元数据 {result['metadata']} · AI {result['ai']} · 未变化 {result['unchanged']} · 失败 {result['errors']}")
        except Cancelled: self.finished_work.emit('任务已停止，已完成结果保留；点击继续待处理可恢复。')
        except Exception as e: self.finished_work.emit('任务失败：'+str(e))

class SearchWork(QThread):
    ready=Signal(object,str); failed=Signal(str)
    def __init__(self,rows,q,model,vision): super().__init__(); self.rows=rows; self.q=q; self.model=model; self.vision=vision
    def run(self):
        try: rows,mode=search(self.rows,self.q,self.model,self.vision); self.ready.emit(rows,mode)
        except Exception as e: self.failed.emit(str(e))

class ResolveWork(QThread):
    ready=Signal(object); failed=Signal(str)
    def __init__(self,path='',project=''):super().__init__(); self.path=path; self.project=project
    def run(self):
        try:
            from .resolve_adapter import inventory,locate
            self.ready.emit(locate(self.path,self.project) if self.path else inventory())
        except Exception as e:self.failed.emit(str(e))

class ModelsWork(QThread):
    ready=Signal(object)
    def run(self):
        try:
            ensure_server(); rows=local_api('tags')['models']; result=[]
            for m in rows:
                if 'cloud' not in m['name'].lower(): result.append(m['name'])
            self.ready.emit(result)
        except Exception: self.ready.emit([])

class Window(QMainWindow):
    def __init__(self,store):
        super().__init__(); self.store=store; self.worker=None; self.searcher=None; self.current=None; self.scope='全部素材'; self.scope_value=''; self.model_jobs=[]; self.resolve_job=None; self.resolve_project=""; self.project_paths=None
        self.software_preview=None;self.preview_frame_index=-1;self.software_position=0;self.software_pause_once=False
        self.setWindowTitle('FrameShelf · 本地素材库'); self.resize(1480,920); self.setMinimumSize(1120,720)
        self.player=QMediaPlayer(self); self.audio=QAudioOutput(self); self.player.setAudioOutput(self.audio)
        self.player.errorOccurred.connect(lambda *a:self.note.setText('播放失败：'+self.player.errorString()+' · 可点击“系统播放器打开”'))
        host=QWidget(); self.setCentralWidget(host); outer=QVBoxLayout(host); outer.setContentsMargins(0,0,0,0); outer.setSpacing(0)
        top=QWidget(); top.setObjectName('top'); tl=QHBoxLayout(top); tl.setContentsMargins(22,16,22,16)
        brand=QLabel('▧  FrameShelf'); brand.setObjectName('brand'); tl.addWidget(brand); tl.addSpacing(24)
        self.query=QLineEdit(); self.query.setPlaceholderText('搜索工程中的画面，例如：连接电脑充电线的特写'); self.query.returnPressed.connect(self.refresh); tl.addWidget(self.query,1)
        self.kind=QComboBox(); self.kind.addItems(['全部类型','视频','图片']); self.kind.currentIndexChanged.connect(self.refresh); tl.addWidget(self.kind)
        self.sort=QComboBox(); self.sort.addItems(['相关性 / 文件名','拍摄时间（新→旧）','时长（长→短）']); self.sort.currentIndexChanged.connect(self.refresh); tl.addWidget(self.sort)
        self.theme=QComboBox(); self.theme.addItems(['深色','浅色']); self.theme.currentIndexChanged.connect(self.apply_theme); tl.addWidget(self.theme)
        tl.addWidget(self.button('剪辑悬浮模式',self.show_overlay)); tl.addWidget(self.button('＋ 导入文件夹',self.import_folder,'primary')); outer.addWidget(top)
        split=QSplitter(); outer.addWidget(split,1)
        left=QWidget(); left.setMinimumWidth(180); ll=QVBoxLayout(left); ll.setContentsMargins(18,24,12,16)
        label=QLabel('工作空间'); label.setObjectName('muted'); ll.addWidget(label)
        self.nav=QListWidget(); self.nav.setObjectName('nav'); self.nav.addItems(['全部素材','收藏夹','待 AI 分析','分析失败','智能分类','自定义分类','文件夹']); self.nav.setCurrentRow(0); self.nav.currentTextChanged.connect(self.change_scope); ll.addWidget(self.nav)
        ll.addWidget(self.button('读取达芬奇当前素材池',self.read_resolve,'primary')); ll.addWidget(QLabel('本地模型'))
        self.models=QComboBox(); self.models.addItem('不启用 AI',''); self.models.currentIndexChanged.connect(lambda:self.store.set_setting('vision_model',self.models.currentData() or '')); ll.addWidget(self.models)
        ll.addWidget(QLabel('语义向量模型（可选）'))
        self.embeddings=QComboBox(); self.embeddings.addItem('关键词搜索',''); self.embeddings.currentIndexChanged.connect(lambda:self.store.set_setting('embedding_model',self.embeddings.currentData() or '')); ll.addWidget(self.embeddings)
        ll.addWidget(self.button('刷新已安装模型',self.load_models)); self.download_status=QLabel(); self.download_status.setWordWrap(True); self.download_status.setObjectName('muted'); ll.addWidget(self.download_status); ll.addWidget(self.button('继续待处理 / 重试失败',self.resume)); ll.addWidget(self.button('扫描文件夹新增素材',self.rescan)); ll.addWidget(self.button('打开索引目录',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.root)))))
        hint=QLabel('先读取达芬奇当前素材池\n搜索后在工程里选中素材\n原素材只读 · 本机 AI'); hint.setObjectName('muted'); ll.addWidget(hint); split.addWidget(left)
        center=QWidget(); cl=QVBoxLayout(center); cl.setContentsMargins(20,20,20,12)
        header=QHBoxLayout(); self.heading=QLabel('全部素材'); self.heading.setObjectName('heading'); header.addWidget(self.heading); header.addStretch(); self.count=QLabel(); header.addWidget(self.count)
        self.layout_btn=self.button('列表视图',self.toggle_view); header.addWidget(self.layout_btn); cl.addLayout(header)
        self.search_mode=QLabel('全部素材'); self.search_mode.setObjectName('muted'); cl.addWidget(self.search_mode)
        self.grid=MediaGrid(); self.grid.setViewMode(QListWidget.ViewMode.IconMode); self.grid.setResizeMode(QListWidget.ResizeMode.Adjust); self.grid.setMovement(QListWidget.Movement.Static); self.grid.setIconSize(QSize(244,150)); self.grid.setGridSize(QSize(268,226)); self.grid.setSpacing(6); self.grid.setWordWrap(True); self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); self.grid.currentItemChanged.connect(self.select); cl.addWidget(self.grid,1)
        self.empty=QLabel('你的素材工作空间，从一个文件夹开始。\n\n导入时可选择仅扫描前 6 个素材，先验证再扩展。'); self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter); cl.addWidget(self.empty); split.addWidget(center)
        right=QWidget(); right.setMinimumWidth(330); rl=QVBoxLayout(right); rl.setContentsMargins(20,22,20,16)
        self.title=QLabel('素材详情'); self.title.setObjectName('heading'); self.title.setWordWrap(True); rl.addWidget(self.title)
        self.preview=QStackedWidget(); self.preview.setMinimumHeight(205); self.preview.setMaximumHeight(260)
        self.image=QLabel('选择素材以预览'); self.image.setAlignment(Qt.AlignmentFlag.AlignCenter); self.video=QVideoWidget(); self.preview.addWidget(self.image); self.preview.addWidget(self.video); self.player.setVideoOutput(self.video); rl.addWidget(self.preview)
        controls=QHBoxLayout(); controls.addWidget(self.button('播放 / 暂停',self.play)); controls.addWidget(self.button('系统播放器打开',self.open_file)); rl.addLayout(controls)
        self.seek=QSlider(Qt.Orientation.Horizontal); self.seek.setRange(0,0); self.seek.sliderMoved.connect(self.seek_preview); self.player.durationChanged.connect(lambda d:self.seek.setRange(0,int(d))); self.player.positionChanged.connect(lambda p: self.seek.setValue(int(p)) if not self.seek.isSliderDown() else None); rl.addWidget(self.seek)
        self.meta=QLabel('未读取的信息显示为未知'); self.meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); self.meta.setWordWrap(True); rl.addWidget(self.meta)
        rl.addWidget(QLabel('AI 标签 · 可编辑')); self.tags=QLineEdit(); self.tags.setPlaceholderText('用逗号分隔标签'); rl.addWidget(self.tags)
        self.desc=QTextEdit(); self.desc.setReadOnly(True); self.desc.setMaximumHeight(115); rl.addWidget(self.desc)
        rl.addWidget(QLabel('人工标签 / 自定义分类'))
        self.manual=QLineEdit(); self.manual.setPlaceholderText('标签，以逗号分隔'); rl.addWidget(self.manual)
        self.category=QLineEdit(); self.category.setPlaceholderText('例如：电池管理宣传片'); rl.addWidget(self.category)
        actions=QHBoxLayout(); self.favorite=QCheckBox('收藏'); actions.addWidget(self.favorite); actions.addWidget(self.button('保存修改',self.save)); rl.addLayout(actions)
        self.path=QLabel(); self.path.setWordWrap(True); self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); self.path.setObjectName('muted'); rl.addWidget(self.path)
        rl.addWidget(self.button('在达芬奇素材池中选中',self.locate_resolve,'primary')); rl.addWidget(self.button('在 Finder / 资源管理器中定位',self.reveal)); rl.addStretch(); split.addWidget(right); split.setSizes([200,850,380])
        bottom=QWidget(); bottom.setObjectName('top'); bl=QHBoxLayout(bottom); bl.setContentsMargins(20,10,20,10)
        self.note=QLabel('就绪 · 原素材只读'); self.note.setWordWrap(True); bl.addWidget(self.note,1)
        self.progress=QProgressBar(); self.progress.setMaximumWidth(130); self.progress.setRange(0,1); self.progress.setValue(0); bl.addWidget(self.progress)
        self.pause=self.button('暂停',self.pause_task); self.pause.setEnabled(False); bl.addWidget(self.pause); self.stop=self.button('停止',self.stop_task); self.stop.setEnabled(False); bl.addWidget(self.stop); bl.addWidget(self.button('任务记录',self.show_log)); outer.addWidget(bottom)
        self.logs=[]; self.timer=QTimer(self); self.timer.timeout.connect(self.refresh_during_work); self.timer.start(4000)
        self.model_timer=QTimer(self); self.model_timer.timeout.connect(self.load_models); self.model_timer.timeout.connect(self.update_download_status); self.model_timer.start(30000)
        self.preview_timer=QTimer(self);self.preview_timer.timeout.connect(self.draw_software_preview);self.preview_timer.start(80)
        self.apply_theme(); self.refresh(); self.load_models(); self.update_download_status()
    def show_overlay(self):
        if sys.platform!='darwin':return self.log('本版全屏悬浮助手使用 macOS AppKit；Windows 主素材库仍可用')
        helper=Path('/Applications/FrameShelf Assistant.app')
        if not helper.exists():return self.log('请先安装 FrameShelf Assistant 原生悬浮组件')
        subprocess.Popen(['open','-g',str(helper),'--args','--show'])
    def button(self,text,fn,name=''):
        b=QPushButton(text); b.clicked.connect(fn); b.setObjectName(name); return b
    def apply_theme(self):
        dark=self.theme.currentIndex()==0
        bg='#11151c' if dark else '#f2f4f8'; panel='#191f29' if dark else '#ffffff'; text='#e7edf6' if dark else '#1a2638'; border='#2c3544' if dark else '#d7deea'; muted='#8e9eb5' if dark else '#607089'
        self.setStyleSheet(f'''QWidget {{background:{bg};color:{text};font-size:13px;font-family:".AppleSystemUIFont","Segoe UI";}} QLabel#brand {{font-size:21px;font-weight:700;}} QLabel#heading {{font-size:20px;font-weight:650;}} QLabel#muted {{color:{muted};font-size:12px;}} QWidget#top {{background:{panel};}} QLineEdit,QComboBox,QTextEdit {{background:{panel};border:1px solid {border};border-radius:7px;padding:9px;selection-background-color:#3d69d9;}} QPushButton {{background:{panel};border:1px solid {border};border-radius:7px;padding:9px 12px;}} QPushButton:hover {{border-color:#638aff;}} QPushButton#primary {{background:#5579ed;color:white;border:0;font-weight:600;}} QPushButton:disabled {{color:{muted};}} QListWidget {{border:0;outline:0;}} QListWidget::item {{background:{panel};border-radius:9px;padding:7px;}} QListWidget::item:selected {{background:#294675;color:white;}} QListWidget#nav::item {{padding:13px;margin-bottom:5px;}} QSlider::groove:horizontal {{height:4px;background:{border};}} QSlider::handle:horizontal {{width:12px;margin:-5px 0;background:#7293ff;border-radius:6px;}} QSplitter::handle {{background:{border};width:1px;}} QProgressBar {{border:0;background:{border};border-radius:4px;height:7px;color:transparent;}} QProgressBar::chunk {{background:#638aff;border-radius:4px;}}''')
    def log(self,s):
        self.logs.append(s); self.note.setText(s[:240]); self.logs=self.logs[-500:]
        import re
        m=re.match(r'^(\d+)/(\d+) ·',s)
        if m: self.progress.setRange(0,int(m[2])); self.progress.setValue(int(m[1])-1)
    def show_log(self):
        d=QDialog(self); d.setWindowTitle('任务记录'); d.resize(780,500); l=QVBoxLayout(d); t=QTextEdit(); t.setReadOnly(True); t.setPlainText('\n'.join(self.logs) or '尚无任务'); l.addWidget(t); d.exec()
    def update_download_status(self):
        status=self.store.root/'download-status.json'
        try:
            data=json.loads(status.read_text(encoding='utf-8')); self.download_status.setText(data['message'])
        except Exception:self.download_status.setText('模型可切换 · 不自动下载')
    def read_resolve(self):
        if self.resolve_job and self.resolve_job.isRunning(): return
        self.resolve_job=ResolveWork(); self.resolve_job.ready.connect(self.got_resolve); self.resolve_job.failed.connect(self.log); self.resolve_job.start()
    def got_resolve(self,result):
        paths=[r['path'] for r in result['clips']]; self.store.register_paths(paths,result['project']); self.resolve_project=result['project']; self.project_paths=set(str(Path(p).resolve()) for p in paths); self.refresh(); self.log(f"达芬奇工程：{result['project']} · {len(paths)} 个素材池条目 · 点击继续待处理开始分析")
    def locate_resolve(self):
        if not self.current:return
        if self.resolve_job and self.resolve_job.isRunning():return
        self.resolve_job=ResolveWork(self.current['path'],self.resolve_project); self.resolve_job.ready.connect(self.located_resolve); self.resolve_job.failed.connect(self.log); self.resolve_job.start()
    def located_resolve(self,result):
        self.log(f"已确认选中达芬奇已有素材：{result['clip']} · 素材箱 {result['bin']} · 匹配 {result['matches']} 个条目")
        if sys.platform=='darwin':subprocess.Popen(['open','-a','DaVinci Resolve'])
    def load_models(self):
        if any(x.isRunning() for x in self.model_jobs): return
        job=ModelsWork(); job.ready.connect(self.models_loaded); self.model_jobs=[job]; job.start()
    def models_loaded(self,names):
        for combo,key in [(self.models,'vision_model'),(self.embeddings,'embedding_model')]:
            selected=self.store.setting(key); combo.blockSignals(True); combo.clear(); combo.addItem('不启用 AI' if combo is self.models else '关键词搜索','')
            for name in names: combo.addItem(name,name)
            idx=combo.findData(selected)
            combo.setCurrentIndex(max(0,idx)); combo.blockSignals(False)
        if not names and (not self.logs or not self.logs[-1].startswith('未检测到')): self.log('未检测到已安装模型 · 若正在下载，完成后将自动刷新 · 元数据和文件搜索可用')
    def import_folder(self):
        if self.worker and self.worker.isRunning(): return self.log('请先完成或停止当前任务')
        folder=QFileDialog.getExistingDirectory(self,'选择素材文件夹（原素材只读）')
        if not folder:return
        d=QDialog(self); d.setWindowTitle('导入范围'); l=QFormLayout(d); n=QSpinBox(); n.setRange(0,1000000); n.setValue(6); n.setSpecialValueText('全部素材'); l.addRow('先扫描几个素材（0=全部）',n); l.addRow(QLabel('支持子文件夹；再次导入仅处理新增或变化的文件。')); b=self.button('开始扫描',d.accept,'primary'); l.addRow(b)
        if d.exec(): self.start(folder=folder,limit=n.value())
    def rescan(self):
        libraries=sorted(set(r['library'] for r in self.store.rows()))
        if not libraries:return self.import_folder()
        folder,ok=QInputDialog.getItem(self,'增量扫描','选择已导入文件夹（扫描全部，仅处理新增或变化）',libraries,0,False)
        if ok:self.start(folder=folder,limit=0)
    def resume(self): self.start()
    def start(self,**kwargs):
        if self.worker and self.worker.isRunning(): return self.log('已有后台任务正在运行')
        kwargs['asset_paths']=self.project_paths if not kwargs.get('folder') else None
        pipeline=Pipeline(self.store); self.worker=Work(pipeline,model=self.models.currentData() or '',embedding_model=self.embeddings.currentData() or '',**kwargs); self.worker.message.connect(self.log); self.worker.finished_work.connect(self.done); self.pause.setEnabled(True); self.stop.setEnabled(True); self.progress.setRange(0,0); self.worker.start()
    def done(self,s):
        self.log(s); self.pause.setEnabled(False); self.stop.setEnabled(False); self.pause.setText('暂停'); self.progress.setRange(0,1); self.progress.setValue(1); self.refresh()
    def pause_task(self):
        if self.worker.pipeline.paused.is_set(): self.worker.pipeline.paused.clear(); self.pause.setText('暂停'); self.log('任务继续')
        else: self.worker.pipeline.paused.set(); self.pause.setText('继续'); self.log('已请求暂停 · 当前外部工具/推理调用完成后暂停')
    def stop_task(self): self.worker.pipeline.cancelled.set(); self.log('已请求停止 · 当前外部工具/推理调用完成后停止')
    def change_scope(self,text):
        self.scope=text; self.scope_value=''; rows=self.store.rows()
        if text=='全部素材': self.project_paths=None; self.resolve_project=''
        if text in ('文件夹','自定义分类','智能分类'):
            values=sorted(set(r['library'] for r in rows)) if text=='文件夹' else sorted(set(r['category'] for r in rows if r['category'])) if text=='自定义分类' else sorted(set(t for r in rows for t in json.loads(r['ai_tags'])))
            if values:
                chosen,ok=QInputDialog.getItem(self,text,'选择筛选项',['全部']+values,0,False)
                if ok and chosen!='全部': self.scope_value=chosen
        self.heading.setText(self.scope_value or text); self.refresh()
    def refresh_during_work(self):
        if self.worker and self.worker.isRunning() and not self.query.text(): self.refresh()
    def refresh(self):
        if self.searcher and self.searcher.isRunning():
            self.pending_search=True; return
        rows=self.store.rows(); scope=self.scope
        if self.project_paths is not None: rows=[r for r in rows if r['path'] in self.project_paths]
        if scope=='收藏夹': rows=[r for r in rows if r['favorite']]
        elif scope=='待 AI 分析': rows=[r for r in rows if r['ai_status']!='ready']
        elif scope=='分析失败': rows=[r for r in rows if r['status']=='error' or r['ai_status']=='error']
        elif scope=='自定义分类': rows=[r for r in rows if r['category'] and (not self.scope_value or r['category']==self.scope_value)]
        elif scope=='文件夹' and self.scope_value: rows=[r for r in rows if r['library']==self.scope_value]
        elif scope=='智能分类': rows=[r for r in rows if json.loads(r['ai_tags']) and (not self.scope_value or self.scope_value in json.loads(r['ai_tags']))]
        kind=self.kind.currentIndex()
        if kind: rows=[r for r in rows if r['kind']==('video' if kind==1 else 'image')]
        self.pending_search=False
        if self.query.text().strip():
            self.searcher=SearchWork(rows,self.query.text(),self.embeddings.currentData() or '',self.models.currentData() or ''); self.searcher.ready.connect(self.populate); self.searcher.failed.connect(self.search_failed); self.searcher.finished.connect(self.search_finished); self.searcher.start(); self.search_mode.setText('正在本机检索…')
        else: self.populate(rows,'全部素材 · '+('本地 AI 已选择' if self.models.currentData() else 'AI 尚未启用'))
    def search_finished(self):
        if self.pending_search: QTimer.singleShot(0,self.refresh)
    def search_failed(self,s): self.search_mode.setText('语义搜索失败，可切换关键词搜索'); self.log(s)
    def populate(self,rows,mode):
        order=self.sort.currentIndex()
        if order==1: rows.sort(key=lambda r:self.summary(r).get('date',''),reverse=True)
        if order==2: rows.sort(key=lambda r:self.summary(r)['duration'],reverse=True)
        selected=self.current['id'] if self.current else None
        self.grid.blockSignals(True); self.grid.clear()
        for row in rows:
            m=self.summary(row); ai='已分析' if row['ai_status']=='ready' else '待分析'; tags=' · '.join(json.loads(row['user_tags'])+json.loads(row['ai_tags']))
            name=Path(row['path']).name
            if len(name)>29: name=name[:23]+'…'+Path(name).suffix
            text=f"{name}\n{m['dimensions']}  ·  {self.duration(m['duration']) if row['kind']=='video' else '图片'}  ·  {ai}\n{tags[:42] or '暂无标签'}"
            item=QListWidgetItem(QIcon(row['thumb']) if row['thumb'] else QIcon(),text); item.setData(Qt.ItemDataRole.UserRole,row); item.setToolTip(row['path']); self.grid.addItem(item)
            if row['id']==selected:self.grid.setCurrentItem(item)
        self.grid.blockSignals(False); self.count.setText(f'{len(rows)} 个素材'); self.empty.setVisible(not rows); self.grid.setVisible(bool(rows)); self.search_mode.setText(mode)
    @staticmethod
    def duration(seconds):
        s=int(seconds); return f'{s//60:02}:{s%60:02}'
    @staticmethod
    def summary(row):
        meta=json.loads(row['meta']); probe=meta.get('ffprobe',{}); streams=probe.get('streams',[]); video=next((s for s in streams if s.get('codec_type')=='video'),{}); exif=meta.get('exiftool',{}); size=meta.get('image_size',[video.get('width','?'),video.get('height','?')]); tags=probe.get('format',{}).get('tags',{})
        date=exif.get('DateTimeOriginal') or exif.get('CreateDate') or tags.get('creation_time') or ''
        return dict(dimensions=f'{size[0]} × {size[1]}',duration=float(probe.get('format',{}).get('duration',0) or 0),date=date,codec=video.get('codec_name','未知'),fps=video.get('avg_frame_rate','未知') if row['kind']=='video' else '—',device=exif.get('Model') or tags.get('com.apple.quicktime.model') or '未知',gps=f"{exif.get('GPSLatitude','未知')}, {exif.get('GPSLongitude','未知')}")
    def select(self,item,old=None):
        if not item:return
        if self.software_preview:self.software_preview.close();self.software_preview=None
        self.software_position=0
        self.player.stop(); self.player.setSource(QUrl()); row=item.data(Qt.ItemDataRole.UserRole); self.current=row; self.title.setText(Path(row['path']).name); m=self.summary(row)
        pix=QPixmap(row['thumb'] or ''); self.image.setPixmap(pix.scaled(340,230,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)); self.preview.setCurrentWidget(self.image)
        self.meta.setText(f"{m['dimensions']}  ·  {row['size']/1024**2:.1f} MB\n拍摄时间：{m['date'] or '未知'}\n时长：{self.duration(m['duration']) if row['kind']=='video' else '—'}  编码：{m['codec']}\n帧率：{m['fps']}  设备：{m['device']}\nGPS：{m['gps']}")
        self.tags.setText(', '.join(json.loads(row['ai_tags']))); self.manual.setText(', '.join(json.loads(row['user_tags']))); self.category.setText(row['category']); self.favorite.setChecked(bool(row['favorite'])); self.path.setText(row['path']); self.desc.setPlainText((f"模型：{row['ai_model']}\n" if row['ai_model'] else 'AI 尚未分析\n')+self.description_text(row)+('\n错误：'+row['error']+row['ai_error'] if row['error'] or row['ai_error'] else ''))
    @staticmethod
    def description_text(row):
        try: return '\n'.join(f"{Window.duration(f['time'])} · {f['text']}" for f in json.loads(row['description'] or '[]'))
        except Exception: return row['description']
    def play(self):
        if not self.current or self.current['kind']!='video':return
        if self.software_preview:self.software_preview.close();self.software_preview=None;return
        from .preview import Preview
        try:
            self.player.stop();self.software_preview=Preview(self.current['path'],self.software_position);self.preview_frame_index=-1;self.preview.setCurrentWidget(self.image)
            self.seek.setRange(0,int(self.summary(self.current)['duration']*1000))
        except Exception as e:self.log(str(e))
    def seek_preview(self,milliseconds):
        if not self.current or self.current['kind']!='video':return
        playing=self.software_preview is not None
        if self.software_preview:self.software_preview.close()
        from .preview import Preview
        self.software_position=milliseconds/1000
        try:self.software_preview=Preview(self.current['path'],self.software_position);self.preview_frame_index=-1;self.software_pause_once=not playing
        except Exception as e:self.log(str(e));self.software_preview=None
    def draw_software_preview(self):
        if not self.software_preview:return
        frame,position,index,error=self.software_preview.frame()
        if frame and (index!=self.preview_frame_index or self.software_pause_once):
            self.preview_frame_index=index
            pix=QPixmap();pix.loadFromData(frame);self.image.setPixmap(pix.scaled(self.image.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation));self.preview.setCurrentWidget(self.image);self.software_position=position
            if not self.seek.isSliderDown():self.seek.setValue(int(position*1000))
            if self.software_pause_once:self.software_preview.close();self.software_preview=None;self.software_pause_once=False
        elif error:self.log('预览失败：'+error[:150]);self.software_preview.close();self.software_preview=None
    def open_file(self):
        if self.current:QDesktopServices.openUrl(QUrl.fromLocalFile(self.current['path']))
    def reveal(self):
        if not self.current:return
        p=self.current['path']
        if sys.platform=='darwin':subprocess.Popen(['open','-R',p])
        elif os.name=='nt':subprocess.Popen(['explorer','/select,',os.path.normpath(p)])
        else:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).parent)))
    def save(self):
        if not self.current:return
        parse=lambda s: list(dict.fromkeys(t.strip() for t in s.replace('，',',').split(',') if t.strip()))
        if self.worker and self.worker.isRunning():return self.log('请先暂停并停止后台分析，再编辑标签，避免模型覆盖修改')
        self.store.update(self.current['id'],ai_tags=json.dumps(parse(self.tags.text()),ensure_ascii=False),user_tags=json.dumps(parse(self.manual.text()),ensure_ascii=False),category=self.category.text().strip(),favorite=int(self.favorite.isChecked()),vector=None,vector_model=''); self.log('已保存到本地数据库 · 原素材未更改'); self.refresh()
    def toggle_view(self):
        is_grid=self.grid.viewMode()==QListWidget.ViewMode.IconMode
        self.grid.setViewMode(QListWidget.ViewMode.ListMode if is_grid else QListWidget.ViewMode.IconMode); self.grid.setGridSize(QSize() if is_grid else QSize(268,226)); self.grid.setIconSize(QSize(110,70) if is_grid else QSize(244,150)); self.layout_btn.setText('网格视图' if is_grid else '列表视图')
    def closeEvent(self,event):
        if (self.resolve_job and self.resolve_job.isRunning()) or (self.worker and self.worker.isRunning()) or (self.searcher and self.searcher.isRunning()) or any(j.isRunning() for j in self.model_jobs):
            if self.worker and self.worker.isRunning():self.stop_task()
            self.log('正在结束后台调用，完成后请关闭窗口'); event.ignore(); return
        if self.software_preview:self.software_preview.close()
        self.player.stop(); event.accept()

def main():
    app=QApplication(sys.argv); app.setApplicationName('FrameShelf'); app.setOrganizationName('FrameShelf'); window=Window(Store()); window.show();
    if sys.platform=='darwin' and Path('/Applications/FrameShelf Assistant.app').exists():subprocess.Popen(['open','-g','/Applications/FrameShelf Assistant.app','--args','--background'])
    sys.exit(app.exec())
if __name__=='__main__': main()
