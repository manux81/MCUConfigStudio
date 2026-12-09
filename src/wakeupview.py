from PySide6.QtCore import QTimer
from PySide6.QtWidgets import *
import wakeupplan

class WakeupView(QWidget):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.checks={}
        self.mode_widget=QScrollArea();self.mode_widget.setWidgetResizable(True);self.mode_widget.setFrameShape(QFrame.Shape.NoFrame)
        layout=QVBoxLayout(self);layout.setContentsMargins(6,4,6,4)
        self.search=QLineEdit();self.search.setPlaceholderText('Search wake-up channel / pad');self.search.textChanged.connect(self.filter);layout.addWidget(self.search)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['External pin','WKPU source','Pad','Edge','Filter','Interrupt']);self.table.verticalHeader().hide();self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);self.table.horizontalHeader().setStretchLastSection(True);self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);layout.addWidget(self.table,1)
        note=QLabel('External pin WKPU[n] maps to wake-up source n+4; sources 0–3 are internal. This page configures external pins present in the imported package map. SIUL2 input enable/pulls, WKPU clocks and low-power entry must also be initialized by the firmware backend. The interrupt request does not configure NVIC automatically. Internal sources, NMI and shared-source DCM selectors are not configured here. S32K3XXRM Rev. 11, chapter 48.');note.setWordWrap(True);layout.addWidget(note)
    def refresh(self):
        p=self.studio.p;body=QWidget();modes=QVBoxLayout(body);modes.setContentsMargins(8,4,8,4);modes.setSpacing(4);self.checks={};self.table.setRowCount(0)
        for channel,options in wakeupplan.channels(p).items():
            route=wakeupplan.selected(p,channel);b=QCheckBox(f'WKPU[{channel}]  ·  '+', '.join(r.pin for r in options));b.setChecked(bool(route));b.toggled.connect(lambda on,c=channel:QTimer.singleShot(0,lambda:self.toggle(c,on)));modes.addWidget(b);self.checks[channel]=b
            if not route:continue
            row=self.table.rowCount();self.table.insertRow(row);d=wakeupplan.settings(p,channel)
            for col,value in enumerate((f'WKPU[{channel}]',str(channel+4),route.pin)):self.table.setItem(row,col,QTableWidgetItem(value))
            edges=QComboBox();edges.addItems(['Rising','Falling','Both']);edges.setCurrentText(d['Edge']);edges.currentTextChanged.connect(lambda v,c=channel:self.change(c,'Edge',v));self.table.setCellWidget(row,3,edges)
            for col,key in ((4,'Filter'),(5,'Interrupt')):
                b=QCheckBox();b.setChecked(d[key]);b.toggled.connect(lambda v,c=channel,k=key:self.change(c,k,v));self.table.setCellWidget(row,col,b)
        modes.addStretch();old=self.mode_widget.takeWidget();self.mode_widget.setWidget(body)
        if old:old.deleteLater()
        self.filter(self.search.text())
    def toggle(self,channel,on):
        try:wakeupplan.enable(self.studio.p,channel,on)
        except ValueError as e:self.studio.error(e);self.refresh();return
        self.studio.changed();self.refresh()
    def change(self,channel,key,value):
        try:wakeupplan.change(self.studio.p,channel,key,value)
        except ValueError as e:self.studio.error(e);return
        self.studio.dirty=True;self.studio.refresh_status()
    def filter(self,text):
        q=text.casefold().strip()
        for row in range(self.table.rowCount()):self.table.setRowHidden(row,bool(q) and not any(q in self.table.item(row,col).text().casefold() for col in range(3)))
        for b in self.checks.values():b.setVisible(not q or q in b.text().casefold())
