"""ADC pages for Qt; edits the shared project planning model."""
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QComboBox,QCheckBox,QSpinBox,QTreeWidget,QTreeWidgetItem,QHeaderView,QTableWidget,QTableWidgetItem,QPushButton,QGroupBox,QScrollArea)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
import adcplan

class AdcView(QWidget):
    def __init__(self, studio, page):
        super().__init__(); self.studio=studio; self.page=page; self.layout_=QVBoxLayout(self);self.layout_.setContentsMargins(4,4,4,4)
    def clear(self):
        while self.layout_.count():
            item=self.layout_.takeAt(0)
            if item.widget(): item.widget().deleteLater()
    def refresh(self, peripheral):
        self.clear(); self.per=peripheral
        if not peripheral:return
        p=self.studio.p; d=adcplan.plan(p,peripheral)
        if self.page=='Parameters':
            self.fields('ADC Settings', [('Resolution (bits)','resolution',[8,10,12,14]),('Conversion mode','conversion',['Normal single','Normal continuous','Injected','BCTU list']),('Trigger source (plan)','trigger',['Software','PIT via TRGMUX','eMIOS via TRGMUX','External / other']),('Calibrate before acquisition','calibrate',None)])
            g=QGroupBox('Sampling by channel group (planning values)');f=QFormLayout(g)
            for name in ('Precision','Standard','External'):
                b=QSpinBox();b.setRange(1,1024);b.setValue(d['sampling'].get(name,16));b.valueChanged.connect(lambda v,n=name:self.sampling(n,v));f.addRow(name+' (cycles)',b)
            self.layout_.addWidget(g)
            self.note('Sampling encoding, ADC clock and trigger routing must be checked against the NXP reference manual.');self.layout_.addStretch()
        elif self.page=='Channels':
            self.note('Select a channel and its physical pad. Assigned pads become green in the package immediately.')
            rows=adcplan.routes(p,peripheral); seq=adcplan.sequence(p,peripheral); current={s:r.name for s,r in seq}
            t=QTableWidget(0,3);t.setHorizontalHeaderLabels(['Channel','Group','Physical pad / routing']);t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);t.verticalHeader().hide()
            for i,s in enumerate(sorted({r.logical_signal for r in rows})):
                t.insertRow(i);suffix=s.split('_',1)[-1];group={'P':'Precision','S':'Standard','E':'External'}.get(suffix[:1],'Verify')
                for j,txt in enumerate((s,group)):
                    item=QTableWidgetItem(txt);item.setFlags(item.flags()&~Qt.ItemFlag.ItemIsEditable)
                    if s in current:item.setBackground(QColor('#d8f1dc'))
                    t.setItem(i,j,item)
                c=QComboBox();c.addItem('Disabled',None)
                for r in [r for r in rows if r.logical_signal==s]:
                    n=next((n for n,pad in p.package_map.items() if pad==r.pin),None)
                    c.addItem(f'{r.pin}  •  '+(f'pin {n}' if n else 'position unknown'),r.name)
                    if r.name==current.get(s):c.setCurrentIndex(c.count()-1)
                c.currentIndexChanged.connect(lambda _,c=c,s=s:self.channel(s,c.currentData()));t.setCellWidget(i,2,c)
            self.layout_.addWidget(t,3)
            g=QGroupBox('Acquisition list');v=QVBoxLayout(g);self.seq=QTreeWidget();self.seq.setHeaderLabels(['List position','Channel','Pad']);self.seq.setRootIsDecorated(False)
            for i,(s,r) in enumerate(seq,1):QTreeWidgetItem(self.seq,[str(i),s,r.pin])
            v.addWidget(self.seq);h=QHBoxLayout();h.addStretch()
            for title,delta in [('Move up',-1),('Move down',1)]:
                b=QPushButton(title);b.setEnabled(d['conversion']=='BCTU list');b.clicked.connect(lambda _,x=delta:self.reorder(x));h.addWidget(b)
            v.addLayout(h);self.layout_.addWidget(g,2);self.note('List order is a BCTU planning order. Normal SAR scan order must be derived from the hardware, not this list.')
        elif self.page=='DMA':
            self.fields('DMA request settings (plan)', [('Enable DMA','dma',None),('Buffer policy','dma_policy',['One buffer','Repeated / circular buffer']),('Scans per buffer','buffer_scans',(1,65536)),('Cache coherency','cache_policy',['Unspecified','Non-cacheable buffer','Explicit cache maintenance'])])
            self.note('Direction: peripheral → memory. eDMA request/channel/TCD and transfer width are intentionally unresolved. A BCTU result may contain metadata, not just a 16-bit ADC value.')
            n=len(adcplan.sequence(p,peripheral)); self.count=QLabel(); self.layout_.addWidget(self.count);self.update_count()
            self.layout_.addStretch()
        elif self.page=='Interrupts':
            self.fields('Interrupt request (plan)', [('Enable acquisition notification','interrupt',None)])
            self.note('IRQ source, NVIC priority and handler mapping require the device database and RTD version.');self.layout_.addStretch()
    def note(self,text):
        l=QLabel(text);l.setWordWrap(True);l.setStyleSheet('color:#4a657c;padding:5px;');self.layout_.addWidget(l)
    def fields(self,title,fields):
        g=QGroupBox(title);f=QFormLayout(g);d=adcplan.plan(self.studio.p,self.per)
        for label,key,options in fields:
            if options is None:
                w=QCheckBox();w.setChecked(d[key]);w.toggled.connect(lambda v,k=key:self.change(k,v))
            elif isinstance(options,tuple):
                w=QSpinBox();w.setRange(*options);w.setValue(d[key]);w.valueChanged.connect(lambda v,k=key:self.change(k,v))
            else:
                w=QComboBox();[w.addItem(str(x),x) for x in options];w.setCurrentIndex(max(0,w.findData(d[key])));w.currentIndexChanged.connect(lambda _,w=w,k=key:self.change(k,w.currentData()))
            f.addRow(label,w)
        self.layout_.addWidget(g)
    def sampling(self,k,v):
        adcplan.plan(self.studio.p,self.per)['sampling'][k]=v;self.studio.dirty=True;self.studio.refresh_status()
    def change(self,k,v):
        adcplan.plan(self.studio.p,self.per)[k]=v;self.studio.dirty=True;self.studio.refresh_status()
        if self.page=='DMA':self.update_count()
        if k=='conversion':self.studio.adc_pages['Channels'].refresh(self.per)
    def update_count(self):
        d=adcplan.plan(self.studio.p,self.per);n=len(adcplan.sequence(self.studio.p,self.per));self.count.setText(f'Planned results per buffer: {n*d["buffer_scans"]} ({n} channels × {d["buffer_scans"]} scans).')
    def channel(self,s,n):
        try:adcplan.set_channel(self.studio.p,self.per,s,n)
        except Exception as e:self.studio.error(e)
        self.studio.changed();self.studio.refresh_config()
    def reorder(self,delta):
        i=self.seq.currentItem()
        if i:
            adcplan.move(self.studio.p,self.per,i.text(1),delta);self.studio.dirty=True;self.refresh(self.per);self.studio.refresh_status()
