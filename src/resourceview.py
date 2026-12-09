from PySide6.QtWidgets import *
from PySide6.QtCore import Qt
import resources
from ui_helpers import resource_matches

class ResourceView:
    """Two persistent pages sharing the project's resource model, embedded in the configuration tabs."""
    def __init__(self, studio):
        self.studio=studio; self.busy=False; self.context=None
        self.dma_page=QWidget(); l=QVBoxLayout(self.dma_page); l.setContentsMargins(6,6,6,6)
        self.dma_title=QLabel('DMA request allocation'); l.addWidget(self.dma_title)
        h=QHBoxLayout(); self.dma_mux=QComboBox(); self.dma_mux.addItems(['All channels','DMAMUX 0','DMAMUX 1']); h.addWidget(self.dma_mux); self.show_free=QCheckBox('Show unallocated channels'); h.addWidget(self.show_free); h.addStretch(); l.addLayout(h)
        self.dma=QTableWidget(32,5); self.dma.setHorizontalHeaderLabels(['eDMA','MUX','Local','DMA request / slot','PIT trigger']); self.dma.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch); self.dma.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.dma.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.dma.verticalHeader().hide(); l.addWidget(self.dma,1)
        for j,w in [(0,55),(1,45),(2,48),(4,85)]:self.dma.setColumnWidth(j,w)
        h=QHBoxLayout(); add=QPushButton('Add'); add.clicked.connect(self.add_dma); delete=QPushButton('Delete');delete.clicked.connect(self.delete_dma);h.addWidget(add);h.addWidget(delete);h.addStretch();l.addLayout(h)
        note=QLabel('Request routing only. TCD, transfer size and direction require driver-specific configuration.');note.setWordWrap(True);l.addWidget(note)
        self.show_free.toggled.connect(self.apply_dma_filter);self.dma_mux.currentIndexChanged.connect(self.apply_dma_filter)
        self.irq_page=QWidget(); il=QVBoxLayout(self.irq_page);il.setContentsMargins(6,6,6,6)
        self.irq_title=QLabel('NVIC interrupt table'); il.addWidget(self.irq_title)
        bar=QHBoxLayout();self.filter=QLineEdit();self.filter.setPlaceholderText('Search interrupt or IRQ');bar.addWidget(self.filter,1);self.enabled_only=QCheckBox('Enabled only');bar.addWidget(self.enabled_only);il.addLayout(bar)
        grouping=QHBoxLayout();grouping.addWidget(QLabel('Priority grouping (whole project)'));self.priority_group=QComboBox()
        for pre,sub in ((4,0),(3,1),(2,2),(1,3),(0,4)):self.priority_group.addItem(f'{pre} preemption bits / {sub} subpriority bits',7-pre)
        grouping.addWidget(self.priority_group,1);il.addLayout(grouping);self.priority_group.currentIndexChanged.connect(self.group_changed)
        self.nvic=QTableWidget(0,5);self.nvic.setObjectName('nvicTable');self.nvic.setHorizontalHeaderLabels(['IRQ','NVIC interrupt table','Enable','Preemption\npriority','Subpriority']);self.nvic.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);self.nvic.setColumnWidth(0,48);self.nvic.setColumnWidth(2,64);self.nvic.setColumnWidth(3,105);self.nvic.setColumnWidth(4,82);self.nvic.verticalHeader().hide();self.nvic.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);il.addWidget(self.nvic,1)
        self.irq_note=QLabel('Four implemented priority bits. Lower numbers have higher priority. Priority grouping applies to the whole project. Core routing, ISR and NVIC initialization code are not generated.');self.irq_note.setWordWrap(True);il.addWidget(self.irq_note)
        self.irq_empty=QLabel();self.irq_empty.setWordWrap(True);il.addWidget(self.irq_empty)
        self.filter.textChanged.connect(self.refresh_irq);self.enabled_only.toggled.connect(self.refresh_irq)
    def item(self,v):return QTableWidgetItem(str(v))
    def set_context(self,per):
        context=None if per in (None,'DMA','NVIC','GPIO') else per
        if self.context!=context:
            self.context=context; self.filter.blockSignals(True);self.filter.clear();self.filter.blockSignals(False)
        self.dma_title.setText((context+' — ' if context else '')+'DMA request allocation')
        self.irq_title.setText((context+' — ' if context else '')+'NVIC interrupt table')
        self.refresh()
    def refresh(self):
        self.busy=True;p=self.studio.p
        for ch in range(32):
            for j,v in enumerate((ch,ch//16,ch%16)):self.dma.setItem(ch,j,self.item(v))
            c=QComboBox();choices=resources.dma_choices(p.device,ch);d=p.dma.get(str(ch),{});active=d.get('slot',0)
            for k,v in sorted(choices.items(),key=lambda x:int(x[0])):
                if int(k) in (0,active) or resource_matches(v,self.context):c.addItem(f'{k} — {v}',int(k))
            c.setCurrentIndex(c.findData(active));self.dma.setCellWidget(ch,3,c)
            b=QCheckBox();b.setChecked(d.get('periodic',False));b.setEnabled(ch%16<4 and active!=0);self.dma.setCellWidget(ch,4,b)
            foreign=bool(self.context and active and not resource_matches(choices.get(str(active),''),self.context))
            c.setEnabled(not foreign);b.setEnabled(not foreign and b.isEnabled())
            c.currentIndexChanged.connect(lambda _,ch=ch,c=c,b=b:self.dma_changed(ch,c,b));b.toggled.connect(lambda _,ch=ch,c=c,b=b:self.dma_changed(ch,c,b))
        self.busy=False;self.apply_dma_filter();self.refresh_irq()
    def apply_dma_filter(self,*_):
        p=self.studio.p; mux=self.dma_mux.currentIndex()
        for ch in range(32):
            slot=p.dma.get(str(ch),{}).get('slot',0); choices=resources.dma_choices(p.device,ch)
            match=slot and resource_matches(choices.get(str(slot),''),self.context)
            free=not slot and self.show_free.isChecked() and any(int(k) and resource_matches(v,self.context) for k,v in choices.items())
            self.dma.setRowHidden(ch,not ((mux==0 or ch//16==mux-1) and (match or free)))
    def add_dma(self):
        p=self.studio.p; mux=self.dma_mux.currentIndex(); candidates=[]
        for ch in range(32):
            if str(ch) in p.dma or (mux and ch//16!=mux-1):continue
            for k,label in resources.dma_choices(p.device,ch).items():
                if int(k) and resource_matches(label,self.context):candidates.append((ch,int(k),label))
        if not candidates: self.studio.error('No free matching DMA route.');return
        dialog=QDialog(self.studio);dialog.setWindowTitle('Add DMA request');form=QFormLayout(dialog)
        request=QComboBox(dialog); channel=QComboBox(dialog);labels=sorted({label for _,_,label in candidates});request.addItems(labels)
        def fill(*_):
            channel.clear()
            for ch,slot,label in candidates:
                if label==request.currentText():channel.addItem(f'eDMA {ch}  /  DMAMUX {ch//16}, slot {slot}',(ch,slot))
        request.currentTextChanged.connect(fill);fill();form.addRow('Request',request);form.addRow('Free channel',channel)
        btn=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);btn.accepted.connect(dialog.accept);btn.rejected.connect(dialog.reject);form.addRow(btn)
        if dialog.exec()==QDialog.DialogCode.Accepted and channel.currentData():
            ch,slot=channel.currentData();resources.set_dma(p,ch,slot);self.studio.dirty=True;self.refresh();self.studio.refresh_status();self.studio.refresh_tree();self.dma.selectRow(ch)
    def delete_dma(self):
        ch=self.dma.currentRow();p=self.studio.p
        if ch<0 or self.dma.isRowHidden(ch) or str(ch) not in p.dma:return
        resources.set_dma(p,ch,0);self.studio.dirty=True;self.refresh();self.studio.refresh_status();self.studio.refresh_tree()
    def dma_changed(self,ch,c,b):
        if self.busy:return
        slot=c.currentData()
        if slot is None:return
        b.blockSignals(True)
        if slot==0:b.setChecked(False)
        b.setEnabled(ch%16<4 and slot!=0);b.blockSignals(False)
        resources.set_dma(self.studio.p,ch,slot,b.isChecked());self.studio.dirty=True;self.apply_dma_filter();self.studio.refresh_status();self.studio.refresh_tree()
    def group_changed(self,*_):
        if self.busy:return
        self.studio.p.project_settings['nvic_prigroup']=self.priority_group.currentData();self.studio.dirty=True;self.refresh_irq();self.studio.refresh_status()
    def refresh_irq(self,*_):
        self.busy=True;p=self.studio.p;q=self.filter.text().casefold()
        self.priority_group.setCurrentIndex(self.priority_group.findData(p.project_settings.get('nvic_prigroup',3)))
        pre_bits,sub_bits=resources.priority_layout(p)
        rows=[(k,' / '.join(v)) for k,v in sorted(resources.resources(p.device)['irq'].items(),key=lambda x:int(x[0])) if q in (k+' '+' '.join(v)).casefold() and any(resource_matches(x,self.context) for x in v) and (not self.enabled_only.isChecked() or k in p.irq)]
        # Hide replaced editors before Qt's deferred destruction, so an old
        # spinbox cannot briefly paint over the IRQ/name cells on regrouping.
        for row in range(self.nvic.rowCount()):
            for col in (2,3,4):
                old=self.nvic.cellWidget(row,col)
                if old:old.hide()
        self.nvic.clearContents();self.nvic.setRowCount(len(rows))
        for row,(k,label) in enumerate(rows):
            self.nvic.setItem(row,0,self.item(k));self.nvic.setItem(row,1,self.item(' / '.join(part.split(' · ',1)[0] for part in label.split(' / '))));self.nvic.item(row,1).setToolTip(label)
            pre,sub=resources.split_priority(p,p.irq.get(k,{}).get('priority',0))
            b=QCheckBox();b.setChecked(k in p.irq)
            s=QSpinBox();s.setRange(0,(1<<pre_bits)-1);s.setValue(pre);s.setEnabled(b.isChecked() and pre_bits>0)
            t=QSpinBox();t.setRange(0,(1<<sub_bits)-1);t.setValue(sub);t.setEnabled(b.isChecked() and sub_bits>0)
            self.nvic.setCellWidget(row,2,b);self.nvic.setCellWidget(row,3,s);self.nvic.setCellWidget(row,4,t)
            for widget in (s,t):widget.setToolTip('Logical priority (4 bits): '+str(p.irq.get(k,{}).get('priority',0)))
            b.toggled.connect(lambda _,k=k,b=b,s=s,t=t:self.irq_changed(k,b,s,t))
            s.valueChanged.connect(lambda _,k=k,b=b,s=s,t=t:self.irq_changed(k,b,s,t));t.valueChanged.connect(lambda _,k=k,b=b,s=s,t=t:self.irq_changed(k,b,s,t))
        self.irq_empty.setText('' if rows else 'No matching interrupts in the imported MCU resource table. Clear the filters or select NVIC for the complete list.')
        self.busy=False
    def irq_changed(self,k,b,s,t):
        if self.busy:return
        pre_bits,sub_bits=resources.priority_layout(self.studio.p);s.setEnabled(b.isChecked() and pre_bits>0);t.setEnabled(b.isChecked() and sub_bits>0);resources.set_irq(self.studio.p,int(k),b.isChecked(),resources.encode_priority(self.studio.p,s.value(),t.value()));self.studio.dirty=True;self.studio.refresh_status();self.studio.refresh_tree()
        if self.enabled_only.isChecked() and not b.isChecked():
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0,self.refresh_irq)
