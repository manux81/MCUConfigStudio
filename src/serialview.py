from PySide6.QtCore import Qt,QSize
from PySide6.QtWidgets import *
import serialplan

class SerialView(QWidget):
    """Grouped property editor, with NXP-specific fields."""
    def __init__(self,studio,kind):
        super().__init__();self.studio=studio;self.kind=kind;self.per=None;self.busy=False;self.widgets={};self.rows={};self.groups={}
        layout=QVBoxLayout(self);layout.setContentsMargins(4,2,4,4);layout.setSpacing(4)
        layout.addWidget(QLabel('Configure the below parameters:'))
        bar=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText('Search parameters');self.search.textChanged.connect(self.filter);bar.addWidget(self.search,1)
        self.calculate=QPushButton('Calculate dividers');self.calculate.clicked.connect(self.solve);bar.addWidget(self.calculate);layout.addLayout(bar)
        self.tree=QTreeWidget();self.tree.setObjectName('serialProperties');self.tree.setColumnCount(2);self.tree.setHeaderHidden(True);self.tree.setIndentation(13);self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.Interactive);self.tree.setColumnWidth(1,180);layout.addWidget(self.tree,1)
        if kind=='LPSPI':
            self.section('Basic Parameters')
            self.field('Frame format','Frame format','read');self.field('Frame bits','Data size (bits)','int',(8,4096));self.field('First bit','First bit','choice',['MSB first','LSB first'])
            self.section('Clock Parameters')
            self.field('source','Clock source','read');self.field('kernel','Kernel clock','read');self.field('Frequency (Hz)','Target speed limit (Hz)','int',(1,100000000))
            self.field('PRESCALE','Prescaler exponent (PRESCALE)','int',(0,7));self.field('SCKSET','SCK setup phase (SCKSET)','int',(0,255));self.field('SCKHLD','SCK hold phase (SCKHLD)','int',(0,255));self.field('rate','Actual baud rate','read')
            self.field('CPOL','Clock polarity (CPOL)','choice',['0','1']);self.field('CPHA','Clock phase (CPHA)','choice',['0','1'])
            self.section('Advanced Parameters')
            self.field('PCS','Hardware PCS index','int',(0,7));self.field('PCS polarity','PCS polarity','choice',['Active low','Active high']);self.field('Continuous PCS','Keep hardware PCS asserted','bool')
            for key,label in [('PCSSCK','PCS to SCK delay'),('SCKPCS','SCK to PCS delay'),('SCKSCK','SCK to SCK delay'),('PCSPCS','PCS to PCS delay')]:self.field(key,label+' (register value)','int',(0,255))
            self.field('TX FIFO watermark','TX FIFO watermark (words)','int',(0,3));self.field('RX FIFO watermark','RX FIFO watermark (words)','int',(0,3))
        else:
            self.section('Basic Parameters')
            self.field('Baud rate','Target baud rate (bit/s)','int',(1,20000000));self.field('Data bits','Word length (including parity)','choice',['7','8','9']);self.field('Parity','Parity','choice',['None','Even','Odd']);self.field('Stop bits','Stop bits','choice',['1','2'])
            self.section('Clock Parameters')
            self.field('source','Clock source','read');self.field('kernel','Kernel clock','read');self.field('OSR','Oversampling register (OSR)','int',(3,31));self.field('samples','Oversampling ratio','read');self.field('SBR','Baud rate divisor (SBR)','int',(1,8191));self.field('rate','Actual baud rate','read');self.field('error','Baud rate error','read')
            self.section('Advanced Parameters')
            self.field('Data direction','Data direction','choice',['Receive and transmit','Receive only','Transmit only']);self.field('both_edges','Both-edge sampling','read')
        self.tree.expandAll();self.warning=QLabel();self.warning.setWordWrap(True);layout.addWidget(self.warning)
    def section(self,title):
        self.current=QTreeWidgetItem(self.tree,[title,'']);font=self.current.font(0);font.setBold(True);self.current.setFont(0,font);self.current.setFirstColumnSpanned(True);self.groups[title]=self.current
    def field(self,key,label,kind,values=None):
        row=QTreeWidgetItem(self.current,[label,'']);row.setSizeHint(0,QSize(0,25));self.rows[key]=row
        if kind=='read':w=QLabel();w.setObjectName('serialReadOnly');w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        elif kind=='choice':
            w=QComboBox();w.addItems(values);w.currentTextChanged.connect(lambda v,k=key:self.change(k,v))
        elif kind=='bool':w=QCheckBox('Enabled');w.toggled.connect(lambda v,k=key:self.change(k,v))
        else:
            w=QSpinBox();w.setRange(*values);w.valueChanged.connect(lambda v,k=key:self.change(k,v))
        self.widgets[key]=w;self.tree.setItemWidget(row,1,w)
    def filter(self,text):
        q=text.casefold().strip()
        for name,group in self.groups.items():
            visible=False
            for i in range(group.childCount()):
                row=group.child(i);show=not q or q in name.casefold() or q in row.text(0).casefold();row.setHidden(not show);visible|=show
            group.setHidden(not visible)
            if q and visible:group.setExpanded(True)
    def refresh(self,per):
        self.per=per;self.busy=True;d=serialplan.settings(self.studio.p,per)
        try:
            if self.kind=='LPSPI':self.widgets['PCS'].setMaximum(7 if per=='LPSPI0' else 5 if per=='LPSPI1' else 3)
            for key,w in self.widgets.items():
                if key not in d:continue
                if isinstance(w,QComboBox):w.setCurrentText(str(d[key]))
                elif isinstance(w,QCheckBox):w.setChecked(d[key])
                elif isinstance(w,QSpinBox):w.setValue(d[key])
        finally:self.busy=False
        self.update_result()
    def change(self,key,value):
        if self.busy or not self.per:return
        self.studio.p.params.setdefault(self.per,{}).update(serialplan.settings(self.studio.p,self.per));self.studio.p.params[self.per][key]=value;self.studio.dirty=True;self.update_result();self.studio.refresh_status();self.studio.refresh_tree()
    def solve(self):
        if not self.per:return
        d=serialplan.settings(self.studio.p,self.per);_,hz=serialplan.kernel(self.studio.p,self.per)
        try:
            if self.kind=='LPSPI':a,b,c=serialplan.solve_spi(hz,d['Frequency (Hz)']);changes={'PRESCALE':a,'SCKSET':b,'SCKHLD':c}
            else:a,b=serialplan.solve_uart(hz,d['Baud rate']);changes={'OSR':a,'SBR':b}
        except ValueError as e:self.studio.error(e);return
        self.studio.p.params.setdefault(self.per,{}).update(changes);self.studio.dirty=True;self.refresh(self.per);self.studio.refresh_status()
    def update_result(self):
        if not self.per:return
        p=self.studio.p;d=serialplan.settings(p,self.per);r=serialplan.result(p,self.per)
        for key in ('PRESCALE','SCKSET','SCKHLD','OSR','SBR'):
            if key in self.widgets and key not in p.params.get(self.per,{}):
                w=self.widgets[key];old=w.blockSignals(True);w.setValue(d[key]);w.blockSignals(old)
        values={'Frame format':'Motorola SPI','source':r['source'],'kernel':f"{r['kernel_hz']:,} Hz",'rate':f"{r['rate']:,.3f} bit/s",'error':f"{r['error']:+.3f} %"}
        if self.kind=='LPUART':values.update(samples=str(d['OSR']+1)+' samples',both_edges='Required (OSR 4–7 samples)' if d['OSR']<7 else 'Not required')
        for key,value in values.items():
            if key in self.widgets:self.widgets[key].setText(value)
        if self.kind=='LPSPI':
            master=p.modes.get(self.per)!='Full-duplex slave'
            self.calculate.setEnabled(master)
            for key in ('Frequency (Hz)','PRESCALE','SCKSET','SCKHLD'):self.widgets[key].setEnabled(master)
            if not master:self.widgets['rate'].setText('External SCK (slave mode)')
            hardware=d['Chip select']=='Hardware PCS'
            for key in ('PCS','PCS polarity','Continuous PCS'):self.widgets[key].setEnabled(hardware)
        self.warning.setText(' · '.join(r['warnings']) or 'Calculated from Clock Configuration · S32K3XXRM Rev. 11 · configuration planning')
