import sys,json
from pathlib import Path
from PySide6.QtCore import Qt,QThread,Signal,QRectF,QTimer,QEvent,QSize
from PySide6.QtGui import QAction,QColor,QPen,QBrush,QFont,QPainter,QDesktopServices,QIcon
from PySide6.QtCore import QUrl
from PySide6.QtSvgWidgets import QGraphicsSvgItem,QSvgWidget
# assets/nxp-logo.svg is a local, non-distributed file (NXP trademark): it is
# used when present and left out of public exports; otherwise the neutral logo.
import paths
_ASSETS=paths.ASSETS
LOGO_PATH=_ASSETS / "nxp-logo.svg" if (_ASSETS / "nxp-logo.svg").is_file() else _ASSETS / "app-logo.svg"
# Window/Dock icon: always the square app icon (wide logos are squashed there).
ICON_PATH=_ASSETS / "app-icon.svg"
from PySide6.QtWidgets import *
from nxpdb import DEVICES,device_db,available_devices
import appversion
from canview import CanView
MAP_SOURCE="NXP S32K3XXRM rev 11 embedded IOMUX package tables"
from clockview import ClockView
from projectview import ProjectView
from systemview import SystemView
from homeview import HomeView
import boards, catalog, html, os
from PySide6.QtCore import QSettings
from PySide6.QtGui import QGuiApplication
from projectplan import export_plan
from codegen import generate as generate_code, collect as collect_code
import rtdcan
import rtdgen
import validation
from resourceview import ResourceView
from gpio_view import GpioView
from middlewareview import MiddlewareView,SecurityView
from serialview import SerialView
from i2cview import I2cView
import serialplan
from wakeupview import WakeupView
FEATURE_PAGES=("FATFS","HSE","MPU","WKPU")
import gpio_plan
import pin_interaction as pi
from ui_helpers import SYSTEM_PAGES,CATEGORY_ORDER
import clockplan, resources, middleware
from adcview import AdcView
import adcplan
from model import Database,PACKAGE,download_database,pin_key
from config import Config,offline_db,group,category,family,MODES,PARAMS,CHOICES,clocks,DEFAULT_CLOCK,pin_state,conflicting_peripherals
CACHE=Path.home()/'.s32pinstudio'/'headers'
class Worker(QThread):
    success=Signal(object); failure=Signal(str)
    def run(self):
        try:self.success.emit(download_database(CACHE))
        except Exception as e:self.failure.emit(str(e))

def user_settings():
    """Qt preferences (recent projects, guide at startup) under the current app name.

    Preferences saved by versions named "S32 Configuration Studio" are copied
    once, so renaming the application keeps them.
    """
    settings=QSettings('MCUConfigStudio','MCU Configuration Studio')
    if not settings.allKeys():
        old=QSettings('S32ConfigStudio','S32 Configuration Studio')
        for key in old.allKeys():settings.setValue(key,old.value(key))
        settings.sync()
    return settings
class PackageView(QGraphicsView):
    pinClicked=Signal(str,object)
    pinContextRequested=Signal(str,str,object)
    def __init__(self):
        super().__init__(); self.setScene(QGraphicsScene(self)); self.setRenderHint(QPainter.RenderHint.Antialiasing); self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag); self.setBackgroundBrush(QColor('white')); self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse); self.first=True
        self.blink_timer=QTimer(self); self.blink_timer.setInterval(500); self.blink_timer.timeout.connect(self.toggle_conflicts)
        self.blink_on=False; self.conflict_pads=[]; self.conflict_labels=[]
    def draw(self,p,selected=None,peripheral=None):
        s=self.scene(); s.clear(); s.setSceneRect(-260,-260,1320,1320)
        self.conflict_pads=[]; self.conflict_labels=[]; self.blink_on=False
        s.addRect(0,0,800,800,QPen(QColor('#384b59'),2),QBrush(QColor('#49545d')))
        s.addEllipse(20,20,19,19,QPen(Qt.PenStyle.NoPen),QBrush(QColor('#e8eef2')))
        def text(t,x,y,size=12,color='#203247',rotation=0,bold=False):
            it=s.addSimpleText(t,QFont('Arial',size,QFont.Weight.Bold if bold else QFont.Weight.Normal));it.setBrush(QBrush(QColor(color)));it.setPos(x,y);it.setRotation(rotation);return it
        logo=QGraphicsSvgItem(str(LOGO_PATH))
        logo.setScale(2.6);logo.setPos(400-93*2.6/2,255);s.addItem(logo)
        for t,y,z,col in [(p.device,392,36,'#ffffff'),('HDQFP172',452,24,'#ffffff'),('Cortex-M7',495,17,'#dceaf4')]:
            i=text(t,0,y,z,col,bold=True);i.setX(400-i.boundingRect().width()/2)
        candidates={r.pin for r in p.db.routes.values() if group(r)==peripheral}; bad={pin for pin,_ in p.issues()}; reverse={v:k for k,v in p.package_map.items()}
        for n in range(1,173):
            side,j=divmod(n-1,43); step=18; pos=13+j*step; pin=p.package_map.get(n); assigned=p.assignments.get(pin); r=p.db.routes.get(assigned); sig=r.signal if r else ''; label=p.labels.get(pin,''); editable=pin in p.db.by_pin
            if r and group(r)=='GPIO':sig='GPIO_'+gpio_plan.settings(p,pin)['direction']
            state=pin_state(p,pin,peripheral); color={'conflict':'#f5ae9f','assigned':'#60d878','candidate':'#a8ddf4','free':'#dce3e7','reserved':'#f1d992','unknown':'#e8ecee'}[state]; label_color='#b3261e' if state=='conflict' else '#186d36'
            pen=QPen(QColor('#2472aa' if pin and pin==selected else '#8998a1'),2 if pin and pin==selected else .65)
            if side==0: rect=QRectF(-68,pos,68,16); tx,ty=-72,pos-1; rot=0
            elif side==1: rect=QRectF(pos,800,16,68); tx,ty=pos+16,872; rot=90
            elif side==2: rect=QRectF(800,800-pos-16,68,16);tx,ty=872,800-pos-17;rot=0
            else: rect=QRectF(800-pos-16,-68,16,68);tx,ty=800-pos-17,-72;rot=-90
            it=s.addRect(rect,pen,QBrush(QColor(color)));it.setData(0,pin if editable else '');it.setData(1,state);it.setData(2,pi.PAD);it.setToolTip(f'Physical pin {n}: {pin or "Unknown — import package map"}\n{sig} {label}')
            if state=='conflict':self.conflict_pads.append(it);it.setToolTip(f'CONFLICT — {it.toolTip()}')
            # Pad ID is inside the lead, signal text outside.
            if side in (0,2):
                z=text(pin or str(n),rect.x()+3,rect.y()-1,9);z.setData(0,pin if editable else '');z.setData(2,pi.PAD)
            else:
                z=text(pin or str(n),rect.x()+15,rect.y()+3,9,rotation=90);z.setData(0,pin if editable else '');z.setData(2,pi.PAD)
            if assigned:
                z=text((label or sig)+('  •' if pin in p.locked else ''),tx,ty,10,label_color,rot);z.setData(0,pin);z.setData(2,pi.SIGNAL)
                if state=='conflict':self.conflict_labels.append(z)
                if side==0:z.setX(tx-z.boundingRect().width())
                z.setToolTip(f'{pin}: {sig}'+(f' — {label}' if label else '')+'\nRight-click to edit the assigned signal')
                # The whole label is clickable, including spaces between glyphs.
                hit=s.addRect(z.sceneBoundingRect(),QPen(Qt.PenStyle.NoPen),QBrush(QColor(0,0,0,0)));hit.setData(0,pin);hit.setData(2,pi.SIGNAL);hit.setToolTip(z.toolTip())
        unmapped=[x for x in p.assignments if x not in reverse]; text(f'{len(p.package_map)}/172 physical positions mapped',180,735,13,'#fff')
        if unmapped:text(f'{len(unmapped)} assigned logical pads not on this map',175,760,12,'#ffd69c')
        s.setSceneRect(s.itemsBoundingRect().adjusted(-45,-45,45,45));
        self.apply_conflict_style()
        if self.conflict_pads:
            if not self.blink_timer.isActive():self.blink_timer.start()
        elif self.blink_timer.isActive():self.blink_timer.stop()
        if self.first:self.fitInView(s.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio);self.first=False
    def toggle_conflicts(self):
        self.blink_on=not self.blink_on;self.apply_conflict_style()
    def apply_conflict_style(self):
        brush=QBrush(QColor('#ef4133' if self.blink_on else '#f5ae9f'));pen=QPen(QColor('#9b1308' if self.blink_on else '#8998a1'),2 if self.blink_on else .65)
        for it in self.conflict_pads:it.setBrush(brush);it.setPen(pen)
        color=QColor('#b71c0d' if self.blink_on else '#e0705f')
        for it in self.conflict_labels:it.setBrush(color)
    def fit(self):self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)
    def wheelEvent(self,e):
        # Trackpad two-finger scroll (including momentum) must never scale the package.
        super().wheelEvent(e)
    def viewportEvent(self,e):
        if e.type()==QEvent.Type.NativeGesture and e.gestureType() in (Qt.NativeGestureType.ZoomNativeGesture,Qt.NativeGestureType.SmartZoomNativeGesture):
            e.accept();return True
        return super().viewportEvent(e)
    def hit_pin(self,pos):
        for it in self.items(pos):
            pad=it.data(0);role=it.data(2)
            if pad and role in (pi.PAD,pi.SIGNAL):return pad,role
        return None,None
    def mousePressEvent(self,e):
        pad,role=self.hit_pin(e.position().toPoint())
        if e.button()==Qt.MouseButton.RightButton:
            # QContextMenuEvent is delivered separately, including native macOS secondary click.
            e.accept();return
        if pad and e.button()==Qt.MouseButton.LeftButton:
            self.pinClicked.emit(pad,None);e.accept();return
        super().mousePressEvent(e)
    def contextMenuEvent(self,e):
        pad,role=self.hit_pin(self.viewport().mapFromGlobal(e.globalPos()))
        if pad:self.pinContextRequested.emit(pad,role,e.globalPos())
        e.accept()

class Studio(QMainWindow):
    def __init__(self):
        super().__init__();self.resize(1500,920);self.setWindowTitle(appversion.title());self.setWindowIcon(QIcon(str(ICON_PATH)));self.path=None;self.dirty=False;self.worker=None;self.selected=None;self.selected_peripheral=None
        db=device_db(DEVICES[0])
        self.p=Config(db);self.build();self.refresh()
        # The app opens on Home. Headless runs (offscreen QPA, used by the smoke tests)
        # start in the workspace; S32_STUDIO_HOME=1/0 overrides either way.
        home=os.environ.get('S32_STUDIO_HOME')
        (self.show_home if (home=='1' if home in ('0','1') else QGuiApplication.platformName()!='offscreen') else self.show_workspace)()
    def button(self,t,fn):
        b=QPushButton(t);b.clicked.connect(fn);return b
    def header(self,t):
        l=QLabel(t);l.setObjectName('section');return l
    def build(self):
        root=QWidget();self.setCentralWidget(root);v=QVBoxLayout(root);v.setContentsMargins(0,0,0,0);v.setSpacing(0)
        top=QWidget();top.setObjectName('top');h=QHBoxLayout(top);h.setContentsMargins(12,6,12,6);brand=QLabel('MCU  /  Configuration Studio');brand.setObjectName('brand');h.addWidget(brand);logo=QSvgWidget(str(LOGO_PATH));logo.setFixedSize(93,32);h.insertWidget(0,logo);h.addStretch();self.build_header_actions(top,h);v.addWidget(top)
        nav=QWidget();nav.setObjectName('breadcrumb');nh=QHBoxLayout(nav);nh.setContentsMargins(12,3,12,3);self.crumb=QLabel('Home  ›  S32K344  ›  Untitled');self.crumb.setTextFormat(Qt.TextFormat.RichText);self.crumb.linkActivated.connect(lambda _:self.show_home());nh.addWidget(self.crumb);nh.addStretch();v.addWidget(nav)
        self.tabs=QTabWidget();self.tabs.setObjectName('mainTabs');self.tabs.setDocumentMode(True);self.tabs.tabBar().setExpanding(True);workspace=QWidget();body=QHBoxLayout(workspace);body.setContentsMargins(0,0,0,0);body.setSpacing(0)
        body.addWidget(self.tabs,1);self.workspace=workspace;self.stack=QStackedWidget();self.stack.setObjectName('pageStack');v.addWidget(self.stack,1)
        self.pinout_page=QWidget(self.tabs);pl=QVBoxLayout(self.pinout_page);pl.setContentsMargins(0,0,0,0);pl.setSpacing(0)
        self.banner=QLabel();self.banner.setObjectName('banner');pl.addWidget(self.banner)
        self.split=QSplitter(self.pinout_page);split=self.split;pl.addWidget(split,1);left=QWidget(split);l=QVBoxLayout(left);l.setContentsMargins(6,6,6,6);l.setSpacing(4);self.search=QLineEdit();self.search.setPlaceholderText('Search peripherals / middleware');self.search.textChanged.connect(self.refresh_tree);l.addWidget(self.search)
        sortbar=QHBoxLayout();self.sort_mode=QTabBar();self.sort_mode.setObjectName('categoryTabs');self.sort_mode.addTab('Categories');self.sort_mode.addTab('A → Z');sortbar.addWidget(self.sort_mode);sortbar.addStretch();l.addLayout(sortbar)
        self.tree=QTreeWidget();self.tree.setHeaderHidden(True);self.tree.setIndentation(13);self.tree.itemClicked.connect(self.tree_click);self.tree.itemDoubleClicked.connect(self.tree_enable);l.addWidget(self.tree);self.sort_mode.currentChanged.connect(self.refresh_tree);split.addWidget(left)
        self.config=QWidget(split);cl=QVBoxLayout(self.config);cl.setContentsMargins(0,0,0,0);cl.setSpacing(4);self.cfg_title=self.header('Mode and Configuration');self.cfg_title.setObjectName('configTitle');cl.addWidget(self.cfg_title)
        self.mode_section=self.header('Mode');cl.addWidget(self.mode_section);self.mode_area=QWidget(self.config);self.mode_area.setMaximumHeight(190);ml=QVBoxLayout(self.mode_area);ml.setContentsMargins(12,6,12,6);ml.setSpacing(4)
        self.mode=QComboBox();self.mode.currentTextChanged.connect(self.mode_change);ml.addWidget(self.mode);self.serial_options=QWidget();serial_layout=QHBoxLayout(self.serial_options);serial_layout.setContentsMargins(0,0,0,0);self.serial_label=QLabel();serial_layout.addWidget(self.serial_label);self.serial_option=QComboBox();serial_layout.addWidget(self.serial_option,1);self.serial_option.currentTextChanged.connect(self.serial_option_change);ml.addWidget(self.serial_options);self.serial_options.hide();self.activation=QCheckBox('Activated');self.activation.toggled.connect(self.activation_change);ml.addWidget(self.activation);self.enable_button=self.button('Enable / auto-assign pins',self.enable_selected);self.enable_button.hide();ml.addWidget(self.enable_button)
        self.adc_mode=QScrollArea();self.adc_mode.setWidgetResizable(True);self.adc_mode.setFrameShape(QFrame.Shape.NoFrame);self.adc_mode.setMinimumHeight(96);self.adc_mode.setMaximumHeight(155);ml.addWidget(self.adc_mode);self.cfg_status=QLabel();self.cfg_status.setWordWrap(True);self.cfg_status.setObjectName('cfgStatus');ml.addWidget(self.cfg_status);ml.addStretch();cl.addWidget(self.mode_area)
        cl.addWidget(self.header('Configuration'));rh=QHBoxLayout();rh.setContentsMargins(8,0,8,0);self.reset_button=self.button('Reset Configuration',self.reset_peripheral);rh.addWidget(self.reset_button);rh.addStretch();cl.addLayout(rh)
        self.cfg_navigation=QWidget();self.cfg_navigation.setObjectName('configurationNavigation');self.cfg_navigation_layout=QGridLayout(self.cfg_navigation);self.cfg_navigation_layout.setContentsMargins(0,0,0,2);self.cfg_navigation_layout.setSpacing(1);cl.addWidget(self.cfg_navigation)
        self.cfg_buttons={};self.cfg_tabs=QTabWidget();self.cfg_tabs.setObjectName('configTabs');self.cfg_tabs.tabBar().hide();self.cfg_tabs.currentChanged.connect(self.sync_config_buttons);cl.addWidget(self.cfg_tabs,1)
        self.param_page=QWidget();self.param_form=QFormLayout(self.param_page);self.cfg_tabs.addTab(self.param_page,'Parameter Settings')
        self.routes=QTableWidget(0,2);self.routes.setHorizontalHeaderLabels(['Signal','Pin / route']);self.routes.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);self.routes.verticalHeader().hide();self.cfg_tabs.addTab(self.routes,'Pin Settings')
        self.gpio_page=QWidget();gl=QFormLayout(self.gpio_page);self.pin_name=QLabel('Select a pad');gl.addRow('Pin',self.pin_name);self.pin_route=QComboBox();self.pin_route.currentIndexChanged.connect(self.pin_route_change);gl.addRow('Function',self.pin_route);self.pin_label=QLineEdit();self.pin_label.editingFinished.connect(self.pin_label_change);gl.addRow('User label',self.pin_label);self.pin_lock=QCheckBox('Locked');self.pin_lock.toggled.connect(self.pin_lock_change);gl.addRow(self.pin_lock)
        self.electrical={}
        for field,choices in [('Direction',['Input','Output','Alternate','Analog']),('Pull',['None','Up','Down']),('Initial level',['Low','High'])]:
            c=QComboBox();c.addItems(choices);c.currentTextChanged.connect(lambda val,f=field:self.electrical_change(f,val));self.electrical[field]=c;gl.addRow(field,c)
        self.cfg_tabs.addTab(self.gpio_page,'Pin Inspector');self.adc_pages={name:AdcView(self,name) for name in ('Parameters','Channels','DMA','Interrupts')}
        for name,adc_page in self.adc_pages.items():
            self.cfg_tabs.addTab(adc_page,{'Parameters':'Parameter Settings','Channels':'Channels','DMA':'Acquisition DMA','Interrupts':'Acquisition IRQ'}[name])
        self.can_page=CanView(self);self.cfg_tabs.addTab(self.can_page,'Parameter Settings')
        self.spi_page=SerialView(self,'LPSPI');self.uart_page=SerialView(self,'LPUART');self.cfg_tabs.addTab(self.spi_page,'Parameter Settings');self.cfg_tabs.addTab(self.uart_page,'Parameter Settings')
        self.i2c_page=I2cView(self);self.cfg_tabs.addTab(self.i2c_page,'Parameter Settings')
        self.constants_page=QWidget();co=QVBoxLayout(self.constants_page);co.setContentsMargins(6,6,6,6);self.constants=QTableWidget(0,2);self.constants.setHorizontalHeaderLabels(['Name','Value']);self.constants.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);self.constants.verticalHeader().hide();co.addWidget(self.constants,1);self.constants.itemChanged.connect(self.constants_changed);buttons=QHBoxLayout();buttons.addWidget(self.button('Add',self.add_constant));buttons.addWidget(self.button('Delete',self.delete_constant));buttons.addStretch();co.addLayout(buttons);self.cfg_tabs.addTab(self.constants_page,'User Constants')
        self.resource_view=ResourceView(self);self.cfg_tabs.addTab(self.resource_view.irq_page,'NVIC Settings');self.cfg_tabs.addTab(self.resource_view.dma_page,'DMA Settings');self.gpio_table=GpioView(self);self.cfg_tabs.addTab(self.gpio_table,'GPIO Settings');self.cfg_tabs.tabBar().setUsesScrollButtons(True)
        self.middleware_view=MiddlewareView(self);self.middleware_scroll=QScrollArea();self.middleware_scroll.setWidgetResizable(True);self.middleware_scroll.setFrameShape(QFrame.Shape.NoFrame);self.middleware_scroll.setWidget(self.middleware_view);self.cfg_tabs.addTab(self.middleware_scroll,'Parameter Settings')
        self.security_view=SecurityView(self);self.cfg_tabs.addTab(self.security_view,'Information')
        self.mode_area.layout().insertWidget(0,self.middleware_view.mode_widget);self.middleware_view.mode_widget.hide()
        self.security_mode=QLabel('Cortex-M7 · HSE / MPU · TrustZone unavailable');self.security_mode.setWordWrap(True);self.mode_area.layout().insertWidget(0,self.security_mode);self.security_mode.hide()
        self.wakeup_view=WakeupView(self);self.cfg_tabs.addTab(self.wakeup_view,'GPIO / Wake-up Settings');self.mode_area.layout().insertWidget(0,self.wakeup_view.mode_widget);self.wakeup_view.mode_widget.hide()
        split.addWidget(self.config)
        right=QWidget(split);rl=QVBoxLayout(right);rl.setContentsMargins(4,0,4,3);rl.setSpacing(4);self.viewtabs=QTabWidget();self.viewtabs.setObjectName('viewTabs');self.package=PackageView();self.package.pinClicked.connect(self.pin_menu);self.package.pinContextRequested.connect(self.pin_context_menu);self.viewtabs.addTab(self.package,'Pinout view');self.viewtabs.currentChanged.connect(lambda i:QTimer.singleShot(0,self.package.fit) if i==0 else None);self.logical=QTableWidget(0,3);self.logical.setHorizontalHeaderLabels(['Logical pad','Function','User label']);self.logical.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);self.logical.cellClicked.connect(self.logical_click);self.system_view=SystemView(self);self.viewtabs.addTab(self.system_view,'System view');self.viewtabs.currentChanged.connect(lambda i:self.system_view.refresh() if i==1 else None);self.viewtabs.addTab(self.logical,'Pad list');rl.addWidget(self.viewtabs,1)
        toolbar=QHBoxLayout();toolbar.addWidget(self.button('−',lambda:self.package.scale(.8,.8)));toolbar.addWidget(self.button('+',lambda:self.package.scale(1.25,1.25)));toolbar.addWidget(self.button('Fit',lambda:self.package.fit()));toolbar.addStretch();self.pin_search=QLineEdit();self.pin_search.setPlaceholderText('Find pad / signal');self.pin_search.returnPressed.connect(self.find_pin);toolbar.addWidget(self.pin_search,1);rl.addLayout(toolbar)
        options=QHBoxLayout();self.keep_placement=QCheckBox('Keep Current Signals Placement');self.keep_placement.setChecked(True);self.keep_placement.toggled.connect(self.placement_change);options.addWidget(self.keep_placement);options.addStretch();options.addWidget(self.button('Resolve conflicts',self.resolve_conflicts));rl.addLayout(options)
        legend=QLabel('● Assigned   ·   Available   ·   Reserved   ·   ✖ Conflict (blinking red)');legend.setStyleSheet('color:#48657a;font-size:11px;');rl.addWidget(legend);split.addWidget(right);left.setMinimumWidth(175);self.config.setMinimumWidth(370);right.setMinimumWidth(300);split.setSizes([260,470,770]);split.setStretchFactor(0,0);split.setStretchFactor(1,1);split.setStretchFactor(2,1);self.tabs.addTab(self.pinout_page,'Pinout & Configuration')
        self.build_clocks();self.build_project();self.build_tools();self.statusBar().showMessage('Ready')
        self.home=HomeView(self);self.stack.addWidget(self.home);self.stack.addWidget(self.workspace)
        self.build_menus()
        self.setStyleSheet(Path(__file__).with_name('studio.qss').read_text().replace('@ASSETS@',paths.ASSETS.as_posix()))
    def navigate(self,section):
        if section=='Home':self.show_home();return
        self.show_workspace()
        if section=='Project settings':self.tabs.setCurrentIndex(2);self.project_view.switch(0)
        elif section in ('Middleware','Security'):
            self.tabs.setCurrentIndex(0);self.select_component('FATFS' if section=='Middleware' else 'HSE')
        elif section=='Clock':self.tabs.setCurrentIndex(1)
        elif section=='Validation':self.tabs.setCurrentIndex(3)
        else:
            self.tabs.setCurrentIndex(0);self.viewtabs.setCurrentIndex(0)
            if section=='Peripherals':self.search.setFocus()
    def build_header_actions(self,top,h):
        # Header: read-only MCU chip, icon file actions, one primary
        # GENERATE CODE button.  The device combo stays as a hidden internal
        # control (used by the selectors and the GUI tests); it is not shown
        # because changing it silently starts a new project.
        self.device_combo=QComboBox(top);self.device_combo.addItems(available_devices());self.device_combo.currentTextChanged.connect(self.change_device);self.device_combo.hide()
        self.device_chip=QPushButton(top);self.device_chip.setObjectName('deviceChip');self.device_chip.setCursor(Qt.CursorShape.PointingHandCursor);self.device_chip.setToolTip('Target MCU — click to choose another MCU (starts a new project)');self.device_chip.clicked.connect(self.change_mcu);h.addWidget(self.device_chip);h.addSpacing(10)
        icons=paths.ASSETS/'icons'
        self.device_chip.setIcon(QIcon(str(icons/'chip.svg')));self.device_chip.setIconSize(QSize(16,16))
        def tool(name,icon,tip,fn):
            b=QToolButton(top);b.setObjectName(name);b.setIcon(QIcon(str(icons/icon)));b.setIconSize(QSize(20,20));b.setAutoRaise(True);b.setToolTip(tip);b.clicked.connect(fn);h.addWidget(b);return b
        self.open_button=tool('headerOpen','open.svg','Open project…  (Ctrl+O)',self.open)
        self.save_button=tool('headerSave','save.svg','Save project  (Ctrl+S)',self.save)
        self.more_button=QToolButton(top);self.more_button.setObjectName('headerMore');self.more_button.setIcon(QIcon(str(icons/'more.svg')));self.more_button.setIconSize(QSize(20,20));self.more_button.setAutoRaise(True);self.more_button.setToolTip('More project actions');self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_menu=QMenu(self.more_button);self.more_button.setMenu(self.more_menu);self.more_menu.aboutToShow.connect(lambda:self.fill_project_menu(self.more_menu,compact=True));h.addWidget(self.more_button);h.addSpacing(12)
        self.generate_button=QPushButton('GENERATE CODE',top);self.generate_button.setObjectName('generate');self.generate_button.setToolTip('Generate the firmware project  (Ctrl+G)');self.generate_button.clicked.connect(self.generate);h.addWidget(self.generate_button)
    def fill_project_menu(self,menu,compact=False):
        menu.clear()
        entries=[('Save As…','Ctrl+Shift+S',self.save_as),('New project…','Ctrl+N',self.new_project),None]
        if not compact:entries=[('New project…','Ctrl+N',self.new_project),('Open…','Ctrl+O',self.open),('Save','Ctrl+S',self.save),('Save As…','Ctrl+Shift+S',self.save_as),None]
        for entry in entries:
            if entry is None:menu.addSeparator();continue
            title,shortcut,fn=entry;action=menu.addAction(title);action.triggered.connect(fn)
            if shortcut and not compact:action.setShortcut(shortcut)
        recent=menu.addMenu('Open Recent');paths=self.recent_projects()
        for path in paths:recent.addAction(Path(path).name).triggered.connect(lambda checked=False,f=path:self.open_path(f))
        if not paths:recent.addAction('No recent projects').setEnabled(False)
        menu.addSeparator()
        for title,fn in [('Change MCU…',self.change_mcu),('Add MCU…',self.add_mcu),('Start from board…',self.select_board),('Export configuration (JSON / CSV)…',self.export)]:menu.addAction(title).triggered.connect(fn)
        if not compact:
            menu.addSeparator();action=menu.addAction('Generate code');action.setShortcut('Ctrl+G');action.triggered.connect(self.generate)
    def refresh_header(self):
        imported=self.p.device not in DEVICES
        self.device_chip.setText(self.p.device+'  ·  HDQFP172'+(' · Pin configuration only' if imported else '')+'  ▾')
        self.device_chip.setToolTip('Imported NXP pin and resource data. Clock/peripheral planning is unverified; firmware generation is unavailable.' if imported else 'Change MCU')
        self.save_button.setToolTip(('Save project  (Ctrl+S)\n'+str(self.path)) if self.path else 'Save project…  (Ctrl+S)')
    def change_mcu(self):
        # Changing the target MCU discards the routed configuration: say so first.
        configured=bool(self.p.assignments or any(m!='Disabled' for m in self.p.modes.values()))
        if configured and QMessageBox.question(self,'Change MCU','Changing the MCU starts a new, empty project. Pins, peripherals and clock settings of "'+self.p.name+'" are not carried over.'+('\n\nUnsaved changes will be lost.' if self.dirty else '')+'\n\nContinue?')!=QMessageBox.StandardButton.Yes:return False
        if self.select_device(new_project=True,confirmed=configured):self.show_workspace();return True
        return False
    def new_project(self):
        # A new project starts from the Home page (MCU or board).
        self.show_home()
    def save_as(self):
        f,_=QFileDialog.getSaveFileName(self,'Save project as',self.path or (self.p.name or 'project')+'.s32.json','S32 project (*.json)')
        if f:
            try:self.p.save(f);self.path=f;self.dirty=False;self.add_recent(f);self.refresh_status()
            except Exception as e:self.error(e)
    def build_menus(self):
        # Filled at build time so its shortcuts (Ctrl+N/O/S/Shift+S/G) work before the
        # menu is ever opened; refreshed on open for the recent-project list.
        project=self.menuBar().addMenu('File');self.file_menu=project;self.fill_project_menu(project);project.aboutToShow.connect(lambda:self.fill_project_menu(project))
        view=self.menuBar().addMenu('Window')
        for title in ('Home','Project settings','Pinout','Clock','Peripherals','Middleware','Security','Validation'):
            view.addAction(title).triggered.connect(lambda checked=False,t=title:self.navigate(t))
        view.addSeparator();view.addAction('Fit pinout').triggered.connect(self.package.fit)
        help_menu=self.menuBar().addMenu('Help')
        help_menu.addAction('Getting Started…').triggered.connect(lambda:self.show_getting_started())
        help_menu.addAction('NXP S32K3 documentation').triggered.connect(lambda:QDesktopServices.openUrl(QUrl('https://www.nxp.com/S32K3')))
        help_menu.addSeparator()
        help_menu.addAction('License and Disclaimer…').triggered.connect(self.show_legal)
        help_menu.addAction('Third-party Notices…').triggered.connect(lambda:self.show_document('Third-party notices','THIRD_PARTY_NOTICES.md'))
        help_menu.addSeparator()
        help_menu.addAction('About').triggered.connect(lambda:QMessageBox.about(self,appversion.APP_NAME,
            'Independent, unofficial configuration tool for NXP S32K3 MCUs.\n'
            'Not affiliated with or endorsed by NXP.\n\n'
            'Generated RTD configuration code is not validated or supported by NXP and '
            'may differ from the output of the NXP configuration tools (S32 Design Studio '
            'Config Tools, EB tresos). For production and functional-safety projects use '
            'the official NXP tools.\n\n'
            'MIT License — provided "AS IS", without warranty of any kind. Generated '
            'configurations and firmware are not hardware-validated and not qualified '
            'for safety-critical use. See Help › License and Disclaimer.\n\n'+appversion.details()))
    def show_getting_started(self,start=None):
        # Setup guide (welcomeview.py); its checkbox stores showGettingStarted.
        from welcomeview import WelcomeDialog
        WelcomeDialog(self,self.settings(),start).exec()
    def show_document(self,title,*names):
        # Read-only viewer for the legal files shipped with the application.
        root=paths.ROOT;parts=[]
        for name in names:
            path=root/name
            parts.append(path.read_text() if path.is_file() else '('+name+' not found)')
        dialog=QDialog(self);dialog.setWindowTitle(title);dialog.resize(760,620);layout=QVBoxLayout(dialog)
        view=QTextBrowser(dialog);view.setObjectName('legalText');view.setOpenExternalLinks(True);view.setMarkdown('\n\n---\n\n'.join(parts));layout.addWidget(view)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close,dialog);buttons.rejected.connect(dialog.reject);buttons.accepted.connect(dialog.accept);layout.addWidget(buttons);dialog.exec()
    def legal_text(self):
        readme=(paths.ROOT/'README.md').read_text()
        start=readme.find('## Disclaimer')
        return readme[start:].strip() if start>=0 else ''
    def show_legal(self):
        root=paths.ROOT
        dialog=QDialog(self);dialog.setWindowTitle('License and Disclaimer');dialog.resize(760,620);layout=QVBoxLayout(dialog)
        view=QTextBrowser(dialog);view.setObjectName('legalText');view.setOpenExternalLinks(True)
        license_text=(root/'LICENSE').read_text() if (root/'LICENSE').is_file() else 'LICENSE not found'
        view.setMarkdown(self.legal_text()+'\n\n---\n\n## License\n\n```\n'+license_text+'\n```');layout.addWidget(view)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close,dialog);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);dialog.exec()
    def refresh_constants(self,per):
        self.constants.blockSignals(True);items=self.p.params.get(per,{}).get('User constants',[]);self.constants.setRowCount(len(items))
        for i,item in enumerate(items):
            for j,key in enumerate(('name','value')):self.constants.setItem(i,j,QTableWidgetItem(str(item.get(key,''))))
        self.constants.blockSignals(False)
    def constants_changed(self,*_):
        per=self.selected_peripheral
        if not per or per in SYSTEM_PAGES:return
        items=[]
        for i in range(self.constants.rowCount()):
            items.append({key:self.constants.item(i,j).text() if self.constants.item(i,j) else '' for j,key in enumerate(('name','value'))})
        self.p.params.setdefault(per,{})['User constants']=items;self.dirty=True;self.refresh_status()
    def add_constant(self):
        if not self.selected_peripheral:return
        i=self.constants.rowCount();self.constants.blockSignals(True);self.constants.insertRow(i);self.constants.setItem(i,0,QTableWidgetItem(''));self.constants.setItem(i,1,QTableWidgetItem(''));self.constants.blockSignals(False);self.constants_changed();self.constants.editItem(self.constants.item(i,0))
    def delete_constant(self):
        i=self.constants.currentRow()
        if i>=0:self.constants.removeRow(i);self.constants_changed()
    def find_pin(self):
        q=self.pin_search.text().strip().casefold()
        if not q:return
        for pad in sorted(self.p.db.by_pin,key=pin_key):
            n=self.p.assignments.get(pad);r=self.p.db.routes.get(n)
            if q in (pad+' '+(r.signal if r else '')+' '+self.p.labels.get(pad,'')).casefold():
                self.select_pin(pad);return
        self.statusBar().showMessage('No matching pad',3000)
    def activation_change(self,on):
        per=self.selected_peripheral
        if not per:return
        if on:self.enable_selected()
        else:self.mode_change('Disabled')
    def reset_peripheral(self):
        per=self.selected_peripheral
        if not per or per in SYSTEM_PAGES:return
        if QMessageBox.question(self,'Reset Configuration','Reset parameters and release unlocked pins for '+per+'?')!=QMessageBox.StandardButton.Yes:return
        self.p.params.pop(per,None);self.p.set_mode(per,'Disabled');self.changed();self.refresh_config()
    def adc_toggle(self,per,signal,on):
        if self.selected_peripheral!=per:return
        try:
            if on:
                candidates=[r for r in adcplan.routes(self.p,per) if r.logical_signal==signal and r.pin not in self.p.assignments and r.pin not in self.p.locked]
                if not candidates:raise ValueError('No free pad for '+signal)
                adcplan.set_channel(self.p,per,signal,candidates[0].name)
            else:adcplan.set_channel(self.p,per,signal,None)
        except Exception as e:self.error(e)
        self.changed();self.refresh_config()
    def refresh_adc_mode(self,per):
        w=QWidget();l=QVBoxLayout(w);l.setContentsMargins(0,2,0,2);l.setSpacing(3);l.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        active={s:r for s,r in adcplan.sequence(self.p,per)}
        for signal in sorted({r.logical_signal for r in adcplan.routes(self.p,per)}):
            b=QCheckBox(signal+(('   ('+active[signal].pin+')') if signal in active else ''));b.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect,True);b.setFixedHeight(24);b.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Fixed);b.setChecked(signal in active);b.toggled.connect(lambda v,s=signal,p=per:QTimer.singleShot(0,lambda:self.adc_toggle(p,s,v)));l.addWidget(b)
        l.addStretch();self.adc_mode.setWidget(w)
    def build_clocks(self):
        w=QWidget();l=QVBoxLayout(w);bar=QHBoxLayout();bar.addWidget(self.header('Clock Configuration'));bar.addStretch();bar.addWidget(self.button('−',lambda:self.clock_view.scale(.8,.8)));bar.addWidget(self.button('+',lambda:self.clock_view.scale(1.25,1.25)));bar.addWidget(self.button('Fit width',lambda:self.clock_view.fit()));bar.addWidget(self.button('Reset',self.reset_clock));bar.addWidget(QLabel('Core target'));self.clock_target=QSpinBox();self.clock_target.setObjectName('clockTarget');self.clock_target.setRange(48,320);self.clock_target.setValue(160);self.clock_target.setSuffix(' MHz');self.clock_target.setToolTip('PLL-based core frequency for automatic resolution');bar.addWidget(self.clock_target);self.clock_resolve=self.button('Resolve with PLL',self.resolve_clock);self.clock_resolve.setObjectName('clockResolve');bar.addWidget(self.clock_resolve);self.clock_search=QLineEdit();self.clock_search.setPlaceholderText('Find clock');self.clock_search.setMaximumWidth(180);self.clock_matches=QLabel('0 matches');self.clock_search.textChanged.connect(lambda t:self.clock_matches.setText(str(self.clock_view.search(t))+' matches'));bar.addWidget(self.clock_search);bar.addWidget(self.clock_matches);l.addLayout(bar)
        self.clock_widgets={};self.clock_results={};self.clock_view=ClockView(self);l.addWidget(self.clock_view,1);self.clock_note=QLabel();self.clock_note.setWordWrap(True);l.addWidget(self.clock_note);self.tabs.addTab(w,'Clock Configuration');self.tabs.currentChanged.connect(lambda i:QTimer.singleShot(0,self.clock_view.fit) if i==1 else None)
    def build_project(self):
        self.project_view=ProjectView(self);self.tabs.addTab(self.project_view,'Project Manager')
        self.tabs.currentChanged.connect(lambda i:self.project_view.refresh() if i==2 else None)
    def select_component(self,per):
        self.show_workspace();self.tabs.setCurrentIndex(0)
        if per=='Clocking':self.tabs.setCurrentIndex(1);return
        if per=='Cortex-M7':self.tabs.setCurrentIndex(3);return
        self.search.clear()
        for item in self.tree.findItems('*',Qt.MatchFlag.MatchWildcard|Qt.MatchFlag.MatchRecursive,0):
            if item.data(0,Qt.ItemDataRole.UserRole)==per:
                if item.parent():item.parent().setExpanded(True)
                self.tree.setCurrentItem(item);self.tree.scrollToItem(item);self.tree_click(item,0);return
    def build_tools(self):
        w=QWidget();l=QVBoxLayout(w);l.addWidget(self.header('Device database and validation'))
        for text,fn in [('Export configuration (JSON / CSV)',self.export)]:l.addWidget(self.button(text,fn))
        self.report=QPlainTextEdit();self.report.setReadOnly(True);l.addWidget(self.report,1);self.tabs.addTab(w,'Tools')
    def refresh(self):
        self.device_combo.blockSignals(True);self.device_combo.setCurrentText(self.p.device);self.device_combo.blockSignals(False);self.project_target.setText(self.p.device+' · HDQFP172');self.banner.setText(f'{"Imported package routes" if self.p.db.complete else "LIMITED OFFLINE DATABASE"}  ·  {len(self.p.db.by_pin)} logical pads  ·  {len(self.p.db.routes)} routes  ·  {len(self.p.package_map)}/172 physical positions from NXP IOMUX rev 11.')
        self.keep_placement.blockSignals(True);self.keep_placement.setChecked(self.p.keep_current);self.keep_placement.blockSignals(False);self.refresh_tree();self.refresh_views();self.refresh_config();self.refresh_pin();self.refresh_clock()
        for x,t in [(self.project_name,self.p.name),(self.notes,self.p.notes)]:
            x.blockSignals(True);x.setText(t) if isinstance(x,QLineEdit) else x.setPlainText(t);x.blockSignals(False)
        self.project_view.refresh()
    def refresh_tree(self,*_):
        if self.viewtabs.currentIndex()==1:self.system_view.refresh()
        q=self.search.text().lower();expanded={self.tree.topLevelItem(i).text(0):self.tree.topLevelItem(i).isExpanded() for i in range(self.tree.topLevelItemCount())};self.tree.clear();cats={};conflicts=conflicting_peripherals(self.p)
        pers=set(self.p.instances())|set(SYSTEM_PAGES)|set(FEATURE_PAGES)
        def component_category(per):return 'Middleware and Software Packs' if per=='FATFS' else 'Power and Thermal' if per=='WKPU' else 'Security' if per in ('HSE','MPU') else 'System Core' if per in SYSTEM_PAGES else category(per)
        ordered=sorted(pers,key=lambda per:(CATEGORY_ORDER.index(component_category(per)),per))
        for per in (sorted(pers) if self.sort_mode.currentIndex()==1 else ordered):
            rs=[r for r in self.p.db.routes.values() if group(r)==per]
            if q and q not in per.lower() and not any(q in r.name.lower() for r in rs):continue
            c=component_category(per)
            if self.sort_mode.currentIndex()==1:parent=self.tree
            else:
                if c not in cats:
                    cats[c]=QTreeWidgetItem(self.tree,[c]);font=cats[c].font(0);font.setBold(True);cats[c].setFont(0,font)
                    cats[c].setFlags(cats[c].flags()&~Qt.ItemFlag.ItemIsSelectable)
                    cats[c].setExpanded(bool(q) or expanded.get(c,c in ('System Core','Connectivity')))
                parent=cats[c]
            enabled=self.p.modes.get(per,'Disabled')!='Disabled' or any(n in self.p.assignments.values() for n in [r.name for r in rs]);missing=self.p.missing(per)
            if per=='FATFS':
                enabled=middleware.settings(self.p)['enabled'];missing=middleware.validate(self.p) if enabled else []
            if per=='DMA':enabled=bool(self.p.dma)
            if per=='NVIC':enabled=bool(self.p.irq)
            if per=='GPIO':enabled=bool(self.p.assignments)
            bad=conflicts.get(per,[]);marker='✖  ' if bad else '⚠  ' if missing else '✓  ' if enabled else '   '
            item=QTreeWidgetItem(parent,[marker+per]);item.setData(0,Qt.ItemDataRole.UserRole,per)
            if bad:
                item.setForeground(0,QColor('#b3261e'));font=item.font(0);font.setBold(True);item.setFont(0,font)
                item.setToolTip(0,'Pin conflict on '+', '.join(bad)+'\nConflicting pads blink red on the pinout view.')
            elif enabled:item.setForeground(0,QColor('#b61969' if missing else '#16844d'))
            if missing and not bad:item.setToolTip(0,('Configuration issues: ' if per=='FATFS' else 'Unrouted signals: ')+', '.join(missing))
            if self.selected_peripheral==per:self.tree.setCurrentItem(item)
    def tree_click(self,item,col):
        p=item.data(0,Qt.ItemDataRole.UserRole)
        if p:
            self.selected_peripheral=p;self.refresh_config(select_default=True);self.package.draw(self.p,self.selected,p)
    def tree_enable(self,item,col):
        if item.data(0,Qt.ItemDataRole.UserRole) not in FEATURE_PAGES:self.enable_selected()
    def enable_selected(self):
        p=self.selected_peripheral
        if not p or p in SYSTEM_PAGES or p in FEATURE_PAGES:return
        modes=MODES.get(family(p),{'Disabled':(),'Manual pin routing':()})
        mode=next((m for m in modes if m!='Disabled'),None)
        if mode:self.mode_change(mode)
    def placement_change(self,keep):
        self.p.keep_current=keep;self.dirty=True;self.refresh_status()
    def resolve_conflicts(self):
        old=self.p.assignments.copy()
        result=self.p.optimize_routes()
        if not result.ok:
            summary,_,details=result.reason.partition('\n')
            dialog=QMessageBox(self);dialog.setWindowTitle('Pin routing conflicts')
            dialog.setIcon(QMessageBox.Icon.Warning);dialog.setText(summary)
            dialog.setInformativeText('Review the blocking signals and pin constraints in Show Details. Existing assignments have been preserved.')
            if details.strip():dialog.setDetailedText(details.strip())
            dialog.exec();return
        changes=sum(old.get(p)!=n for p,n in self.p.assignments.items())
        self.changed();self.refresh_config();self.refresh_pin()
        self.statusBar().showMessage(f'Routing resolved: {changes} new or relocated assignments',5000)
    def select_device(self,new_project=False,confirmed=False):
        # MCU selector: text search plus minimum peripheral counts,
        # all derived from the imported NXP device databases (catalog.py).
        dialog=QDialog(self);dialog.setWindowTitle('MCU Selector');dialog.resize(980,480)
        layout=QVBoxLayout(dialog);layout.addWidget(self.header('Select an NXP S32K3 microcontroller'))
        search=QLineEdit(dialog);search.setObjectName('mcuSearch');search.setPlaceholderText('Search by device, package, core or peripheral (e.g. "gmac")');layout.addWidget(search)
        filters=QHBoxLayout();filters.addWidget(QLabel('Minimum instances:'));minimum={}
        for name in ('CAN','LPUART','LPSPI','LPI2C','ADC'):
            box=QSpinBox(dialog);box.setObjectName('mcuMin'+name);box.setRange(0,16);box.setPrefix(name+' ≥ ');minimum[name]=box;filters.addWidget(box)
        filters.addStretch();layout.addLayout(filters)
        columns=['Part number','Core','Max core (MHz)','Package','Routed pads','CAN','LPUART','LPSPI','LPI2C','ADC','eMIOS','Ethernet']
        table=QTableWidget(0,len(columns),dialog);table.setObjectName('mcuTable');table.setHorizontalHeaderLabels(columns);table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);table.horizontalHeader().setStretchLastSection(True);table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection);table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);table.verticalHeader().hide();layout.addWidget(table,1)
        def populate(*_):
            rows=catalog.devices(search.text(),{name:box.value() for name,box in minimum.items()})
            table.setRowCount(len(rows))
            for i,info in enumerate(rows):
                c=info['counts'];values=[info['device'],info['core'],str(info['core_mhz'] or '—'),info['package'],str(info['gpio_pads']),*(str(c[n]) for n in ('CAN','LPUART','LPSPI','LPI2C','ADC','eMIOS')),'EMAC' if c['EMAC'] else 'GMAC' if c['GMAC'] else '—']
                for j,value in enumerate(values):table.setItem(i,j,QTableWidgetItem(value))
            if rows:table.selectRow(0)
        search.textChanged.connect(populate)
        for box in minimum.values():box.valueChanged.connect(populate)
        populate();note=QLabel('Only devices with imported NXP package databases are listed. Counts are pad-routable instances from the IOMUX data. Added MCUs support pin configuration; clock/peripheral models and firmware generation require device-specific support.');note.setWordWrap(True);layout.addWidget(note)
        add=QPushButton('Add MCU…',dialog);add.setObjectName('addMcu');add.clicked.connect(lambda: populate() if self.add_mcu() else None);layout.addWidget(add)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel,dialog);buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Start project' if new_project else 'Select');buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);table.cellDoubleClicked.connect(lambda *_:dialog.accept())
        if dialog.exec()!=QDialog.DialogCode.Accepted or table.currentRow()<0:return False
        device=table.item(table.currentRow(),0).text()
        if new_project:
            if not confirmed and not self.confirm():return False
            self.p=Config(device_db(device));self.p.device=device;self.path=None;self.dirty=False;self.selected=None;self.selected_peripheral=None
            self.device_combo.blockSignals(True);self.device_combo.setCurrentText(device);self.device_combo.blockSignals(False);self.refresh();return True
        self.change_device(device);return self.p.device==device
    def change_device(self,device):
        if device==self.p.device:return
        if not self.confirm():
            self.device_combo.blockSignals(True);self.device_combo.setCurrentText(self.p.device);self.device_combo.blockSignals(False);return
        self.p=Config(device_db(device));self.p.device=device;self.path=None;self.selected=None;self.selected_peripheral=None;self.dirty=True;self.refresh();self.show_workspace()
    def add_mcu(self):
        pdf,_=QFileDialog.getOpenFileName(self,'Add MCU — select your NXP S32K3XX reference manual','','NXP reference manual (*.pdf)')
        if not pdf:return False
        try:
            import nxpimport,mcusupport
            devices=[d for d in nxpimport.available_devices(pdf) if d not in available_devices()]
            if not devices:raise ValueError('No new S32K3xx devices found in the IOMUX attachments of this manual.')
            device,ok=QInputDialog.getItem(self,'Add MCU','Device from the NXP manual (HDQFP172 required):',devices,0,False)
            if not ok:return False
            mcusupport.install(pdf,device)
            catalog.device_info.cache_clear()
            self.device_combo.blockSignals(True)
            self.device_combo.clear();self.device_combo.addItems(available_devices());self.device_combo.setCurrentText(self.p.device)
            self.device_combo.blockSignals(False)
            self.home.refresh()
            QMessageBox.information(self,'MCU added',device+' is now available in the MCU Selector. Your current project has not changed.\n\nImported: IOMUX, pad masks, DMA and interrupt tables for HDQFP172. Clock/peripheral planning is not verified for this MCU; firmware generation requires a device-specific backend.')
            return True
        except ImportError as e:self.error('Install importer dependencies with: python -m pip install -r requirements-tools.txt\n'+str(e))
        except Exception as e:self.error(e)
        return False
    def refresh_config(self,select_default=False):
        self.serial_options.hide()
        self.wakeup_view.mode_widget.setVisible(self.selected_peripheral=='WKPU')
        feature=self.selected_peripheral in FEATURE_PAGES
        self.middleware_view.mode_widget.setVisible(self.selected_peripheral=='FATFS')
        self.security_mode.setVisible(self.selected_peripheral in ('HSE','MPU'))
        if feature:
            self.cfg_title.setText(self.selected_peripheral+' Mode and Configuration')
            for widget in (self.mode,self.activation,self.adc_mode,self.cfg_status):widget.hide()
            self.reset_button.setEnabled(False);self.mode_area.setMaximumHeight(220 if self.selected_peripheral=='WKPU' else 140)
            page=self.middleware_scroll if self.selected_peripheral=='FATFS' else self.wakeup_view if self.selected_peripheral=='WKPU' else self.security_view
            self.middleware_view.refresh() if self.selected_peripheral=='FATFS' else self.wakeup_view.refresh() if self.selected_peripheral=='WKPU' else self.security_view.refresh()
            for i in range(self.cfg_tabs.count()):self.cfg_tabs.setTabVisible(i,self.cfg_tabs.widget(i) is page)
            self.cfg_tabs.setCurrentWidget(page);self.rebuild_config_buttons();return
        self.cfg_status.show()
        p=self.selected_peripheral;old=self.cfg_tabs.currentWidget();is_adc=bool(p and family(p)=='ADC');is_can=bool(p and family(p)=='CAN');system=p in SYSTEM_PAGES;is_spi=family(p or '')=='LPSPI';is_uart=family(p or '')=='LPUART';is_i2c=family(p or '')=='LPI2C'
        self.cfg_title.setText((p+' Mode and Configuration') if p else 'Mode and Configuration')
        self.mode.blockSignals(True);self.mode.clear();self.mode.addItems(list(MODES.get(family(p or ''),{'Disabled':(),'Manual pin routing':()})));self.mode.setCurrentText(self.p.modes.get(p,'Disabled'));self.mode.blockSignals(False)
        self.mode.setVisible(bool(p) and not (system or is_can or is_adc));self.activation.blockSignals(True);self.activation.setChecked(bool(p and self.p.modes.get(p,'Disabled')!='Disabled'));self.activation.setVisible(is_can);self.activation.blockSignals(False);self.adc_mode.setVisible(is_adc)
        if is_spi or is_uart:
            if is_uart:
                self.mode.blockSignals(True);self.mode.clear();self.mode.addItems(['Disabled','Asynchronous']);self.mode.setCurrentText('Asynchronous' if self.p.modes.get(p,'Disabled')!='Disabled' else 'Disabled');self.mode.blockSignals(False)
            self.serial_options.show();self.serial_option.blockSignals(True);self.serial_option.clear()
            self.serial_label.setText('Hardware PCS signal' if is_spi else 'Hardware flow control')
            self.serial_option.addItems(['Disabled','Enabled'] if is_spi else ['Disabled','RTS / CTS'])
            self.serial_option.setCurrentIndex(int(serialplan.settings(self.p,p)['Chip select']=='Hardware PCS') if is_spi else int(self.p.modes.get(p)=='Hardware flow control'))
            self.serial_option.setEnabled(self.p.modes.get(p,'Disabled')!='Disabled' and (is_spi or all(self.p.candidates(p,s) for s in ('RTS','CTS'))));self.serial_option.blockSignals(False)
            (self.spi_page if is_spi else self.uart_page).refresh(p)
        if is_i2c:self.i2c_page.refresh(p)
        if is_adc:self.refresh_adc_mode(p)
        self.mode_area.setMaximumHeight(190 if is_adc else 150 if (is_spi or is_uart) else 100);self.reset_button.setEnabled(bool(p and not system));self.cfg_status.setText('Select a peripheral to configure.' if not p else '')
        while self.param_form.rowCount():self.param_form.removeRow(0)
        self.routes.setRowCount(0)
        if is_adc:
            for page in self.adc_pages.values():page.refresh(p)
        if is_can:self.can_page.refresh(p)
        self.resource_view.set_context(p);self.gpio_table.refresh(p);self.refresh_constants(p)
        if p=='DMA':visible=[self.resource_view.dma_page]
        elif p=='NVIC':visible=[self.resource_view.irq_page]
        elif p=='GPIO':visible=[self.gpio_table,self.gpio_page]
        elif is_adc:visible=[self.adc_pages['Parameters'],self.adc_pages['Channels'],self.constants_page,self.resource_view.irq_page,self.resource_view.dma_page,self.gpio_table,self.adc_pages['DMA'],self.adc_pages['Interrupts'],self.gpio_page]
        elif is_i2c:visible=[self.i2c_page,self.constants_page,self.resource_view.irq_page,self.resource_view.dma_page,self.gpio_table,self.routes,self.gpio_page]
        elif is_spi or is_uart:visible=[self.spi_page if is_spi else self.uart_page,self.constants_page,self.resource_view.irq_page,self.resource_view.dma_page,self.gpio_table,self.routes,self.gpio_page]
        elif is_can:visible=[self.can_page,self.constants_page,self.resource_view.irq_page,self.gpio_table,self.resource_view.dma_page,self.routes,self.gpio_page]
        elif p:visible=[self.param_page,self.routes,self.constants_page,self.resource_view.irq_page,self.resource_view.dma_page,self.gpio_table,self.gpio_page]
        else:visible=[self.param_page,self.gpio_page]
        for i,widget in enumerate(visible):
            current=self.cfg_tabs.indexOf(widget)
            if current!=i:self.cfg_tabs.tabBar().moveTab(current,i)
        for i in range(self.cfg_tabs.count()):self.cfg_tabs.setTabVisible(i,self.cfg_tabs.widget(i) in visible)
        self.cfg_tabs.setCurrentWidget(old if old in visible and not select_default else visible[0])
        self.rebuild_config_buttons()
        if not p or system:return
        missing=self.p.missing(p);assigned=[pin+' → '+self.p.db.routes[n].logical_signal for pin,n in self.p.assignments.items() if group(self.p.db.routes[n])==p];self.cfg_status.setText(('Missing: '+', '.join(missing)+' · '+self.p.routing_message.split('\n',1)[0]+'\n' if missing else '')+('Assigned: '+', '.join(assigned) if assigned else 'No signals assigned.'))
        self.cfg_status.setToolTip(self.p.routing_message if missing else '')
        if is_adc:return
        if not (is_can or is_spi or is_uart or is_i2c):
            for k,default in PARAMS.get(family(p),{}).items():
                val=self.p.params.get(p,{}).get(k,default)
                if isinstance(default,bool):a=QCheckBox();a.setChecked(val);a.toggled.connect(lambda v,k=k,p=p:self.param_change(p,k,v))
                elif isinstance(default,int):a=QSpinBox();a.setRange(1,100000000);a.setValue(val);a.valueChanged.connect(lambda v,k=k,p=p:self.param_change(p,k,v))
                else:a=QComboBox();a.addItems(CHOICES.get(k,[default]));a.setCurrentText(str(val));a.currentTextChanged.connect(lambda v,k=k,p=p:self.param_change(p,k,v))
                self.param_form.addRow(k,a)
        rs=[r for r in self.p.db.routes.values() if group(r)==p];signals=sorted({r.logical_signal for r in rs});self.routes.setRowCount(len(signals))
        for i,sig in enumerate(signals):
            self.routes.setItem(i,0,QTableWidgetItem(sig));c=QComboBox();c.addItem('Not routed',None)
            for r in sorted([r for r in rs if r.logical_signal==sig],key=lambda r:pin_key(r.pin)):
                c.addItem(r.pin+' / '+r.signal,r.name)
                if self.p.assignments.get(r.pin)==r.name:c.setCurrentIndex(c.count()-1)
            c.currentIndexChanged.connect(lambda _,c=c,s=sig:self.queue_route(s,c.currentData()));self.routes.setCellWidget(i,1,c)
    def sync_config_buttons(self,*_):
        for page,button in self.cfg_buttons.items():button.setChecked(self.cfg_tabs.currentWidget() is page)
    def rebuild_config_buttons(self):
        while self.cfg_navigation_layout.count():
            item=self.cfg_navigation_layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.cfg_buttons={}
        visible=[(self.cfg_tabs.tabText(i),self.cfg_tabs.widget(i)) for i in range(self.cfg_tabs.count()) if self.cfg_tabs.isTabVisible(i)]
        primary=sorted([item for item in visible if item[0] in ('NVIC Settings','DMA Settings','GPIO Settings')],key=lambda item:('NVIC Settings','DMA Settings','GPIO Settings').index(item[0]))
        parameters=[item for item in visible if item[0] in ('Parameter Settings','User Constants')]
        extra=[item for item in visible if item not in primary and item not in parameters]
        row=0
        for items in (primary,parameters,extra):
            for start in range(0,len(items),3):
                chunk=items[start:start+3];span=6//len(chunk)
                for col,(title,page) in enumerate(chunk):
                    b=QPushButton(title);b.setObjectName('configurationTab');b.setCheckable(True);b.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed);b.setToolTip(title);b.clicked.connect(lambda checked=False,p=page:self.cfg_tabs.setCurrentWidget(p));self.cfg_buttons[page]=b
                    self.cfg_navigation_layout.addWidget(b,row,col*span,1,span)
                row+=1
        for col in range(6):self.cfg_navigation_layout.setColumnStretch(col,1)
        self.sync_config_buttons()
    def serial_option_change(self,value):
        per=self.selected_peripheral
        if not per:return
        if family(per)=='LPSPI':
            self.p.params.setdefault(per,{})['Chip select']='Hardware PCS' if value=='Enabled' else 'Software GPIO'
            self.dirty=True;self.spi_page.update_result();self.refresh_status();self.refresh_tree()
        elif family(per)=='LPUART':self.mode_change('Hardware flow control' if value=='RTS / CTS' else 'Asynchronous')
    def mode_change(self,m):
        if self.selected_peripheral and self.selected_peripheral not in SYSTEM_PAGES and m:
            self.p.set_mode(self.selected_peripheral,m);self.changed();self.refresh_config()
    def queue_route(self,s,n):
        project=self.p
        QTimer.singleShot(0,lambda:self.route_combo(s,n) if self.p is project else None)
    def route_combo(self,s,n):
        old=self.p.assignments.copy()
        try:
            for p,r in list(old.items()):
                if self.p.db.routes[r].logical_signal==s and r!=n:self.p.assign(p,None)
            if n:
                r=self.p.db.routes[n]
                if r.pin in self.p.assignments and self.p.assignments[r.pin]!=n:raise ValueError('Pad already occupied; release it explicitly first')
                if self.p.assignments.get(r.pin)!=n:self.p.assign(r.pin,n)
            if self.p.issues():raise ValueError('Conflicting route')
        except Exception as e:self.p.assignments=old;self.error(e)
        self.changed();self.refresh_config()
    def param_change(self,p,k,v):self.p.params.setdefault(p,{})[k]=v;self.dirty=True;self.refresh_status()
    def refresh_views(self):
        self.package.draw(self.p,self.selected,self.selected_peripheral);ps=sorted(self.p.db.by_pin,key=pin_key);self.logical.setRowCount(len(ps));bad=self.p.conflict_pins()
        for i,p in enumerate(ps):
            n=self.p.assignments.get(p);r=self.p.db.routes.get(n)
            for j,t in enumerate([p,r.signal if r else '',self.p.labels.get(p,'')]):
                it=QTableWidgetItem(t);it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable);self.logical.setItem(i,j,it)
                if p in bad:it.setBackground(QColor('#f5ae9f'));it.setForeground(QColor('#b3261e'))
                elif r:it.setBackground(QColor('#d9f0d6'))
        self.system_view.refresh();self.refresh_status()
    def logical_click(self,row,col):self.select_pin(self.logical.item(row,0).text())
    def select_pin(self,p):
        self.selected=p;self.refresh_pin()
        # Keep the global GPIO workspace open when clicking an assigned pin.
        # For other peripherals preserve their current configuration on a simple click.
        if self.selected_peripheral=='GPIO' and self.gpio_table.focus_pad(p):
            self.cfg_tabs.setCurrentWidget(self.gpio_table)
        elif self.cfg_tabs.currentWidget() is self.gpio_table and self.gpio_table.focus_pad(p):
            pass
        else:
            self.cfg_tabs.setTabVisible(self.cfg_tabs.indexOf(self.gpio_page),True);self.cfg_tabs.setCurrentWidget(self.gpio_page)
        self.rebuild_config_buttons()
        self.package.draw(self.p,p,self.selected_peripheral)
    def pin_menu(self,p,pos):
        # Simple selection only; right-click does not switch configuration tabs.
        self.select_pin(p)
    def pin_context_menu(self,p,role,pos):
        if p not in self.p.db.by_pin:return
        if pi.menu_kind(role,p in self.p.assignments)==pi.SIGNAL:
            self.signal_context_menu(p,pos)
        else:self.pad_context_menu(p,pos)
    def build_pad_menu(self,p):
        m=QMenu(self)
        locked=p in self.p.locked
        reset=m.addAction('Reset State');reset.setData(('',None));reset.setEnabled(not locked and p in self.p.assignments)
        m.addSeparator()
        for title,name,direction in pi.route_choices(self.p,p):
            a=m.addAction(title);a.setData((name,direction));a.setCheckable(True)
            checked=self.p.assignments.get(p)==name
            if checked and direction is not None:checked=gpio_plan.settings(self.p,p)['direction']==direction
            a.setChecked(checked);a.setEnabled(not locked)
        return m
    def pad_context_menu(self,p,pos):
        m=self.build_pad_menu(p);a=m.exec(pos)
        if a is not None:
            name,direction=a.data();self.assign_pin(p,name,direction)
    def build_signal_menu(self,p):
        m=QMenu(self)
        label=m.addAction('Enter User Label…');label.setData('label');label.setEnabled(p not in self.p.locked)
        lock=m.addAction('Signal Unpinning' if p in self.p.locked else 'Signal Pinning');lock.setData('pin')
        stack=m.addAction('Pin Stacking');stack.setEnabled(False);stack.setToolTip('Not supported for this package')
        return m
    def signal_context_menu(self,p,pos):
        m=self.build_signal_menu(p);a=m.exec(pos)
        if a is None:return
        if a.data()=='label':
            text,ok=QInputDialog.getText(self,'User Label',f'Custom label for {p}:',QLineEdit.EchoMode.Normal,self.p.labels.get(p,''))
            if not ok:return
            gpio_plan.change(self.p,p,'label',text)
        elif a.data()=='pin':pi.set_pinned(self.p,p,p not in self.p.locked)
        else:return
        self.changed();self.refresh_pin()
    def assign_pin(self,p,n,direction=None):
        try:pi.assign_choice(self.p,p,n,direction)
        except Exception as e:self.error(e);return
        self.changed();self.refresh_config();self.refresh_pin()
    def refresh_pin(self):
        p=self.selected;widgets=[self.pin_route,self.pin_label,self.pin_lock,*self.electrical.values()]
        for w in widgets:w.blockSignals(True);w.setEnabled(bool(p))
        self.pin_name.setText(p or 'Select a pad');self.pin_route.clear();self.pin_route.addItem('Unassigned','')
        if p:
            for r in self.p.db.by_pin.get(p,[]):self.pin_route.addItem(r.signal,r.name)
        self.pin_route.setCurrentIndex(max(0,self.pin_route.findData(self.p.assignments.get(p,''))));self.pin_label.setText(self.p.labels.get(p,''));self.pin_lock.setChecked(p in self.p.locked)
        state=gpio_plan.settings(self.p,p) if p in self.p.assignments else None
        for k,w in self.electrical.items():
            default={'Direction':state['direction'],'Pull':state['pull'],'Initial level':state['level']}[k] if state else w.itemText(0)
            w.setCurrentText(default if w.findText(default)>=0 else w.itemText(0))
        for w in widgets:w.blockSignals(False);w.setEnabled(bool(p) and (w==self.pin_lock or p not in self.p.locked))
        if state:
            for k,enabled in [('Direction',state['gpio']),('Pull',state['pull_supported']),('Initial level',state['output'])]:self.electrical[k].setEnabled(enabled and p not in self.p.locked)
    def pin_route_change(self,*_):
        if self.selected:self.assign_pin(self.selected,self.pin_route.currentData())
    def pin_label_change(self):
        if self.selected and self.selected not in self.p.locked:
            if self.pin_label.text():self.p.labels[self.selected]=self.pin_label.text()
            else:self.p.labels.pop(self.selected,None)
            self.changed()
    def pin_lock_change(self,v):
        if self.selected:(self.p.locked.add if v else self.p.locked.discard)(self.selected);self.changed();self.refresh_pin()
    def electrical_change(self,k,v):
        if self.selected and self.selected not in self.p.locked:
            if self.selected in self.p.assignments:
                try:gpio_plan.change(self.p,self.selected,k,v)
                except ValueError as e:self.error(e);self.refresh_pin();return
            else:self.p.pin_options.setdefault(self.selected,{})[k]=v
            self.changed();self.refresh_pin()
    def clock_change(self,k,v):self.p.clock[k]=v;self.dirty=True;self.refresh_clock();self.refresh_status()
    def resolve_clock(self):
        # Automatic resolution: integer PLL settings and system dividers
        # within the checked data-sheet limits. Peripheral selectors are preserved.
        try:c=clockplan.solve(self.clock_target.value(),self.p.device,base=self.p.clock)
        except ValueError as e:QMessageBox.warning(self,'Clock resolution',str(e));return
        self.p.clock=c;self.dirty=True;self.refresh_clock();self.refresh_status();self.statusBar().showMessage(f'Clock resolved: CORE_CLK {self.clock_target.value()} MHz from PLL_PHI0',5000)
    def reset_clock(self):self.p.clock=DEFAULT_CLOCK.copy();self.dirty=True;self.refresh_clock();self.refresh_status()
    def refresh_clock(self):
        if self.clock_view.device!=self.p.device:self.clock_view.rebuild()
        for k,a in self.clock_widgets.items():
            a.blockSignals(True);a.setCurrentText(str(self.p.clock[k])) if isinstance(a,QComboBox) else a.setValue(self.p.clock[k]);a.blockSignals(False)
        r=clocks(self.p.clock,self.p.device);self.clock_view.update_paths(self.p.clock['source'])
        for k,x in self.clock_results.items():x.setText(f'{r[k]:.3f} MHz' if r[k]>=1 else f'{r[k]*1000:.4f} kHz' if r[k]>=.001 else f'{r[k]*1000000:.3f} Hz');x.setStyleSheet('background:#ffddd2;color:#a03621;padding:5px;' if k=='CORE_CLK' and self.p.device=='S32K344' and r[k]>160 else 'background:#dceff9;color:#164e72;padding:5px;font-weight:bold;')
        for page in (self.spi_page,self.uart_page,self.i2c_page):
            if page.per:page.update_result()
        self.clock_note.setText(' · '.join(clockplan.warnings(self.p.clock,self.p.device)) or 'PLL input/VCO/PHI and domain limits checked against the S32K3 data sheet; integer-mode planning only — verify PCFS, gates, RTC and CMU before use on hardware.')
        for per,params in self.p.params.items():
            key='FLEX'+per+'_PE_CLK'
            if 'CAN plan' in params and key in r:params['CAN plan']['clock_hz']=round(r[key]*1e6)
        if self.selected_peripheral and family(self.selected_peripheral)=='CAN':self.can_page.refresh(self.selected_peripheral)
    def project_meta(self):self.p.name=self.project_name.text();self.p.notes=self.notes.toPlainText();self.dirty=True;self.refresh_status()
    def changed(self):
        self.dirty=True;self.refresh_tree();self.refresh_views()
        self.gpio_table.refresh(self.selected_peripheral)
    def refresh_status(self):
        if hasattr(self,'device_chip'):self.refresh_header()
        if hasattr(self.project_view,'middleware'):self.project_view.middleware.refresh_validation()
        issues=self.p.issues(); missing=[p+': '+', '.join(self.p.missing(p)) for p in self.p.modes if self.p.missing(p)]; self.statusBar().showMessage(f'{len(self.p.assignments)} assigned  |  {len(issues)} conflicts  |  {len(missing)} incomplete peripherals'+('  |  Unsaved' if self.dirty else ''))
        self.crumb.setText('<a href="home" style="color:#9fd8f2; text-decoration:none;">⌂ Home</a>  ›  '+html.escape(self.p.device)+'  ›  '+html.escape(self.p.name)+(' *' if self.dirty else ''));self.report.setPlainText('\n'.join([*(f'{p}: {v}' for p,v in issues),*missing]) or 'No detected routing conflicts.');self.report.appendPlainText('\nADC planning notes: '+ '; '.join(per+': '+w for per in self.p.modes if family(per)=='ADC' and self.p.modes[per]!='Disabled' for w in adcplan.warnings(self.p,per)));self.report.appendPlainText('\nResource allocation: '+('; '.join(resources.validate(self.p)) or 'No detected allocation errors')+'\nClock checks: '+('; '.join(clockplan.warnings(self.p.clock,self.p.device)) or 'No checked range violations'));self.report.appendPlainText('\nMiddleware: '+ ('; '.join(middleware.validate(self.p)) or ('FatFs configuration valid; disk implementation required' if middleware.settings(self.p)['enabled'] else 'None selected')))
        try:
            generation_issues = [item for item in validation.validate_project(self.p)
                                 if item.code in ('GENERATION_COVERAGE', 'GENERATION_PROFILE')]
            self.report.appendPlainText('\nCode generation: ' +
                                        ('; '.join(item.message for item in generation_issues)
                                         or 'Selected backend covers all active modules.'))
        except Exception as error:
            self.report.appendPlainText('\nCode generation: unavailable (' + str(error) + ')')
        self.report.appendPlainText('\nValidation limited to routing data. No hardware/RTD validation.\nSource: '+self.p.db.source+'\n'+MAP_SOURCE)
    def error(self,e):QMessageBox.warning(self,'MCU Configuration Studio',str(e))
    # ----- Home page, recent projects and board start -----
    def show_home(self):
        self.home.refresh();self.stack.setCurrentWidget(self.home)
    def show_workspace(self):
        self.stack.setCurrentWidget(self.workspace)
    def settings(self):
        # S32_STUDIO_SETTINGS=<file.ini> isolates tests from the user's real preferences.
        path=os.environ.get('S32_STUDIO_SETTINGS')
        return QSettings(path,QSettings.Format.IniFormat) if path else user_settings()
    def recent_projects(self):
        value=self.settings().value('recentProjects',[])
        if isinstance(value,str):value=[value]
        return [str(path) for path in (value or []) if Path(str(path)).is_file()][:8]
    def add_recent(self,path):
        path=str(Path(path).resolve());items=[path]+[p for p in self.recent_projects() if p!=path]
        self.settings().setValue('recentProjects',items[:8])
    def new_from_mcu(self):
        if self.select_device(new_project=True):self.show_workspace()
    def select_board(self):
        dialog=QDialog(self);dialog.setWindowTitle('Board Selector');dialog.resize(760,460);layout=QVBoxLayout(dialog)
        layout.addWidget(self.header('Start a project from an NXP board'))
        body=QHBoxLayout();layout.addLayout(body,1);names=QListWidget(dialog);names.setObjectName('boardList');names.addItems(boards.names());body.addWidget(names,1)
        detail=QVBoxLayout();body.addLayout(detail,2);info=QLabel();info.setWordWrap(True);info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse);detail.addWidget(info)
        peripherals=QCheckBox('Also enable board peripherals on their board pins (debug LPUART, CAN PHY)');peripherals.setObjectName('boardPeripherals');detail.addWidget(peripherals)
        preview=QPlainTextEdit();preview.setReadOnly(True);detail.addWidget(preview,1)
        def show():
            item=names.currentItem()
            if not item:return
            board=boards.BOARDS[item.text()]
            info.setText(board['title']+'\nMCU: '+board['device']+'\nSource: '+board['source']+'\nThe clock plan is not changed (crystal frequency not given in the cited manual).')
            preview.setPlainText('\n'.join(pad+': '+action for pad,action in boards.plan(Config(device_db(board['device'])),item.text(),peripherals.isChecked())))
        names.currentRowChanged.connect(lambda *_:show());peripherals.toggled.connect(lambda *_:show())
        if names.count():names.setCurrentRow(0)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel,dialog);buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Start project');buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec()!=QDialog.DialogCode.Accepted or not names.currentItem() or not self.confirm():return False
        return self.start_board(names.currentItem().text(),peripherals.isChecked())
    def start_board(self,name,peripherals=False):
        board=boards.BOARDS[name];q=Config(device_db(board['device']));q.device=board['device'];q.name=name
        try:boards.apply(q,name,peripherals)
        except ValueError as e:self.error(e);return False
        self.p=q;self.path=None;self.dirty=True;self.selected=None;self.selected_peripheral=None
        self.device_combo.blockSignals(True);self.device_combo.setCurrentText(q.device);self.device_combo.blockSignals(False)
        self.refresh();self.show_workspace();self.statusBar().showMessage('Board '+name+' applied: '+str(len(q.assignments))+' pins assigned, '+str(len(q.labels))+' labelled',6000);return True
    def confirm(self):return not self.dirty or QMessageBox.question(self,'Unsaved changes','Discard unsaved changes?')==QMessageBox.StandardButton.Yes
    def new(self):
        if self.confirm():device=self.p.device;self.p=Config(device_db(device));self.p.device=device;self.path=None;self.dirty=False;self.selected=None;self.selected_peripheral=None;self.refresh();self.show_workspace()
    def open(self):
        if not self.confirm():return
        f,_=QFileDialog.getOpenFileName(self,'Open project','','S32 project (*.json)')
        if f:self.open_path(f,confirmed=True)
    def open_path(self,f,confirmed=False):
        if not confirmed and not self.confirm():return False
        try:target=json.loads(Path(f).read_text()).get("device","S32K344");q=Config(device_db(target));q.load(f)
        except Exception as e:self.error(e);return False
        self.p=q;self.path=f;self.dirty=False;self.selected=None;self.selected_peripheral=None;self.add_recent(f);self.refresh();self.show_workspace();return True
    def save(self):
        f=self.path
        if not f:f,_=QFileDialog.getSaveFileName(self,'Save project','project.s32.json','S32 project (*.json)')
        if f:
            try:self.p.save(f);self.path=f;self.dirty=False;self.add_recent(f);self.refresh_status()
            except Exception as e:self.error(e)
    def generate(self):
        from copy import deepcopy
        rtd=rtdcan.selected(self.p)
        unified=self.p.project_settings.get('generation_profile')==rtdgen.PROFILE
        try:
            if unified:
                plan=rtdgen.validate_config(deepcopy(self.p))
                plans=[{'name':name} for name in plan['modules']]
                skipped=plan['metadata_only']
                field=self.project_view.fields.get('rtd_path')
                if field and hasattr(field,'setText'):field.setText(self.p.project_settings.get('rtd_path',''))
            elif rtd:
                plans,skipped=[],rtdcan.validate(self.p,check_vendor=False)[1]
                field=self.project_view.fields.get('rtd_path')
                if field and hasattr(field,'setText'):field.setText(self.p.project_settings.get('rtd_path',''))
            else:plans,skipped=collect_code(self.p)
        except Exception as e:self.error(e);return
        import boardgen,middleware,customgen
        details='Generate an S32K3 project for '+', '.join(x['name'] for x in plans)+'.\n\n'
        details+='Structure: Core/Src/ (main.c, startup .s, linker .ld, CAN backend), Core/Inc/, Core/Startup/, cmake/, Drivers/ placeholders, docs/ (editable project configuration) and a top-level CMakeLists.txt.\n\n'
        details+='Safe scaffold: main.c writes no hardware register unless S32_APPLY_CONFIGURATION is enabled with a measured PE clock. Clock startup, RAM/ECC, message buffers, transceiver, IRQ, DMA, watchdog and RTD drivers are not generated.'
        if middleware.settings(self.p)['enabled']:details+='\n\nFatFs will be linked by CMake. User-defined generates Core/Src/user_diskio.c and Core/Inc/ffconf.h; complete the disk primitives using your SPI driver.'
        if customgen.selected(self.p):details='Generate a custom S32K344 FIRC polling application with NXP startup/linker, GPIO, Classical CAN mailboxes, SPI, UART, I2C, calibrated software-triggered ADC and explicitly configured eMIOS PWM. FatFs User-defined disk primitives require implementation. No BMS application port or hardware validation is included.'
        if boardgen.selected(self.p):details='Generate a FRDM-A-S32K344 FIRC polling application, with NXP startup/linker from the selected local RTD installation, selected GPIO and SD-SPI/FatFs initialization. ELF/HEX/BIN output; onboard OpenSDA debug. Other peripherals/custom clocks are rejected. No physical hardware test has been performed. No application files are overwritten.'
        if rtd:details='Generate an internal NXP RTD 7.0.1 S32K344 Classical CAN0/CAN1 polling project from the local RTD installation. Clock_Ip, Siul2_Port_Ip, FlexCAN_Ip, OsIf and SchM sources are copied with provenance; CAN timing and CAN pins are derived from the project. No FIFO, interrupt, DMA or CAN FD path is generated.\n\nRTD package: '+str(self.p.project_settings.get('rtd_path') or '(not selected)')
        if unified:
            clock=plan.get('clock',{})
            details=('Generate a complete configuration-driven NXP RTD 7.0.1 S32K344 firmware project for '
                     +', '.join(x['name'] for x in plans)+' from the local RTD installation.\n\n'
                     'Layout: application sources in Core/Src/, headers in Core/Inc/, RTD configuration in generated/, '
                     'exact NXP driver sources in Drivers/RTD/, plus CMake and linker support. Clock tree: '
                     +str(clock.get('source','FIRC'))+' '+str(clock.get('hz',0))+' Hz; unsupported clock trees are rejected.\n\n'
                     'NXP sources are copied with SHA-256 provenance; GPIO, ADC, CAN, SPI, UART, I2C, eMIOS PWM '
                     'and FatFs settings come from the saved project. USER CODE sections are preserved on regeneration. '
                     'PLL transitions, user NVIC/DMA allocations, FS26 service, board ports and BMS application logic are not generated. '
                     'Compilation and linking are not hardware validation.\n\n'
                     'RTD package: '+str(self.p.project_settings.get('rtd_path') or '(not selected)'))
            if middleware.settings(self.p)['enabled']:
                details+='\n\nFatFs is staged from the bundled upstream export. User-defined disk primitives in Core/Src/user_diskio.c still require an SPI/SD board port.'
        if skipped:details+='\n\nMetadata only:\n'+'\n'.join(skipped)
        if QMessageBox.question(self,'Generate Code — scope',details)!=QMessageBox.StandardButton.Yes:return
        folder=QFileDialog.getExistingDirectory(self,'Generate code in a new subfolder',self.p.project_settings.get('location',''))
        if not folder:return
        try:
            generator=rtdgen.generate if unified else rtdcan.generate if rtd else generate_code
            dest,report=generator(self.p,folder)
            if unified:scope='The configuration-driven RTD project builds ELF/HEX/BIN with ARM GCC. Compile/link success is not hardware validation; review clocks, pin muxing, board wiring, FatFs disk primitives and generated status before connecting hardware.'
            elif rtd:scope='Official RTD CAN sources are ready to compile and link; the build produces ELF/HEX/BIN. Compile/link success is not hardware validation; verify clocks, transceiver and termination on the board.'
            elif customgen.selected(self.p):scope='Polling application sources with NXP startup/linker. Inspect studio_init_status and studio_init_stage with your board debugger. Hardware execution is not yet validated.'
            else:scope='Compiled application sources; verify s32_demo_status with the onboard OpenSDA debugger. Board execution is not yet validated.' if not report['safe_scaffold'] else 'Safe scaffold: no register writes by default; board bring-up remains required.'
            docs='See README, rtd_manifest.json, generation_report.json and generated_files.json.' if unified else 'See README, rtd_manifest.json and generation_report.json.' if rtd else 'See README and generation_report.json.'
            message=str(dest)+'\n\nBuild: cmake --preset Debug && cmake --build --preset Debug (requires arm-none-eabi-gcc on PATH).\n'+scope+' '+docs
            QMessageBox.information(self,'Generated project',message)
        except Exception as e:self.error(e)
    def export(self):
        d=QFileDialog.getExistingDirectory(self,'Export configuration (metadata only)')
        if d:
            try:
                if resources.validate(self.p):raise ValueError('; '.join(resources.validate(self.p)))
                self.p.export(d);export_plan(self.p,d);QMessageBox.information(self,'Exported','JSON, CSV, C routing metadata and initialization plan exported. Not hardware initialization code.')
            except Exception as e:self.error(e)
    def set_db(self,db):
        missing=set(self.p.assignments.values())-set(db.routes)
        if missing:self.error('New database lacks assigned routes: '+', '.join(missing));return
        self.p.db=db;self.selected=None;self.selected_peripheral=None;self.refresh()
    def download(self):
        if self.worker and self.worker.isRunning():return
        self.statusBar().showMessage('Downloading route database…');self.worker=Worker(self);self.worker.success.connect(self.set_db);self.worker.failure.connect(self.error);self.worker.start()
    def import_header(self):
        f,_=QFileDialog.getOpenFileName(self,'Import HDQFP172 header','','Header (*.h)')
        if f:
            try:
                if '172' not in Path(f).name or '344' not in Path(f).name:raise ValueError('Select the S32K344 172-pin header')
                self.set_db(Database.from_file(f))
            except Exception as e:self.error(e)
    def import_csv(self):
        f,_=QFileDialog.getOpenFileName(self,'Import pin map: number,pin','','CSV (*.csv)')
        if f:
            try:self.p.import_csv_map(f);self.dirty=True;self.refresh()
            except Exception as e:self.error(e)
    def import_mex(self):
        f,_=QFileDialog.getOpenFileName(self,'Import physical positions only','','NXP MEX (*.mex)')
        if f:
            try:self.p.import_mex_map(f);self.dirty=True;self.refresh()
            except Exception as e:self.error(e)
    def closeEvent(self,e):
        if self.worker and self.worker.isRunning():self.error('Download still running');e.ignore();return
        e.accept() if self.confirm() else e.ignore()
if __name__=='__main__':
    from shiboken6 import delete,isValid
    app=QApplication(sys.argv);app.setApplicationName('MCU Configuration Studio');app.setWindowIcon(QIcon(str(ICON_PATH)))
    try:win=Studio()
    except ValueError as error:
        # Public checkouts ship without the NXP-derived device databases: show the
        # setup guide at the database step instead of a bare error.
        import gettingstarted
        from welcomeview import WelcomeDialog
        path=os.environ.get('S32_STUDIO_SETTINGS')
        settings=QSettings(path,QSettings.Format.IniFormat) if path else user_settings()
        WelcomeDialog(None,settings,gettingstarted.index_of('database'),
                      str(error).rstrip('. ')+'.\nThe application starts once the database is installed.').exec()
        sys.exit(1)
    win.show();QTimer.singleShot(100,win.package.fit)
    import gettingstarted
    if QGuiApplication.platformName()!='offscreen' and gettingstarted.should_show(win.settings().value(gettingstarted.SETTING)):
        QTimer.singleShot(400,win.show_getting_started)
    try:
        exit_code=app.exec()
    finally:
        # Destroy the widget hierarchy while Qt and Python wrappers are alive.
        # PySide's interpreter-exit cleanup can otherwise invalidate proxy labels
        # in the clock scene in an unsafe order.
        if isValid(win):delete(win)
    sys.exit(exit_code)
