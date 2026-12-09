from PySide6.QtWidgets import *
from PySide6.QtCore import Qt, QSignalBlocker
from model import pin_key

class PadItem(QTableWidgetItem):
    def __lt__(self,other):return pin_key(self.text()) < pin_key(other.text())
import gpio_plan as gp

class GpioView(QWidget):
    """Signal grid + selected pad configuration, shared model."""
    def __init__(self, studio):
        super().__init__(); self.studio=studio; self.per=None; self.busy=False; self.pad=None; self.project=None; self.data=[]
        l=QVBoxLayout(self); l.setContentsMargins(6,6,6,6); l.setSpacing(6)
        self.grouping=QComboBox(); self.grouping.addItems(gp.GROUPS); l.addWidget(self.grouping)
        self.groups=QTabBar(); self.groups.setObjectName('gpioGroups'); self.groups.setExpanding(False); self.groups.setUsesScrollButtons(True); l.addWidget(self.groups)
        h=QHBoxLayout(); searchbox=QVBoxLayout(); searchbox.setSpacing(2); searchbox.addWidget(QLabel('Search Signals')); self.search=QLineEdit(); self.search.setPlaceholderText('Search (pad, signal, label)'); searchbox.addWidget(self.search); h.addLayout(searchbox,1); self.modified=QCheckBox('Show only Modified Pins'); h.addWidget(self.modified,0,Qt.AlignmentFlag.AlignBottom); l.addLayout(h)
        split=QSplitter(Qt.Orientation.Vertical,self); split.setChildrenCollapsible(False); l.addWidget(split,1)
        self.table=QTableWidget(0,8,split); self.table.setObjectName('gpioSignals'); self.table.setHorizontalHeaderLabels(['Pin Name','Signal on Pin','GPIO output level','GPIO mode','GPIO Pull-up/down','Slew rate','User Label','Modified']); self.table.verticalHeader().hide(); self.table.verticalHeader().setDefaultSectionSize(24); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); self.table.setAlternatingRowColors(True); self.table.setMinimumHeight(95);self.table.setSortingEnabled(True);self.table.sortItems(0,Qt.SortOrder.AscendingOrder)
        for j,w in enumerate((80,145,115,110,130,100,125,75)): self.table.setColumnWidth(j,w)
        split.addWidget(self.table)
        self.empty=QLabel();self.empty.setWordWrap(True);l.addWidget(self.empty)
        self.detail=QGroupBox('Pin Configuration',split); form=QFormLayout(self.detail); form.setContentsMargins(12,13,12,8); form.setSpacing(8); form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.signal=QLabel('Select a signal above'); form.addRow('Signal on Pin',self.signal)
        self.fields={}
        for key,title,choices in [('Direction','GPIO mode',['Input','Output','Alternate','Analog']),('Pull','GPIO Pull-up/Pull-down',['None','Up','Down','n/a']),('Initial level','GPIO output level',['Low','High','n/a']),('Slew rate','Slew rate (SIUL2 SRC)',['Not specified','Fastest','Slowest','n/a'])]:
            c=QComboBox(); c.addItems(choices); self.fields[key]=c; form.addRow(title,c); c.currentTextChanged.connect(lambda v,k=key:self.update(k,v))
        self.label=QLineEdit(); form.addRow('User Label',self.label); self.label.editingFinished.connect(lambda:self.update('label',self.label.text()))
        self.lock=QCheckBox('Lock pin / keep placement'); form.addRow('',self.lock); self.lock.toggled.connect(lambda v:self.update('lock',v))
        self.note=QLabel('Slew rate uses NXP SRC; general GPIO code generation is not implemented.'); self.note.setWordWrap(True); self.note.setObjectName('cfgStatus'); form.addRow(self.note)
        split.addWidget(self.detail); split.setStretchFactor(0,1); split.setStretchFactor(1,0); split.setSizes([290,245])
        self.grouping.currentIndexChanged.connect(lambda _:self.refresh(self.per)); self.groups.currentChanged.connect(lambda _:self.populate()); self.search.textChanged.connect(self.apply_filter); self.modified.toggled.connect(self.apply_filter); self.table.itemSelectionChanged.connect(self.pick)
        self.grouping.hide(); self.groups.hide(); self.detail.setEnabled(False)
    def refresh(self,per):
        project=self.studio.p; context_changed=per!=self.per or self.project is not project
        if context_changed:self.pad=None; self.project=project
        self.per=per; self.busy=True
        global_view=per=='GPIO'; self.grouping.setVisible(global_view); self.groups.setVisible(global_view)
        old=self.groups.tabText(self.groups.currentIndex()) if self.groups.currentIndex()>=0 and not context_changed else ''
        self.data=gp.rows(project,per,self.grouping.currentText())
        with QSignalBlocker(self.groups):
            while self.groups.count():self.groups.removeTab(0)
            if global_view:
                names=sorted({r[2] for r in self.data},key=lambda x:(x!=gp.SINGLE,x))
                if not names:names=['GPIO']
                for name in names:self.groups.addTab(name)
                target=next((g for pad,r,g in self.data if pad==self.pad),None)
                choice=old if old in names else target if target in names else next((g for g in names if any(t[2]==g for t in self.data)),gp.SINGLE)
                if choice in names:self.groups.setCurrentIndex(names.index(choice))
        self.busy=False; self.populate()
    def populate(self):
        if self.busy:return
        self.busy=True; p=self.studio.p; current=self.groups.tabText(self.groups.currentIndex()); self.table.clearSelection()
        items=[(pad,r) for pad,r,g in self.data if self.per!='GPIO' or g==current]
        column=self.table.horizontalHeader().sortIndicatorSection();order=self.table.horizontalHeader().sortIndicatorOrder();self.table.setSortingEnabled(False)
        self.table.clearContents();self.table.setRowCount(len(items)); target=-1
        for i,(pad,r) in enumerate(items):
            s=gp.settings(p,pad); vals=(pad,r.logical_signal,s['level'],s['direction'],s['pull'],s['slew'],s['label'],'✓' if gp.is_modified(p,pad) else '')
            for j,v in enumerate(vals):
                item=PadItem(str(v)) if j==0 else QTableWidgetItem(str(v)); item.setToolTip(str(v)); self.table.setItem(i,j,item)
                if j==7:
                    item.setText('');item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable);item.setCheckState(Qt.CheckState.Checked if gp.is_modified(p,pad) else Qt.CheckState.Unchecked)
            if pad==self.pad:target=i
        self.table.setSortingEnabled(True);self.table.sortItems(column,order)
        target=next((i for i in range(self.table.rowCount()) if self.table.item(i,0).text()==self.pad),-1)
        self.busy=False; self.apply_filter(preferred=target)
    def apply_filter(self,*_,preferred=-1):
        if self.busy:return
        self.busy=True; q=self.search.text().casefold(); p=self.studio.p; visible=[]
        for i in range(self.table.rowCount()):
            pad=self.table.item(i,0).text(); hay=' '.join(self.table.item(i,j).text() for j in (0,1,6)).casefold(); show=q in hay and (not self.modified.isChecked() or gp.is_modified(p,pad)); self.table.setRowHidden(i,not show)
            if show:visible.append(i)
        target=preferred if preferred in visible else next((i for i in visible if self.table.item(i,0).text()==self.pad),visible[0] if visible else -1)
        self.table.clearSelection()
        if target>=0:self.table.selectRow(target); self.pad=self.table.item(target,0).text()
        else:self.pad=None
        self.empty.setText('' if visible else 'No matching assigned pins. Assign a GPIO in Pinout or adjust the group and search filters.')
        self.busy=False; self.refresh_detail()
        if self.isVisible() and self.pad:
            self.studio.selected=self.pad; self.studio.refresh_pin(); self.studio.package.draw(self.studio.p,self.pad,self.per)
    def pick(self):
        if self.busy:return
        selected=self.table.selectedItems(); self.pad=self.table.item(selected[0].row(),0).text() if selected else None; self.refresh_detail()
        if self.pad:
            self.studio.selected=self.pad; self.studio.refresh_pin(); self.studio.package.draw(self.studio.p,self.pad,self.per)
    def focus_pad(self,pad):
        match=next((g for p,r,g in self.data if p==pad),None)
        if match is None:return False
        self.pad=pad
        if self.per=='GPIO':
            for i in range(self.groups.count()):
                if self.groups.tabText(i)==match:
                    with QSignalBlocker(self.groups):self.groups.setCurrentIndex(i)
                    break
        with QSignalBlocker(self.search), QSignalBlocker(self.modified):self.search.clear(); self.modified.setChecked(False)
        self.populate(); return self.pad==pad
    def refresh_detail(self):
        p=self.studio.p; self.busy=True
        try:
            valid=self.pad in p.assignments; self.detail.setEnabled(valid); self.detail.setTitle(f'{self.pad} Configuration' if valid else 'Pin Configuration')
            if not valid:
                self.signal.setText('Select a signal above'); self.label.clear(); self.lock.setChecked(False)
                for c in self.fields.values():c.setCurrentIndex(-1)
                return
            s=gp.settings(p,self.pad); locked=s['locked']; self.signal.setText(p.db.routes[p.assignments[self.pad]].logical_signal)
            for k,value,editable in [('Direction',s['direction'],s['gpio']),('Pull',s['pull'],s['pull_supported']),('Initial level',s['level'],s['output']),('Slew rate',s['slew'],s['slew_supported'])]:
                c=self.fields[k]; c.setCurrentText(value); c.setEnabled(editable and not locked)
                if k=='Direction':
                    for i in range(c.count()):c.model().item(i).setEnabled(not s['gpio'] or c.itemText(i) in (('Input',) if s['input_only'] else ('Input','Output')))
                elif editable:
                    for i in range(c.count()):c.model().item(i).setEnabled(c.itemText(i)!='n/a')
            self.label.setText(s['label']); self.label.setEnabled(not locked); self.lock.setChecked(locked)
        finally:self.busy=False
    def update(self,key,value):
        if self.busy or not self.pad:return
        try:gp.change(self.studio.p,self.pad,key,value)
        except ValueError as e:self.studio.error(e);self.refresh_detail();return
        self.studio.changed(); self.studio.refresh_pin()
