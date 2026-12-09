from PySide6.QtWidgets import *
from serialview import SerialView
import i2cplan

class I2cView(SerialView):
    """Grouped NXP LPI2C editor sharing the property-tree controls."""
    def __init__(self,studio):
        QWidget.__init__(self);self.studio=studio;self.kind='LPI2C';self.per=None;self.busy=False;self.widgets={};self.rows={};self.groups={}
        layout=QVBoxLayout(self);layout.setContentsMargins(4,2,4,4);layout.setSpacing(4);layout.addWidget(QLabel('Configure the below parameters:'))
        bar=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText('Search parameters');self.search.textChanged.connect(self.filter);bar.addWidget(self.search,1)
        self.calculate=QPushButton('Calculate timing');self.calculate.clicked.connect(self.solve);bar.addWidget(self.calculate);layout.addLayout(bar)
        self.tree=QTreeWidget();self.tree.setObjectName('serialProperties');self.tree.setColumnCount(2);self.tree.setHeaderHidden(True);self.tree.setIndentation(13);self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.Interactive);self.tree.setColumnWidth(1,175);layout.addWidget(self.tree,1)
        self.section('Timing Configuration')
        self.field('Custom timing','Custom timing','bool');self.field('speed_mode','Speed mode','read');self.field('Bus speed (Hz)','Requested bus speed (Hz)','int',(1,400000));self.field('clock_source','Clock source','read');self.field('kernel','Kernel clock','read')
        for key in ('SCL rise (ns)','SDA rise (ns)','FILTSCL','FILTSDA',*i2cplan.TIMING):self.field(key,key,'int',i2cplan.BOUNDS[key])
        for key,label in [('rate','Nominal SCL frequency'),('high','Nominal SCL high time'),('low','Nominal SCL low time'),('timing','MCCR0 timing value')]:self.field(key,label,'read')
        self.section('Slave Features')
        self.field('Address bits','Address length','choice',['7','10']);self.field('Slave address','Primary slave address','int',(0,1023));self.field('General call','General call detection','bool')
        for key,label in [('ADRSTALL','Address stall'),('RXSTALL','Receive stall'),('TXDSTALL','Transmit data stall'),('ACKSTALL','ACK stall')]:self.field(key,label,'bool')
        self.tree.expandAll();self.warning=QLabel();self.warning.setWordWrap(True);layout.addWidget(self.warning)
    def refresh(self,per):
        self.per=per;self.sync_values();self.update_result()
    def sync_values(self):
        if not self.per:return
        self.busy=True
        try:
            d=i2cplan.settings(self.studio.p,self.per)
            for key,w in self.widgets.items():
                if key not in d:continue
                if isinstance(w,QSpinBox):w.setValue(d[key])
                elif isinstance(w,QCheckBox):w.setChecked(d[key])
                elif isinstance(w,QComboBox):w.setCurrentText(str(d[key]))
        finally:self.busy=False
    def change(self,key,value):
        if self.busy or not self.per:return
        p=self.studio.p;d=i2cplan.settings(p,self.per);d[key]=value
        p.params.setdefault(self.per,{}).update(d);self.studio.dirty=True
        self.sync_values();self.update_result();self.studio.refresh_status()
    def solve(self):
        if not self.per:return
        p=self.studio.p;d=i2cplan.settings(p,self.per)
        try:timing=i2cplan.solve(i2cplan.kernel(p),d['Bus speed (Hz)'],d['FILTSCL'],d['FILTSDA'],d['SCL rise (ns)'],d['SDA rise (ns)'])
        except ValueError as e:self.studio.error(e);return
        p.params.setdefault(self.per,{}).update(timing);p.params[self.per]['Custom timing']=True;self.studio.dirty=True;self.refresh(self.per);self.studio.refresh_status()
    def update_result(self):
        if not self.per:return
        self.sync_values();p=self.studio.p;d=i2cplan.settings(p,self.per);r=i2cplan.result(p,self.per);slave=p.modes.get(self.per)=='I2C slave'
        self.calculate.setEnabled(not slave)
        for key in ('Custom timing','Bus speed (Hz)','SCL rise (ns)','SDA rise (ns)','FILTSCL','FILTSDA'):self.widgets[key].setEnabled(not slave)
        for key in i2cplan.TIMING:self.widgets[key].setEnabled(not slave and d['Custom timing'])
        for key in ('Address bits','Slave address','General call','ADRSTALL','RXSTALL','TXDSTALL','ACKSTALL'):self.widgets[key].setEnabled(slave)
        encoded=d['CLKLO']|(d['CLKHI']<<8)|(d['SETHOLD']<<16)|(d['DATAVD']<<24)
        values={'speed_mode':'Standard (≤100 kHz)' if d['Bus speed (Hz)']<=100000 else 'Fast (≤400 kHz)', 'clock_source':'AIPS_SLOW_CLK', 'kernel':f"{r['kernel_hz']:,} Hz",'rate':'External SCL (slave mode)' if slave else f"{r['rate']:,.1f} Hz",'high':f"{r['high_ns']:.1f} ns",'low':f"{r['low_ns']:.1f} ns",'timing':f'0x{encoded:08X}'}
        for key,value in values.items():self.widgets[key].setText(value)
        self.warning.setText((' · '.join(r['warnings'])+'\n' if r['warnings'] else '')+'Nominal digital timing only; verify I2C electrical timing and external pull-ups on the board. RTD initialization is not generated. S32K3XXRM Rev.11, chapter 71.')
