from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QColor,QFont
import canplan

class CanView(QWidget):
    """Compact two-column property inspector, not a collection of large forms."""
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.per=None;self.busy=False;self.widgets={};self.rows={};self.groups={}
        l=QVBoxLayout(self);l.setContentsMargins(4,2,4,4);l.setSpacing(4)
        l.addWidget(QLabel('Configure the below parameters:'))
        h=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText('Search parameters');self.search.textChanged.connect(self.filter);h.addWidget(self.search,1);b=QPushButton('Resolve bit timing');b.clicked.connect(self.calculate);h.addWidget(b);l.addLayout(h)
        self.tree=QTreeWidget();self.tree.setObjectName('canProperties');self.tree.setColumnCount(2);self.tree.setHeaderHidden(True);self.tree.setIndentation(13);self.tree.setRootIsDecorated(True);self.tree.setAlternatingRowColors(False);self.tree.setUniformRowHeights(False);self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.Interactive);self.tree.setColumnWidth(1,190);l.addWidget(self.tree,1)
        def group(title):
            item=QTreeWidgetItem(self.tree,[title,'']);font=item.font(0);font.setBold(True);item.setFont(0,font);item.setFirstColumnSpanned(True);item.setFlags(item.flags()&~Qt.ItemFlag.ItemIsSelectable);self.groups[title]=item;return item
        def field(g,key,label,kind,values=None):
            item=QTreeWidgetItem(g,[label,'']);item.setSizeHint(0,QSize(0,25));self.rows[key]=item
            if kind=='read':a=QLabel();a.setObjectName('canReadOnly');a.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            elif kind=='clock':a=QSpinBox();a.setRange(0,1000000000);a.setReadOnly(True);a.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons);a.setObjectName('canReadOnly');a.setSuffix(' Hz')
            elif kind=='choice':a=QComboBox();a.addItems(values);a.currentTextChanged.connect(lambda v,k=key:self.change(k,v))
            elif kind=='bool':a=QCheckBox('Enabled');a.toggled.connect(lambda v,k=key:self.change(k,v))
            else:
                a=QDoubleSpinBox() if kind=='float' else QSpinBox();a.setRange(*values[:2]);a.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
                if len(values)>2:a.setSuffix(values[2])
                if kind=='float':a.setDecimals(1)
                a.valueChanged.connect(lambda v,k=key:self.change(k,v))
            a.setMinimumHeight(22);self.widgets[key]=a;self.tree.setItemWidget(item,1,a)
        g=group('Bit Timing Parameters')
        for args in [('clock_hz','Protocol Engine clock','clock'),('target','Target baud rate','int',(1000,1000000,' bit/s')),('sample','Target sample point','float',(50,95,' %')),('prescaler','Prescaler (for Time Quantum)','int',(1,256)),('quantum','Time Quantum','read'),('tseg1','Time Quanta in Bit Segment 1','int',(2,16,' tq')),('tseg2','Time Quanta in Bit Segment 2','int',(2,8,' tq')),('bit_time','Time for one Bit','read'),('rate','Baud Rate','read'),('actual_sample','Sample point','read'),('sjw','ReSynchronization Jump Width','int',(1,4,' tq')),('error','Bitrate error','read')]:field(g,*args)
        g=group('Basic Parameters')
        for args in [('busoff','Automatic Bus-Off recovery','bool'),('sampling','CAN bit sampling','choice',['Single','Triple']),('tx_priority','Transmit priority','choice',['CAN ID priority','Lowest buffer first']),('timer_sync','Timer synchronization','bool'),('fifo','Receive FIFO','choice',['Disabled','Legacy RX FIFO','Enhanced RX FIFO']),('interrupt','Controller interrupt (planning)','bool'),('dma','RX FIFO DMA (planning)','bool')]:field(g,*args)
        g=group('Advanced Parameters')
        for args in [('operation','Operating Mode','choice',['Normal','Loopback','Listen only']),('protocol','Protocol','choice',['Classical CAN','CAN FD (planning only)']),('data_target','FD data bitrate target','int',(100000,8000000,' bit/s')),('capacity','Message buffers / Enhanced FIFO','read'),('ctrl1','CTRL1 encoded fields','read')]:field(g,*args)
        self.tree.expandAll();self.warning=QLabel();self.warning.setWordWrap(True);l.addWidget(self.warning)
    def filter(self,query):
        q=query.casefold().strip()
        for group in self.groups.values():
            visible=False
            for i in range(group.childCount()):
                row=group.child(i);match=not q or q in row.text(0).casefold() or q in group.text(0).casefold();row.setHidden(not match);visible|=match
            group.setHidden(not visible)
            if q and visible:group.setExpanded(True)
    def refresh(self,per):
        self.per=per;self.busy=True;d=canplan.plan(self.studio.p,per)
        try:
            for k,a in self.widgets.items():
                if k not in d:continue
                v=d[k]
                if isinstance(a,QComboBox):a.setCurrentText(v)
                elif isinstance(a,QCheckBox):a.setChecked(v)
                elif isinstance(a,(QSpinBox,QDoubleSpinBox)):a.setValue(v)
        finally:self.busy=False
        self.update_result()
    def change(self,k,v):
        if self.busy or not self.per:return
        canplan.plan(self.studio.p,self.per)[k]=v;self.studio.dirty=True;self.update_result();self.studio.refresh_status()
    def calculate(self):
        if not self.per:return
        d=canplan.plan(self.studio.p,self.per)
        try:t=canplan.solve(d['clock_hz'],d['target'],d['sample'])
        except ValueError as e:self.studio.error(e);return
        d.update(prescaler=t.prescaler,tseg1=t.tseg1,tseg2=t.tseg2,sjw=t.sjw);self.studio.dirty=True;self.refresh(self.per);self.studio.refresh_status()
    def update_result(self):
        d=canplan.plan(self.studio.p,self.per);t=canplan.Timing(*(d[k] for k in ('prescaler','tseg1','tseg2','sjw')));clock=d['clock_hz'];rate=t.bitrate(clock);err=100*(rate/d['target']-1);valid=t.valid() and clock>0
        for k,v in {'quantum':f'{1e9*t.prescaler/clock:.2f} ns' if clock else 'No clock','bit_time':f'{1e9/rate:.2f} ns' if rate else '—','rate':f'{rate:,.1f} bit/s','actual_sample':f'{t.sample:.2f} %','error':f'{err:+.3f} %','ctrl1':', '.join(f'{k}={v}' for k,v in t.fields().items()) if valid else 'Invalid timing'}.items():self.widgets[k].setText(v)
        mb,enh=canplan.capabilities(self.studio.p.device,self.per);self.widgets['capacity'].setText(f'{mb} MB / {"20 entries" if enh else "not available"}')
        w=[]
        if not valid:w.append('Invalid Classical CAN timing or PE clock')
        if abs(err)>0.5:w.append('Bitrate differs from target by more than 0.5%')
        if d['protocol']!='Classical CAN':w.append('FD timing is not generated')
        if d['fifo']=='Enhanced RX FIFO' and not enh:w.append('Enhanced FIFO is unavailable on this instance')
        if d['dma'] and d['fifo']=='Disabled':w.append('DMA requires RX FIFO')
        if valid:
            try:canplan.ctrl1(t,d)
            except ValueError as e:w.append(str(e))
        self.warning.setText(' · '.join(w) or 'Classical CAN · CTRL1 timing, from Clock Configuration');self.warning.setStyleSheet('color:#a33b28;' if w else 'color:#607787;')
        self.widgets['data_target'].setEnabled(d['protocol']!='Classical CAN')
