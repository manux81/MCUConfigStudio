from PySide6.QtCore import Qt
from PySide6.QtWidgets import *
import rtdgen
import rtdcan
from projectplan import init_order,move

class ProjectView(QWidget):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.fields={};self.loading=False
        root=QHBoxLayout(self);root.setContentsMargins(6,6,6,6);root.setSpacing(6)
        nav=QWidget();nav.setObjectName('projectNav');nav.setFixedWidth(210);nl=QVBoxLayout(nav);nl.setContentsMargins(4,4,4,4);nl.setSpacing(3)
        self.stack=QStackedWidget();self.buttons=QButtonGroup(self);self.buttons.setExclusive(True)
        for i,name in enumerate(('Project','Code Generator','Advanced Settings')):
            b=QPushButton(name);b.setCheckable(True);b.setObjectName('projectNavButton');b.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding);self.buttons.addButton(b,i);nl.addWidget(b,1);b.clicked.connect(lambda _,i=i:self.switch(i))
        self.buttons.button(0).setChecked(True);root.addWidget(nav);root.addWidget(self.stack,1)
        p,l=self.page();g,f=self.group('Project Settings',l);self.studio.project_name=QLineEdit();self.studio.project_name.textEdited.connect(self.name_changed);f.addRow('Project name',self.studio.project_name)
        self.field(f,'location','Project location',browse=True);self.field(f,'structure','Application structure',['Separate application / generated','Single source directory']);self.field(f,'toolchain','Toolchain / IDE',['CMake / ARM GCC','Eclipse Embedded CDT','VS Code / CMake','External toolchain']);self.field(f,'toolchain_path','Toolchain location',browse=True);self.field(f,'generate_main','Plan main() generation',boolean=True)
        g,f=self.group('Linker Settings (planning)',l);self.field(f,'heap','Minimum heap size');self.field(f,'stack','Minimum stack size')
        g,f=self.group('MCU and Firmware Package',l);self.studio.project_target=QLabel();f.addRow('MCU reference',self.studio.project_target);self.field(f,'rtd_version','RTD version');self.field(f,'rtd_path','NXP RTD folder',browse=True)
        self.fields['rtd_path'].setPlaceholderText('Select the NXP RTD 7.0.1 folder or ZIP on this computer…')
        hint=QLabel('Setting of this computer, used by every project. Select the folder where you extracted the NXP RTD 7.0.1 downloaded from NXP (the path of the ZIP can also be typed): it is used where it is and never written into project files, so projects can be shared.');hint.setWordWrap(True);f.addRow(hint)
        g,f=self.group('Project Notes',l);self.studio.notes=QPlainTextEdit();self.studio.notes.setMaximumHeight(100);self.studio.notes.textChanged.connect(self.name_changed);f.addRow(self.studio.notes);l.addStretch()
        p,l=self.page();g,f=self.group('RTD libraries (planned policy)',l);self.field(f,'library_policy','Library handling',['Reference local RTD','Copy required files','Copy all used libraries'])
        g,f=self.group('Generated Files',l)
        self.field(f,'separate_files','Generate peripheral initialization as a pair of .c/.h files per peripheral',boolean=True)
        self.fields['separate_files'].setObjectName('separateFiles');self.fields['separate_files'].setToolTip('Off: every MX_<PPP>_Init() is in main.c. On: MX_<PPP>_Init() goes to Core/Src/<ppp>.c with Core/Inc/<ppp>.h. Pads, DMA and NVIC stay in s32k344_hal_msp.c either way. USER CODE moves with the function on regeneration. Applies to the RTD backends.')
        g,f=self.group('Generated Files (planned policy)',l)
        for key,label in [('backup','Back up previous generated files'),('keep_user_code','Preserve user code sections')]:self.field(f,key,label,boolean=True)
        notice=QLabel('Code generation is configuration-driven. Advanced Settings → Generation backend (internal) defaults to the "Unified RTD firmware generator": it generates the enabled S32K344 peripherals (GPIO, CAN, ADC, SPI, UART, I2C, PWM), the clock tree and NVIC/DMA settings from the saved project, using the local NXP RTD 7.0.1 installation. "Backend RTD CAN0/CAN1" is the older CAN-only backend; the Generic, FRDM and custom polling backends remain explicit opt-in choices. Compilation is not hardware validation.');notice.setWordWrap(True);notice.setObjectName('planningNotice');l.addWidget(notice);l.addStretch()
        p,l=self.page();g,f=self.group('Generation backend (internal)',l);self.field(f,'generation_profile','Backend',[rtdgen.PROFILE,rtdcan.PROFILE,'Generic / CAN scaffold','FRDM-A-S32K344 / FIRC polling','Custom S32K344 / FIRC polling'])
        g=QGroupBox('Driver Selector / Planned Initialization Order');gl=QVBoxLayout(g);self.order=QTableWidget(0,4);self.order.setHorizontalHeaderLabels(['Rank','Peripheral / module','Driver (planned)','Generate (planned)']);self.order.verticalHeader().hide();self.order.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);self.order.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.order.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.order.itemChanged.connect(self.order_changed);gl.addWidget(self.order,1);h=QHBoxLayout()
        for label,delta in [('Move up',-1),('Move down',1)]:
            b=QPushButton(label);b.clicked.connect(lambda _,d=delta:self.move_selected(d));h.addWidget(b)
        h.addStretch();gl.addLayout(h);l.addWidget(g,1);l.addWidget(QLabel('System setup remains first. Order is a proposal, not an RTD initialization sequence.'))
        self.middleware=studio.middleware_view
        self.security=studio.security_view
    def page(self):
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.Shape.NoFrame);w=QWidget();l=QVBoxLayout(w);l.setContentsMargins(4,2,6,4);l.setSpacing(10);scroll.setWidget(w);self.stack.addWidget(scroll);return w,l
    def group(self,title,layout):
        g=QGroupBox(title);f=QFormLayout(g);f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow);f.setContentsMargins(12,18,12,12);f.setVerticalSpacing(10);layout.addWidget(g);return g,f
    def field(self,form,key,label,choices=None,boolean=False,browse=False):
        if choices:
            a=QComboBox();a.addItems(choices);a.currentTextChanged.connect(lambda v:self.set(key,v))
        elif boolean:
            a=QCheckBox(label);a.toggled.connect(lambda v:self.set(key,v));form.addRow(a);self.fields[key]=a;return
        else:
            a=QLineEdit();a.textEdited.connect(lambda v:self.set(key,v))
        self.fields[key]=a
        if browse:
            h=QHBoxLayout();h.addWidget(a,1);b=QPushButton('Browse…');b.clicked.connect(lambda _:self.browse(key));h.addWidget(b);form.addRow(label,h)
        else:form.addRow(label,a)
    def browse(self,key):
        a=self.fields[key];p=QFileDialog.getExistingDirectory(self,'Select folder',a.text())
        if p:a.setText(p);self.set(key,p)
    def set(self,key,value):
        if self.loading:return
        if key=='rtd_path':
            # Computer-wide setting: stored in usersettings, not in the project.
            import usersettings;usersettings.set_rtd_path(value);self.studio.p.project_settings[key]=usersettings.rtd_path();self.studio.refresh_status();return
        self.studio.p.project_settings[key]=value;self.studio.dirty=True;self.studio.refresh_status()
    def name_changed(self,*_):
        if not self.loading:self.studio.project_meta()
    def switch(self,i):
        self.stack.setCurrentIndex(i)
        if i==2:self.refresh_order()
        self.buttons.button(i).setChecked(True)
    def refresh(self):
        self.loading=True
        try:
            for key,a in self.fields.items():
                value=self.studio.p.project_settings[key]
                if isinstance(a,QCheckBox):a.setChecked(value)
                elif isinstance(a,QComboBox):a.setCurrentText(value)
                else:a.setText(value)
            self.refresh_order();self.middleware.refresh();self.security.refresh()
        finally:self.loading=False
    def refresh_order(self):
        p=self.studio.p;was=self.order.blockSignals(True);self.order.setRowCount(0)
        for i,m in enumerate(init_order(p)):
            self.order.insertRow(i);opt=p.project_settings['init_options'].get(m,{})
            for j,v in enumerate((str(i+1),m,'NXP RTD IP (planned)','')):
                a=QTableWidgetItem(v);a.setFlags(a.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if j==3:a.setFlags(a.flags()|Qt.ItemFlag.ItemIsUserCheckable);a.setCheckState(Qt.CheckState.Checked if opt.get('generate',True) else Qt.CheckState.Unchecked)
                if j==3 and m in ('Clocking','GPIO'):a.setFlags(a.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                self.order.setItem(i,j,a)
        self.order.blockSignals(was)
    def order_changed(self,item):
        if item.column()!=3:return
        m=self.order.item(item.row(),1).text();p=self.studio.p;p.project_settings['init_options'].setdefault(m,{})['generate']=item.checkState()==Qt.CheckState.Checked;self.studio.dirty=True;self.studio.refresh_status()
    def move_selected(self,delta):
        i=self.order.currentRow()
        if i>=0 and move(self.studio.p,self.order.item(i,1).text(),delta):
            self.refresh_order();self.order.selectRow(i+delta);self.studio.dirty=True;self.studio.refresh_status()
