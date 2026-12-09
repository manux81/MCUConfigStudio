"""Home page: existing projects, new project, device support.

The page only navigates; it never configures the MCU by itself.
"""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
                               QWidget)

import boards
import catalog


class HomeView(QWidget):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.setObjectName('homePage')
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 22)
        outer.setSpacing(14)
        title = QLabel('MCU Configuration Studio')
        title.setObjectName('homeTitle')
        outer.addWidget(title)
        caption = QLabel('Configure NXP S32K3 pins, clocks and peripherals, then generate an '
                         'RTD-based project. Opening a project or a page never changes your MCU '
                         'configuration on its own.')
        caption.setWordWrap(True)
        outer.addWidget(caption)

        grid = QGridLayout()
        grid.setSpacing(16)
        outer.addLayout(grid, 1)

        existing = QGroupBox('Existing projects')
        el = QVBoxLayout(existing)
        self.open_button = self._button('Open existing project…', studio.open, 'homeOpen')
        el.addWidget(self.open_button)
        el.addWidget(QLabel('Recent projects'))
        self.recent = QListWidget()
        self.recent.setObjectName('homeRecent')
        self.recent.itemActivated.connect(self._open_recent)
        el.addWidget(self.recent, 1)
        self.continue_button = self._button('Continue current project', studio.show_workspace,
                                            'homeContinue')
        el.addWidget(self.continue_button)
        grid.addWidget(existing, 0, 0)

        new = QGroupBox('New project')
        nl = QVBoxLayout(new)
        nl.addWidget(QLabel('I need to:'))
        self.mcu_button = self._button('Start my project from MCU…', studio.new_from_mcu, 'homeMcu')
        self.board_button = self._button('Start my project from board…', studio.select_board,
                                         'homeBoard')
        nl.addWidget(self.mcu_button)
        nl.addWidget(self._button('Add MCU…', studio.add_mcu, 'homeAddMcu'))
        nl.addWidget(self.board_button)
        hint = QLabel('Boards: ' + ', '.join(boards.names()) + '. Board defaults are applied '
                      'only after you confirm them.')
        hint.setWordWrap(True)
        nl.addWidget(hint)
        nl.addStretch()
        self.guide_button = self._button('Getting started guide…',
                                         lambda: studio.show_getting_started(), 'homeGuide')
        nl.addWidget(self.guide_button)
        grid.addWidget(new, 0, 1)

        support = QGroupBox('Device support')
        sl = QVBoxLayout(support)
        self.support = QLabel()
        self.support.setObjectName('homeSupport')
        self.support.setWordWrap(True)
        self.support.setTextFormat(Qt.TextFormat.PlainText)
        sl.addWidget(self.support)
        sl.addStretch()
        grid.addWidget(support, 0, 2)
        for column in range(3):
            grid.setColumnStretch(column, 1)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        outer.addWidget(line)
        footer = QHBoxLayout()
        footer.addWidget(QLabel('Hardware semantics follow the NXP S32K3XXRM reference manual and data sheet.'))
        footer.addStretch()
        outer.addLayout(footer)
        self.refresh()

    def _button(self, text, slot, name):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setMinimumHeight(34)
        button.clicked.connect(lambda *_: slot())
        return button

    def _open_recent(self, item):
        self.studio.open_path(item.data(Qt.ItemDataRole.UserRole))

    def refresh(self):
        self.recent.clear()
        for path in self.studio.recent_projects():
            item = QListWidgetItem(Path(path).name + '   —   ' + str(Path(path).parent))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            self.recent.addItem(item)
        if not self.recent.count():
            placeholder = QListWidgetItem('No recent projects')
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.recent.addItem(placeholder)
        lines = []
        for info in catalog.devices():
            counts = info['counts']
            ethernet = 'EMAC' if counts['EMAC'] else 'GMAC' if counts['GMAC'] else 'no Ethernet'
            speed=('up to %s MHz' % info['core_mhz']) if info['core_mhz'] else '(clock limits unverified)'
            lines.append('%s · %s %s · %s (%d pads routed)\n   CAN ×%d, LPUART ×%d, '
                         'LPSPI ×%d, LPI2C ×%d, ADC ×%d, %s'
                         % (info['device'], info['core'], speed, info['package'],
                            info['gpio_pads'], counts['CAN'], counts['LPUART'], counts['LPSPI'],
                            counts['LPI2C'], counts['ADC'], ethernet))
        self.support.setText('\n\n'.join(lines) + '\n\nCounts come from the imported NXP IOMUX '
                             'databases. RTD code generation currently targets S32K344.')
        self.continue_button.setText('Continue current project (%s · %s)'
                                     % (self.studio.p.device, self.studio.p.name))
