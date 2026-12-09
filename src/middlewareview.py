"""Middleware editor: observes the shared pin/peripheral model without changing it."""
from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,
    QCheckBox,QComboBox,QSpinBox,QPushButton,QTreeWidget,QTreeWidgetItem,QHeaderView,QFileDialog,QMessageBox,QTextBrowser)
import middleware

class MiddlewareView(QWidget):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.loading=False
        layout=QVBoxLayout(self);layout.setContentsMargins(8,8,8,8);layout.setSpacing(8)
        self.mode_widget=QWidget();mode_layout=QVBoxLayout(self.mode_widget);mode_layout.setContentsMargins(0,0,0,0)
        self.enabled=QCheckBox('User-defined');mode_layout.addWidget(self.enabled)
        self.tree=QTreeWidget();self.tree.setObjectName('fatfsProperties')
        self.tree.setColumnCount(2);self.tree.setHeaderLabels(['Parameter','Value'])
        self.tree.setIndentation(14);self.tree.setRootIsDecorated(True)
        self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.Interactive)
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnWidth(1,110);self.tree.setMinimumHeight(360)
        layout.addWidget(self.tree,1)
        self.option_widgets={};self.groups={};self.rows={}
        categories=[('Version',()),
            ('Function Parameters',('read_only','minimize','string_functions','use_find','use_mkfs','fast_seek','use_expand','use_chmod','use_label','use_forward')),
            ('Locale and Namespace Parameters',('code_page','long_names','max_lfn','relative_path')),
            ('Physical Drive Parameters',('volumes',)),
            ('System Parameters',('tiny',))]
        for title,keys in categories:
            item=QTreeWidgetItem(self.tree,[title,'']);font=item.font(0);font.setBold(True);item.setFont(0,font)
            item.setFirstColumnSpanned(True);item.setExpanded(True);self.groups[title]=item
            for key in keys:self.rows[key]=QTreeWidgetItem(item,['',''])
        QTreeWidgetItem(self.groups['Version'],['FatFs version','R0.16'])
        for label,value in [('FF_MIN_SS (Minimum Sector Size)','512'),('FF_MAX_SS (Maximum Sector Size)','512')]:
            row=QTreeWidgetItem(self.groups['Physical Drive Parameters'],[label,value])
            row.setToolTip(0,'Fixed sector size for the generated disk interface.')

        labels={'read_only':'Read-only filesystem','long_names':'Long file names (static buffer)',
            'minimize':'Minimization level','string_functions':'String functions (0 off, 1 LF, 2 CRLF)',
            'use_find':'Find functions','use_mkfs':'Make filesystem','fast_seek':'Fast seek',
            'use_expand':'Expand files','use_chmod':'Change attributes','use_label':'Volume labels',
            'use_forward':'Forward function','code_page':'Code page','max_lfn':'Maximum long filename',
            'relative_path':'Relative paths','volumes':'Logical drives','tiny':'Tiny mode'}
        ranges={'minimize':(0,3),'string_functions':(0,2),'max_lfn':(12,255),'relative_path':(0,2),'volumes':(1,10)}
        for key,macro in middleware.FF_OPTIONS.items():
            if key=='code_page':
                widget=QComboBox()
                for value in (437,720,737,771,775,850,852,855,857,860,861,862,863,864,865,866,869,932,936,949,950):widget.addItem(str(value),value)
                widget.currentIndexChanged.connect(lambda _,k=key,w=widget:self.change(k,w.currentData()))
            elif isinstance(middleware.DEFAULTS[key],bool):
                widget=QCheckBox();widget.toggled.connect(lambda value,k=key:self.change(k,value))
            else:
                widget=QSpinBox();widget.setRange(*ranges[key]);widget.valueChanged.connect(lambda value,k=key:self.change(k,value))
            row=self.rows[key];row.setText(0,macro+' ('+labels[key]+')');row.setToolTip(0,macro+' · '+labels[key]);row.setSizeHint(0,QSize(0,28))
            self.tree.setItemWidget(row,1,widget);self.option_widgets[key]=widget
        self.readonly=self.option_widgets['read_only'];self.longnames=self.option_widgets['long_names']
        self.validation=QLabel();self.validation.setWordWrap(True);self.validation.setObjectName('planningNotice');layout.addWidget(self.validation)
        footer=QHBoxLayout();self.export_button=QPushButton('Export configured middleware module…');self.export_button.clicked.connect(self.export);footer.addWidget(self.export_button);footer.addStretch();layout.addLayout(footer)
        scope=QLabel('Generate Code adds src/user_diskio.c, include/user_diskio.h and include/ffconf.h to the project. Complete the USER_* primitives with your SPI driver. FAT12/16/32, 512-byte sectors; fixed timestamps, no RTOS integration.');scope.setWordWrap(True);layout.addWidget(scope)
        self.enabled.toggled.connect(lambda v:self.change('enabled',v))
    def change(self,key,value):
        if self.loading:return
        cfg=self.studio.p.project_settings.setdefault('fatfs',{});cfg[key]=value;cfg['interface']='user_defined';self.studio.dirty=True
        self.refresh_validation();self.studio.refresh_status();self.studio.refresh_tree()
    def refresh(self):
        self.loading=True
        try:
            p=self.studio.p;c=middleware.settings(p)
            self.enabled.setChecked(c['enabled'])
            self.enabled.setText('User-defined' if c['interface']=='user_defined' else 'User-defined (edit to convert legacy SD-SPI configuration)')
            for key,widget in self.option_widgets.items():
                if isinstance(widget,QCheckBox):widget.setChecked(c[key])
                elif isinstance(widget,QComboBox):widget.setCurrentIndex(widget.findData(c[key]))
                else:widget.setValue(c[key])
            self.refresh_validation()
        finally:self.loading=False
    def refresh_validation(self):
        p=self.studio.p;c=middleware.settings(p);errors=middleware.validate(p)
        for widget in self.option_widgets.values():widget.setEnabled(c['enabled'])
        self.validation.setText('Select User-defined in Mode to configure FatFs.' if not c['enabled'] else '\n'.join(errors) if errors else 'User-defined disk interface: implement the generated USER_* primitives in src/user_diskio.c.')
        self.export_button.setEnabled(c['enabled'] and not errors)
    def export(self):
        folder=QFileDialog.getExistingDirectory(self,'Export middleware into a new subfolder')
        if not folder:return
        try:
            dest=middleware.export(self.studio.p,folder)
            QMessageBox.information(self,'Middleware exported',str(dest)+'\n\nSee README.md for the board-port interface and build instructions.')
        except Exception as e:self.studio.error(e)

class SecurityView(QTextBrowser):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.setOpenExternalLinks(True)
    def refresh(self):
        self.setHtml('''<h2>Security · '''+self.studio.p.device+'''</h2>
<p>The supported S32K3 devices use Cortex-M7. They do <b>not support Arm TrustZone</b>.
There is no Secure / Non-secure CPU project split to enable on these devices.</p>
<table cellpadding="10" cellspacing="0" border="1">
<tr><th>Mechanism</th><th>Purpose</th><th>What the configurator currently does</th></tr>
<tr><td>HSE</td><td>Dedicated security engine: cryptography, key storage and secure boot services.</td><td>Explains integration requirements; HSE firmware and host driver integration are not generated.</td></tr>
<tr><td>Cortex-M7 MPU</td><td>Memory access permissions and isolation between privileged / unprivileged software.</td><td>No MPU region setup is generated. It requires your memory layout and task model.</td></tr>
<tr><td>Resource protection</td><td>Hardware access control for device resources, subject to device-specific capabilities.</td><td>Not generated; configure against the MCU reference manual.</td></tr>
<tr><td>TrustZone</td><td>Secure / Non-secure execution domains on supported Arm architectures.</td><td>Unavailable on this MCU.</td></tr></table>
<p>Hardware reference: S32K3XXRM Rev. 11 (2025-07-11), chapter 36: HSE_B. See the separate HSE documentation for firmware services and provisioning.</p><h3>Planning your application</h3>
<p>Use HSE when you need protected keys, authenticated boot or cryptographic services.
Its integration depends on the installed HSE firmware, device lifecycle, reserved memory and host API.
MPU isolation is a separate design decision: define memory regions and software ownership in your application.</p>
<h3>Filesystem and security</h3>
<p>FatFs provides a filesystem, not encryption or authentication. Files on an SD card are not
protected merely because the MCU contains HSE. If confidentiality or integrity is needed, design
an application layer using the appropriate cryptographic services and key management.</p>
<p><a href="https://docs.nxp.com/bundle/AN14715/page/topics/introduction.html">NXP AN14715 · Hardware resource isolation and protection</a><br>
<a href="https://www.nxp.com/products/S32K3">NXP S32K3 · HSE and device capabilities</a><br>
<a href="https://elm-chan.org/fsw/ff/">FatFs documentation</a></p>''')
