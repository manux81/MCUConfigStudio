from PySide6.QtCore import Qt
from PySide6.QtWidgets import *
from config import category,conflicting_peripherals
from projectplan import system_modules
from ui_helpers import CATEGORY_ORDER
import clockplan,middleware

class SystemView(QScrollArea):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.setWidgetResizable(True);self.setFrameShape(QFrame.Shape.NoFrame)
        self.page=QWidget();self.layout=QVBoxLayout(self.page);self.layout.setContentsMargins(12,12,12,12);self.setWidget(self.page)
    def refresh(self):
        while self.layout.count():
            item=self.layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        p=self.studio.p;title=QLabel('System overview   ·   '+p.device);title.setObjectName('systemHeading');self.layout.addWidget(title)
        caption=QLabel('Configured components · click a component to edit its settings');caption.setWordWrap(True);self.layout.addWidget(caption)
        summary=QGroupBox('Clock, interrupts and DMA');sl=QHBoxLayout(summary)
        clock=clockplan.DEFAULT|p.clock;freq=clockplan.evaluate(clock,p.device);warn=clockplan.warnings(clock,p.device)
        b=QPushButton(f"Clock  ·  SYSCLK {'PLL_PHI0' if clock['source']=='PLL' else 'FIRC'}  ·  CORE {freq['CORE_CLK']:g} MHz"+('  ✖' if warn else '  ✓'));b.setObjectName('systemWarning' if warn else 'systemComponent');b.setToolTip('; '.join(warn) or 'No checked clock range violations');b.clicked.connect(lambda:self.studio.select_component('Clocking'));sl.addWidget(b)
        for name,count in (('NVIC',len(p.irq)),('DMA',len(p.dma))):
            n=QPushButton(f'{name}  ·  {count} allocated');n.setObjectName('systemComponent');n.clicked.connect(lambda _,m=name:self.studio.select_component(m));sl.addWidget(n)
        board=p.project_settings.get('board')
        if board:sl.addWidget(QLabel('Board: '+board))
        sl.addStretch();self.layout.addWidget(summary)
        mid=QGroupBox('Middleware and software packs');ml=QVBoxLayout(mid)
        fatfs=middleware.settings(p)
        if fatfs.get('enabled'):
            errors=middleware.validate(p);m=QPushButton('FATFS  ·  '+str(fatfs.get('interface','')).replace('_',' ')+('  !' if errors else '  ✓'));m.setObjectName('systemWarning' if errors else 'systemComponent');m.setToolTip('; '.join(errors) or 'FatFs configuration valid; disk implementation required');m.clicked.connect(lambda:self.studio.select_component('FATFS'));ml.addWidget(m)
        else:ml.addWidget(QLabel('No middleware configured'))
        self.layout.addWidget(mid)
        body=QWidget();grid=QGridLayout(body);grid.setAlignment(Qt.AlignmentFlag.AlignTop);grid.setSpacing(8);self.layout.addWidget(body)
        modules=system_modules(p);core={'GPIO','DMA','NVIC','Clocking','Cortex-M7'};conflicts=conflicting_peripherals(p)
        for col,c in enumerate(CATEGORY_ORDER):
            g=QGroupBox(c);l=QVBoxLayout(g);l.setAlignment(Qt.AlignmentFlag.AlignTop);grid.addWidget(g,0,col)
            ms=sorted(m for m in modules if ('System Core' if m in core else category(m))==c)
            for m in ms:
                conflict=conflicts.get(m,[]);bad=bool(p.missing(m));b=QPushButton(m+('  ✖' if conflict else '  !' if bad else '  ✓'));b.setObjectName('systemWarning' if bad or conflict else 'systemComponent');b.setMinimumWidth(112);b.clicked.connect(lambda _,m=m:self.studio.select_component(m));l.addWidget(b)
                if conflict:b.setToolTip('Pin conflict on '+', '.join(conflict))
                if m=='Cortex-M7':b.setEnabled(False);b.setToolTip('Core-specific configuration not implemented')
            if not ms:l.addWidget(QLabel('—'))
        self.layout.addStretch()
