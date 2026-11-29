"""Small shared widgets and helpers."""
from __future__ import annotations

import gc
import logging

import shiboken6
from PySide6.QtCore import (QCoreApplication, QEvent, QObject, QRect, QRunnable, QSize, Qt, QThreadPool, QTimer,
                            Signal)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox,
                               QFileDialog, QHBoxLayout, QHeaderView, QLayout, QLineEdit, QMessageBox,
                               QLabel, QPlainTextEdit, QPushButton, QSlider, QSpinBox, QTableWidget,
                               QTableWidgetItem, QWidget)

from app.utilities.time_utils import iso

log = logging.getLogger(__name__)


class _Signals(QObject):
    done = Signal(object, object)


def destroy_widget(widget: QWidget) -> None:
    """Delete a top-level widget now, while the application object still exists.

    Widgets left for interpreter exit are destroyed in arbitrary order, which can
    crash Qt (segmentation fault or bus error) after all work has finished.
    """
    QThreadPool.globalInstance().waitForDone()
    if shiboken6.isValid(widget):
        widget.hide()
        shiboken6.delete(widget)
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class _Task(QRunnable):
    def __init__(self, function, signals):
        super().__init__()
        self.function, self.signals = function, signals

    def run(self):
        try:
            result, error = self.function(), None
        except Exception as exc:
            log.exception("Background task failed")
            result, error = None, str(exc)
        try:
            self.signals.done.emit(result, error)
        except RuntimeError:
            pass  # the window closed meanwhile


class Background(QObject):
    """Run work off the UI thread. While busy, only the newest request is kept."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False
        self._next = None

    def run(self, function, callback) -> None:
        if self.busy:
            self._next = (function, callback)
            return
        self.busy = True
        signals = _Signals(self)

        def finished(result, error):
            signals.deleteLater()
            self.busy = False
            try:
                callback(result, error)
            finally:
                if self._next and not self.busy:
                    pending, self._next = self._next, None
                    self.run(*pending)

        signals.done.connect(finished, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(_Task(function, signals))


def button(text: str, slot, primary: bool = False, tip: str = "", checkable: bool = False) -> QPushButton:
    widget = QPushButton(text)
    widget.setCheckable(checkable)
    if primary:
        widget.setObjectName("primary")
    if tip:
        widget.setToolTip(tip)
    (widget.toggled if checkable else widget.clicked).connect(slot)
    return widget


def row(*widgets, stretch: bool = True) -> QHBoxLayout:
    layout = QHBoxLayout()
    for widget in widgets:
        if isinstance(widget, int):
            layout.addSpacing(widget)
        else:
            layout.addWidget(widget)
    if stretch:
        layout.addStretch(1)
    return layout


class FlowLayout(QLayout):
    """A row of controls that continues on the next line when the window is narrow."""

    def __init__(self, *widgets, spacing: int = 6, parent=None):
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)
        self._items: list = []
        for widget in widgets:
            self.addWidget(widget)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect, apply: bool) -> int:
        lines, line, used = [], [], 0
        for item in self._items:
            if item.isEmpty():                      # a hidden control takes no room
                continue
            size = item.sizeHint()
            if line and used + size.width() > rect.width():
                lines.append(line)
                line, used = [], 0
            line.append((item, size))
            used += size.width() + self.spacing()
        if line:
            lines.append(line)
        y = rect.y()
        for line in lines:
            height = max(size.height() for _, size in line)
            x = rect.x()
            for item, size in line:
                if apply:
                    item.setGeometry(QRect(x, y + (height - size.height()) // 2, size.width(), size.height()))
                x += size.width() + self.spacing()
            y += height + self.spacing()
        return max(0, y - rect.y() - self.spacing())


def error(parent, message: str) -> None:
    log.warning(message)
    QMessageBox.warning(parent, "SeisStation", message)


def confirm(parent, message: str) -> bool:
    return QMessageBox.question(parent, "SeisStation", message) == QMessageBox.StandardButton.Yes


class SortItem(QTableWidgetItem):
    """Sorts by an underlying value rather than the displayed text."""

    def __init__(self, text: str, key=None, data=None):
        super().__init__(text)
        self.key = text if key is None else key
        if data is not None:
            self.setData(Qt.ItemDataRole.UserRole, data)
        self.setFlags(self.flags() & ~Qt.ItemFlag.ItemIsEditable)

    def __lt__(self, other):
        try:
            return self.key < other.key
        except (TypeError, AttributeError):
            return super().__lt__(other)


class Table(QTableWidget):
    def __init__(self, headers: list[str], parent=None):
        super().__init__(0, len(headers), parent)
        self.setHorizontalHeaderLabels(headers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setStretchLastSection(True)
        self.setSortingEnabled(True)

    def fill(self, rows: list[list[QTableWidgetItem]]) -> None:
        selected = self.selected()
        self.setSortingEnabled(False)
        self.setRowCount(len(rows))
        for r, items in enumerate(rows):
            for c, item in enumerate(items):
                self.setItem(r, c, item)
        self.setSortingEnabled(True)
        if selected is not None:
            for r in range(self.rowCount()):
                if self.item(r, 0).data(Qt.ItemDataRole.UserRole) == selected:
                    self.selectRow(r)

    def selected(self):
        rows = self.selectionModel().selectedRows() if self.selectionModel() else []
        item = self.item(rows[0].row(), 0) if rows else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None


class TidyDoubleSpinBox(QDoubleSpinBox):
    """Shows only as many decimals as the value needs."""

    def textFromValue(self, value: float) -> str:
        text = f"{value:.{self.decimals()}f}"
        return text.rstrip("0").rstrip(".") if "." in text else text


class SettingEditor(QWidget):
    """An editor for one settings Field; saves as soon as the value is changed."""

    def __init__(self, settings, section: str, field, parent=None):
        super().__init__(parent)
        self.settings, self.section, self.field = settings, section, field
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        kind = field.kind
        if kind == "bool":
            self.editor = QCheckBox()
            self.editor.toggled.connect(self._save)
        elif kind == "choice":
            self.editor = QComboBox()
            for choice in field.choices:
                self.editor.addItem(str(choice), choice)
            self.editor.currentIndexChanged.connect(lambda _: self._save(self.editor.currentData()))
        elif kind in ("int", "float"):
            self.editor = QSpinBox() if kind == "int" else TidyDoubleSpinBox()
            if kind == "float":
                self.editor.setDecimals(4 if (field.maximum or 0) < 1e5 else 2)
            low = field.minimum if field.minimum is not None else -1e12
            high = field.maximum if field.maximum is not None else 1e12
            if kind == "int":
                low, high = int(max(low, -2147483648)), int(min(high, 2147483647))
            self.editor.setRange(low, high)
            self.editor.setKeyboardTracking(False)
            self.editor.valueChanged.connect(self._save)
        elif kind == "text":
            self.editor = QPlainTextEdit()
            self.editor.setMaximumHeight(80)
            self.editor.textChanged.connect(lambda: self._save(self.editor.toPlainText()))
        else:
            self.editor = QLineEdit()
            if kind == "optfloat":
                self.editor.setPlaceholderText("not set")
            self.editor.editingFinished.connect(lambda: self._save(self.editor.text().strip()))
        layout.addWidget(self.editor, 1)
        if kind in ("path", "file"):
            layout.addWidget(button("Browse…", self._browse))
        if kind == "color":
            layout.addWidget(button("Pick…", self._pick))
        if field.help:
            self.setToolTip(field.help)
        self.editor.setAccessibleName(field.label)
        self.refresh()

    def refresh(self) -> None:
        value = self.settings.get(self.section, self.field.key)
        editor = self.editor
        editor.blockSignals(True)
        if isinstance(editor, QCheckBox):
            editor.setChecked(value)
        elif isinstance(editor, QComboBox):
            editor.setCurrentIndex(editor.findData(value))
        elif isinstance(editor, (QSpinBox, QDoubleSpinBox)):
            editor.setValue(value)
        elif isinstance(editor, QPlainTextEdit):
            if editor.toPlainText() != value:
                editor.setPlainText(value)
        else:
            editor.setText("" if value is None else str(value))
        editor.blockSignals(False)

    def _save(self, value) -> None:
        try:
            if self.field.kind == "color" and not QColor(value).isValid():
                raise ValueError(f"'{value}' is not a color")
            self.settings.set(self.section, **{self.field.key: value})
        except ValueError as exc:
            error(self, f"{self.field.label}: {exc}")
            self.refresh()

    def _browse(self) -> None:
        if self.field.kind == "path":
            chosen = QFileDialog.getExistingDirectory(self, self.field.label)
        else:
            chosen, _ = QFileDialog.getOpenFileName(self, self.field.label, "", "WAV audio (*.wav)")
        if chosen:
            self.editor.setText(chosen)
            self._save(chosen)

    def _pick(self) -> None:
        color = QColorDialog.getColor(QColor(self.editor.text()), self)
        if color.isValid():
            self.editor.setText(color.name())
            self._save(color.name())


class PlaybackBar(QWidget):
    """Transport controls for a stored recording."""

    def __init__(self, on_close, parent=None):
        super().__init__(parent)
        self.playback = None
        self.play_button = button("Play", self._toggle, primary=True)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderMoved.connect(self._seek)
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.1, 1000)
        self.speed.setSuffix(" ×")
        self.speed.valueChanged.connect(lambda v: self.playback and self.playback.set_speed(v))
        self.label = QLabel()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.addWidget(QLabel("REPLAY"))
        layout.addWidget(self.play_button)
        layout.addWidget(self.slider, 1)
        layout.addWidget(QLabel("Speed"))
        layout.addWidget(self.speed)
        layout.addWidget(self.label)
        layout.addWidget(button("Return to live", on_close))
        self._timer = QTimer(self, interval=100, timeout=self.tick)
        self.hide()

    def set_playback(self, playback) -> None:
        self.playback = playback
        self.setVisible(playback is not None)
        if playback:
            self.speed.blockSignals(True)
            self.speed.setValue(playback.speed)
            self.speed.blockSignals(False)
            self._timer.start()
            self.tick()
        else:
            self._timer.stop()

    def _toggle(self) -> None:
        if self.playback:
            self.playback.pause() if self.playback.playing else self.playback.play()
            self.tick()

    def _seek(self, value: int) -> None:
        if self.playback:
            self.playback.seek(self.playback.start + value / 1000 * (self.playback.end - self.playback.start))

    def tick(self) -> None:
        if not self.playback:
            return
        position = self.playback.position
        self.play_button.setText("Pause" if self.playback.playing else "Play")
        if not self.slider.isSliderDown():
            self.slider.setValue(round(1000 * self.playback.fraction))
        self.label.setText(iso(position))
