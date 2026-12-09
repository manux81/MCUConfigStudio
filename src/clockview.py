from PySide6.QtCore import Qt,QPointF
from PySide6.QtGui import QColor,QPen,QBrush,QPainter,QPainterPath,QFont,QPolygonF
from PySide6.QtWidgets import QGraphicsScene,QGraphicsView,QWidget,QHBoxLayout,QLabel,QComboBox,QDoubleSpinBox,QSpinBox,QGraphicsProxyWidget
from clockplan import SYSTEM,muxes

class ClockView(QGraphicsView):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.setScene(QGraphicsScene(self));self.setRenderHint(QPainter.RenderHint.Antialiasing);self.setBackgroundBrush(QColor('#ffffff'));self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag);self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse);self.device=None;self.rebuild()
    def text(self,t,x,y,size=10,bold=False):
        i=self.scene().addSimpleText(t,QFont('Arial',size,QFont.Weight.Bold if bold else QFont.Weight.Normal));i.setBrush(QBrush(QColor('#304b61')));i.setPos(x,y);return i
    def widget(self,key,x,y,w,choices=None,bounds=None,decimal=False):
        if choices:
            a=QComboBox();a.addItems(choices);a.currentTextChanged.connect(lambda val,k=key:self.studio.clock_change(k,val))
        else:
            a=QDoubleSpinBox() if decimal else QSpinBox();a.setRange(*bounds)
            if decimal:a.setDecimals(3);a.setSuffix(' MHz')
            a.valueChanged.connect(lambda val,k=key:self.studio.clock_change(k,val))
        a.setFixedSize(w,30);a.setStyleSheet('background:#f2f7fb;color:#173e60;border:1px solid #98b8d0;font-size:12px;');p=self.scene().addWidget(a);p.setPos(x,y);p.setZValue(3);self.studio.clock_widgets[key]=a
    def output(self,name,x,y,w=190):
        a=QLabel();a.setAlignment(Qt.AlignmentFlag.AlignCenter);a.setFixedSize(w,30);p=self.scene().addWidget(a);p.setPos(x,y);p.setZValue(3);self.studio.clock_results[name]=a
    def line(self,x,y,x2,y2,tag=None):
        path=QPainterPath(QPointF(x,y));mid=(x+x2)/2;path.lineTo(mid,y);path.lineTo(mid,y2);path.lineTo(x2,y2)
        item=self.scene().addPath(path,QPen(QColor('#8caabd'),1.5));item.setZValue(-1);self.paths.append((item,tag))
    def panel(self,title,x,y,w,h):
        self.scene().addRect(x,y,w,h,QPen(QColor('#c9d9e5')),QBrush(QColor('#f8fafc'))).setZValue(-2);self.text(title,x+12,y+8,11,True)
    def mux_symbol(self,x,y,h):
        pts=[QPointF(x,y),QPointF(x+38,y+14),QPointF(x+38,y+h-14),QPointF(x,y+h)]
        self.scene().addPolygon(QPolygonF(pts),QPen(QColor('#8ba5b6'),1.2),QBrush(QColor('#e9f1f5')))
    def route_block(self,x,y,i,out,sources,limit):
        # Named nets avoid crossing hundreds of connections. Each input is
        # electrically distinct; selection changes the corresponding path.
        h=max(106,24+len(sources)*20);self.panel(f'MUX {i:02}  /  {out}',x,y,645,h+52)
        my=y+32;mx=x+215;mh=max(48,20*len(sources)+8);center=my+mh/2
        self.mux_symbol(mx,my,mh)
        for j,src in enumerate(sources):
            yy=my+14+j*20;self.text(src,x+12,yy-9,9);self.line(x+172,yy,mx,yy,(f'mux{i}_src',src));self.scene().addEllipse(mx+8,yy-4,8,8,QPen(QColor('#7b96a8')),QBrush(QColor('white')))
        self.widget(f'mux{i}_src',x+12,y+h+15,243,choices=sources)
        self.line(mx+38,center,x+290,center);self.text('DIV',x+298,center-24,9,True);self.widget(f'mux{i}_div',x+290,center-13,64,bounds=(1,limit));self.line(x+354,center,x+425,center);self.output(out,x+425,center-15,190)
        return h+62
    def search(self,query):
        query=query.strip().casefold();matches=[(n,w) for n,w in self.studio.clock_results.items() if query and query in n.casefold()];
        if matches:
            proxy=matches[0][1].graphicsProxyWidget()
            if proxy:self.centerOn(proxy)
        return len(matches)
    def rebuild(self):
        # Detach embedded widgets before clearing their proxies. Qt/Shiboken can
        # otherwise destroy a widget twice when a device switch rebuilds the scene.
        for item in self.scene().items():
            if isinstance(item,QGraphicsProxyWidget):
                widget=item.widget()
                if widget is not None:
                    widget.blockSignals(True)
                    item.setWidget(None)
                    widget.deleteLater()
        self.device=self.studio.p.device;self.studio.clock_widgets.clear();self.studio.clock_results.clear();self.paths=[];self.scene().clear()
        self.text(self.device+'   /   Clock configuration',20,10,17,True);self.text('RM rev 11 · figures 59, 60, 68–69 · Table 121 · integer PLL planning',20,43,10)
        self.panel('CLOCK SOURCES / PLLDIG',20,80,650,330)
        self.text('FXOSC (reference)',35,120);self.widget('fxosc',35,145,130,bounds=(8,40),decimal=True)
        self.text('RDIV',190,120);self.widget('pll_pre',190,145,80,bounds=(1,7));self.text('MFI',290,120);self.widget('pll_mult',290,145,80,bounds=(1,255));self.text('ODIV2',390,120);self.widget('pll_odiv',390,145,85,bounds=(1,63))
        self.text('PHI0 divider',495,120);self.widget('pll_post',495,145,75,bounds=(1,16));self.output('PLL_PHI0_CLK',480,185,175)
        self.text('PHI1 divider',495,228);self.widget('pll_phi1_div',495,250,75,bounds=(1,16));self.output('PLL_PHI1_CLK',480,290,175)
        for a,b in [(165,190),(270,290),(370,390),(475,495)]:self.line(a,160,b,160)
        self.line(475,160,495,265);self.line(570,160,580,185);self.line(570,265,580,290)
        self.text('VCO',290,185);self.output('VCO_CLK',290,210,160)
        self.text('FIRC',35,225);self.output('FIRC_CLK',35,250,130);self.text('SIRC',35,295);self.output('SIRC_CLK',35,320,130);self.text('SXOSC',190,295);self.output('SXOSC_CLK',190,320,130)
        self.panel('MC_CGM MUX 0  /  SYSTEM DOMAINS',690,80,650,330);self.text('Select source',710,120);self.widget('source',710,145,145,choices=['FIRC','PLL']);self.output('SYSTEM_MUX',710,185,145)
        for i,(name,key,limit) in enumerate(SYSTEM):
            y=120+i*39;self.text(name,890,y+4);self.widget(key,1080,y,65,bounds=(1,limit));self.output(name,1155,y,170);self.line(855,200,890,y+15);self.line(1145,y+15,1155,y+15)
        self.line(165,265,710,160,'FIRC');self.line(655,200,710,160,'PLL')
        y0=440
        if self.device=='S32K358':
            self.panel('PLL_AUX  /  integer mode',20,y0,1320,125)
            for i,(k,label,limit) in enumerate([('aux_pre','RDIV',7),('aux_mult','MFI',255),('aux_odiv','ODIV2',63),('aux_phi0','PHI0 /',32),('aux_phi1','PHI1 /',32),('aux_phi2','PHI2 /',32)]):
                x=35+i*100;self.text(label,x,y0+35);self.widget(k,x,y0+60,75,bounds=(1,limit))
            for i in range(3):self.output(f'PLL_AUX_PHI{i}_CLK',670+i*215,y0+60,200)
            y0+=145
        self.text('MC_CGM  /  Peripheral clock selectors',20,y0,13,True)
        self.text('Named nets identify the clock source; blue paths show selected inputs. Frequencies are calculated, not measured.',20,y0+28,10)
        ys=[y0+60,y0+60]
        for n,(i,out,sources,limit) in enumerate(muxes(self.device)):
            col=0 if ys[0]<=ys[1] else 1
            ys[col]+=self.route_block(20+col*675,ys[col],i,out,sources,limit)
        end=max(ys)+10
        self.text('External Ethernet clocks (planning inputs)',25,end);self.text('RX',390,end);self.widget('eth_rx',420,end,130,bounds=(1,125),decimal=True);self.text('TX',570,end);self.widget('eth_tx',600,end,130,bounds=(1,125),decimal=True)
        self.panel('RTC  /  Counter clock',20,end+55,1320,85);self.widget('rtc_src',180,end+95,240,choices=['SIRC_CLK','SXOSC_CLK','FIRC_CLK','FXOSC_CLK']);self.output('RTC_CLK',440,end+95,180);self.widget('rtc_div',650,end+95,100,choices=['1','32','512','16384']);self.output('RTC_COUNTER_CLK',790,end+95,200);self.line(420,end+110,440,end+110);self.line(620,end+110,650,end+110);self.line(750,end+110,790,end+110);self.scene().setSceneRect(0,0,1360,end+155)
    def update_paths(self,source):
        for item,tag in self.paths:
            active=(self.studio.p.clock.get(tag[0])==tag[1]) if isinstance(tag,tuple) else tag in (None,source)
            item.setPen(QPen(QColor('#1386c0' if active else '#c4cdd4'),2 if active else 1))
    def fit(self):
        # Fit horizontally: preserve readable controls; scroll vertically through clock domains.
        self.resetTransform();factor=max(.25,(self.viewport().width()-24)/self.sceneRect().width());self.scale(factor,factor);self.verticalScrollBar().setValue(0)
    def wheelEvent(self,e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor=1.13 if e.angleDelta().y()>0 else 1/1.13;self.scale(factor,factor);e.accept()
        else:super().wheelEvent(e)
