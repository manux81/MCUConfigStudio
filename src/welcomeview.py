"""Getting Started dialog shown at startup (Help › Getting Started… reopens it)."""
from PySide6.QtCore import Qt, QSize, QRectF, QPointF, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea,
                               QListWidget, QListWidgetItem, QPushButton,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import gettingstarted as guide

ICONS = guide.ROOT / 'assets' / 'icons'

DONE, PENDING, INFO = '#3aa76d', '#e8a33d', '#8999a4'

STYLE = '''
QDialog#gettingStarted { background: #ffffff; }
QFrame#gsHeader { background: #08294c; }
QFrame#gsHeader QLabel { background: transparent; border: none; }
QLabel#gsTitle { color: #ffffff; font-size: 18px; font-weight: 600; }
QLabel#gsSubtitle { color: #9fd8f2; }
QListWidget#gsSteps { background: #f3f8fb; border: none; padding: 8px 4px; outline: 0; }
QListWidget#gsSteps::item { padding: 8px 6px; border-radius: 6px; color: #224b68; }
QListWidget#gsSteps::item:selected { background: #d8edf6; color: #08294c; }
QLabel#gsStepTitle { color: #08294c; font-size: 17px; font-weight: 600; }
QLabel#gsCounter { color: #8999a4; }
QLabel#gsBody { color: #224b68; }
QLabel#gsNotice { background: #fdf3e3; color: #7a4b0c; border: 1px solid #f0c98a;
                  border-radius: 6px; padding: 8px; }
QFrame#gsFooter { border-top: 1px solid #e3eef3; background: #ffffff; }
QScrollArea#gsPage { background: #ffffff; border: none; }
QWidget#gsPageBody { background: #ffffff; }
QFrame#gsCode { background: #f3f8fb; border: 1px solid #e3eef3; border-radius: 6px; }
QLabel#gsCodeText { color: #12385c; background: transparent; border: none;
    font-family: Menlo, Consolas, monospace; font-size: 12px; }
QToolButton#gsCopy { background: transparent; border: none; border-radius: 4px; padding: 4px; }
QToolButton#gsCopy:hover { background: #d8edf6; }
/* Explicit light colours: the dialog may run without studio.qss (missing
   database at startup) and must stay readable in macOS dark mode. */
QDialog#gettingStarted QCheckBox { color: #224b68; spacing: 8px; }
QDialog#gettingStarted QPushButton { color: #12385c; background: #ffffff;
    border: 1px solid #b9d3df; border-radius: 6px; padding: 6px 18px; min-width: 70px; }
QDialog#gettingStarted QPushButton:hover { background: #eef6fa; }
QDialog#gettingStarted QPushButton:disabled { color: #b9c6cd; border-color: #e3eef3; }
QDialog#gettingStarted QPushButton#gsNext { color: #ffffff; background: #30a5cc;
    border-color: #30a5cc; font-weight: 600; }
QDialog#gettingStarted QPushButton#gsNext:hover { background: #2a93b6; }
'''


def _icon(kind, size=32):
    """Status glyph for the step list: check (done), ring (to do), dot (info)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(3, 3, size - 6, size - 6)
    if kind == 'done':
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(DONE))
        painter.drawEllipse(box)
        pen = QPen(QColor('#ffffff'), size * 0.11)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        k = size / 32.0
        painter.drawPolyline([QPointF(9 * k, 16.5 * k), QPointF(14 * k, 21.5 * k),
                              QPointF(23 * k, 11 * k)])
    elif kind == 'pending':
        painter.setPen(QPen(QColor(PENDING), size * 0.11))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(box.adjusted(2, 2, -2, -2))
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#b9d3df'))
        painter.drawEllipse(box.adjusted(8, 8, -8, -8))
    painter.end()
    return QIcon(pixmap)


class WelcomeDialog(QDialog):

    """Step-by-step setup guide with a live status per step."""

    def __init__(self, parent=None, settings=None, start=None, notice=''):
        super().__init__(parent)
        self.settings = settings
        self.setObjectName('gettingStarted')
        self.setWindowTitle('Getting Started')
        self.setStyleSheet(STYLE)
        self.resize(960, 700)
        self.setMinimumSize(840, 600)
        self.compact = bool(notice)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame(self)
        header.setObjectName('gsHeader')
        hl = QVBoxLayout(header)
        hl.setContentsMargins(24, 16, 24, 14)
        title = QLabel('Getting Started with MCU Configuration Studio', header)
        title.setObjectName('gsTitle')
        subtitle = QLabel('From a fresh install to firmware running on the board, step by step.',
                          header)
        subtitle.setObjectName('gsSubtitle')
        hl.addWidget(title)
        hl.addWidget(subtitle)
        root.addWidget(header)

        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        self.steps = QListWidget(self)
        self.steps.setObjectName('gsSteps')
        self.steps.setFixedWidth(290)
        self.steps.setIconSize(QSize(16, 16))
        self.steps.setWordWrap(True)
        self.steps.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.steps.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        middle.addWidget(self.steps)

        right = QVBoxLayout()
        right.setContentsMargins(28, 20, 28, 12)
        self.notice = QLabel(self)
        self.notice.setObjectName('gsNotice')
        self.notice.setWordWrap(True)
        self.notice.setVisible(bool(notice))
        self.notice.setText(notice)
        right.addWidget(self.notice)
        self.pages = QStackedWidget(self)
        right.addWidget(self.pages, 1)
        middle.addLayout(right, 1)
        root.addLayout(middle, 1)

        footer = QFrame(self)
        footer.setObjectName('gsFooter')
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(24, 10, 24, 14)
        self.show_at_startup = QCheckBox('Show this guide at startup', footer)
        self.show_at_startup.setObjectName('gsShowAtStartup')
        stored = settings.value(guide.SETTING) if settings is not None else None
        self.show_at_startup.setChecked(guide.should_show(stored, environ={}))
        self.show_at_startup.toggled.connect(self._store)
        fl.addWidget(self.show_at_startup)
        fl.addStretch(1)
        self.back = QPushButton('Back', footer)
        self.back.setObjectName('gsBack')
        self.next = QPushButton('Next', footer)
        self.next.setObjectName('gsNext')
        self.next.setDefault(True)
        self.back.clicked.connect(lambda: self.go(self.pages.currentIndex() - 1))
        self.next.clicked.connect(self._next)
        fl.addWidget(self.back)
        fl.addWidget(self.next)
        root.addWidget(footer)

        self.status_labels = []
        for index, step in enumerate(guide.STEPS):
            self.steps.addItem(QListWidgetItem('%d.  %s' % (index + 1, step['title'])))
            scroll = QScrollArea(self)
            scroll.setObjectName('gsPage')
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(self._page(index, step))
            self.pages.addWidget(scroll)
        self.steps.currentRowChanged.connect(self.go)
        self.refresh_status()
        self.go(guide.first_pending() if start is None else start)

    # ----- pages -----
    def _page(self, index, step):
        page = QWidget(self)
        page.setObjectName('gsPageBody')
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        picture = QSvgWidget(str(guide.image(step)), page)
        # 320x200 artwork: x1.4, or x1.2 when the notice banner takes room.
        picture.setFixedSize(*((384, 240) if self.compact else (448, 280)))
        layout.addWidget(picture, 0, Qt.AlignmentFlag.AlignHCenter)
        row = QHBoxLayout()
        title = QLabel(step['title'], page)
        title.setObjectName('gsStepTitle')
        row.addWidget(title)
        row.addStretch(1)
        state = QLabel(page)
        state.setObjectName('gsStatus')
        row.addWidget(state)
        counter = QLabel('Step %d of %d' % (index + 1, len(guide.STEPS)), page)
        counter.setObjectName('gsCounter')
        row.addSpacing(12)
        row.addWidget(counter)
        layout.addLayout(row)
        for kind, content in guide.segments(guide.body(step)):
            if kind == 'code':
                layout.addWidget(self._code_block(content, page))
                continue
            body = QLabel(page)
            body.setObjectName('gsBody')
            body.setWordWrap(True)
            body.setTextFormat(Qt.TextFormat.RichText)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            body.setOpenExternalLinks(True)
            body.setText(content)
            layout.addWidget(body)
        layout.addStretch(1)
        self.status_labels.append(state)
        return page

    def _code_block(self, command, parent):
        """Monospace command with a copy-to-clipboard button."""
        frame = QFrame(parent)
        frame.setObjectName('gsCode')
        row = QHBoxLayout(frame)
        row.setContentsMargins(10, 6, 4, 6)
        text = QLabel(frame)
        text.setObjectName('gsCodeText')
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setText(command)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(text, 1)
        button = QToolButton(frame)
        button.setObjectName('gsCopy')
        button.setIcon(QIcon(str(ICONS / 'copy.svg')))
        button.setIconSize(QSize(16, 16))
        button.setToolTip('Copy command')
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setProperty('command', command)
        button.clicked.connect(lambda checked=False, b=button: self._copy(b))
        row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        return frame

    def _copy(self, button):
        QGuiApplication.clipboard().setText(button.property('command'))
        button.setIcon(QIcon(str(ICONS / 'check.svg')))
        button.setToolTip('Copied')
        QTimer.singleShot(1500, lambda: (button.setIcon(QIcon(str(ICONS / 'copy.svg'))),
                                         button.setToolTip('Copy command')))

    def refresh_status(self):
        for index, step in enumerate(guide.STEPS):
            result = guide.status(step)
            item = self.steps.item(index)
            label = self.status_labels[index]
            item.setText('%d.  %s' % (index + 1, step['title']))
            if result is None:
                item.setIcon(_icon('info'))
                item.setToolTip('')
                label.setText('')
                continue
            done, detail = result
            item.setIcon(_icon('done' if done else 'pending'))
            item.setToolTip(detail)
            label.setText('<span style="color:%s">%s %s</span>'
                          % (DONE if done else PENDING, '✓' if done else '○', detail))

    # ----- navigation -----
    def go(self, index):
        index = max(0, min(index, self.pages.count() - 1))
        self.pages.setCurrentIndex(index)
        if self.steps.currentRow() != index:
            self.steps.blockSignals(True)
            self.steps.setCurrentRow(index)
            self.steps.blockSignals(False)
        self.back.setEnabled(index > 0)
        last = index == self.pages.count() - 1
        self.next.setText('Get started' if last else 'Next')

    def _next(self):
        if self.pages.currentIndex() == self.pages.count() - 1:
            self.accept()
        else:
            self.go(self.pages.currentIndex() + 1)

    def _store(self, checked):
        if self.settings is not None:
            self.settings.setValue(guide.SETTING, bool(checked))
            self.settings.sync()
