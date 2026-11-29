"""Real time STFT spectrogram, time aligned with the waveform."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QFileDialog, QLabel, QSlider, QVBoxLayout, QWidget

from app.app_config import PALETTES
from app.processing import spectrogram_processor as sp
from app.ui.station_levels import NAMES, auto_range
from app.ui.widgets import Background, FlowLayout, button, error

STOPS = {
    "Rainbow": ["#30007f", "#0050ff", "#00c8c8", "#30d030", "#e8e800", "#ff8000", "#e00000"],
    "Grayscale": ["#000000", "#ffffff"],
    "Blue/White": ["#04102b", "#1d4ed8", "#93c5fd", "#ffffff"],
    "Seismic": ["#00004c", "#0000ff", "#ffffff", "#ff0000", "#7f0000"],
}


def colormap(name: str, custom: str = "") -> pg.ColorMap:
    if name.lower() in ("inferno", "magma", "plasma", "viridis"):
        return pg.colormap.get(name.lower())
    stops = STOPS.get(name)
    if stops is None:
        stops = [c.strip() for c in custom.split(",") if QColor(c.strip()).isValid()]
        if len(stops) < 2:
            stops = ["#000000", "#ffffff"]
    return pg.ColorMap(np.linspace(0, 1, len(stops)), [QColor(c) for c in stops])


class SpectrogramView(QWidget):
    def __init__(self, settings, sensitivity, parent=None, levels=None):
        """``levels`` (a StationLevels) gives a station window its own dB range and palette."""
        super().__init__(parent)
        self.settings = settings
        self.own = levels
        self.sensitivity = sensitivity
        self.buffer = None
        self.network = False
        self.channels: list[str] = []
        self._worker = Background(self)
        self._view_key = None
        self.last: sp.Spectrogram | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.channel_box = QComboBox()
        self.channel_box.currentTextChanged.connect(self._choose_channel)
        self.palette_box = QComboBox()
        self.palette_box.addItems(PALETTES)
        self.palette_box.setCurrentText(self._get("palette"))
        self.palette_box.currentTextChanged.connect(lambda p: self._set(palette=p))
        self.info = QLabel()
        self.info.setObjectName("dim")
        compact = levels is not None            # a station window: one row, one channel
        zoom = button("Reset zoom" if compact else "Reset frequency zoom", self.reset_zoom)
        export = button("Export image…", self.export_dialog)
        self.sensitivity_slider = QSlider(Qt.Orientation.Horizontal)
        self.sensitivity_slider.setRange(-80, 80)
        self.sensitivity_slider.setFixedWidth(150 if compact else 240)
        self.sensitivity_slider.setAccessibleName("Spectrogram sensitivity")
        self.sensitivity_slider.setToolTip("Right: weaker signals light up. Left: only strong signals show. "
                                           "Display only.")
        self.sensitivity_slider.valueChanged.connect(self.set_sensitivity)
        self.sensitivity_label = QLabel()
        self.sensitivity_label.setMinimumWidth(48 if compact else 60)
        controls = (QLabel("Sensitivity"), self.sensitivity_slider, self.sensitivity_label,
                  button("Auto", self.auto_levels, tip="Fit the colors to the data on screen"),
                  button("Reset", lambda: self.set_sensitivity(0)))
        if compact:
            for unused in (self.channel_box, self.info):
                unused.setParent(self)
                unused.hide()
            layout.addLayout(FlowLayout(self.palette_box, zoom, export, *controls))
        else:
            layout.addLayout(FlowLayout(QLabel("Spectrogram"), self.channel_box, QLabel("Palette"),
                                        self.palette_box, zoom, export, self.info))
            layout.addLayout(FlowLayout(*controls))
        self._result = None
        axis = pg.DateAxisItem(orientation="bottom", utcOffset=0)
        self.plot = pg.PlotWidget(axisItems={"bottom": axis})
        self.plot.setBackground(settings.get("waveform", "background"))
        self.plot.getAxis("left").setWidth(80)
        self.plot.setLabel("left", "Hz")
        self.plot.setMouseEnabled(x=False, y=True)
        self.plot.getAxis("left").enableAutoSIPrefix(False)
        self.plot.setYRange(0, 50, padding=0)
        self.plot.hideButtons()
        self.plot.setMenuEnabled(False)
        self.image = pg.ImageItem(axisOrder="row-major")
        self.plot.addItem(self.image)
        self.bar = pg.ColorBarItem(values=(0, 1), interactive=False, width=12)
        self.bar.setImageItem(self.image, insert_in=self.plot.getPlotItem())
        layout.addWidget(self.plot, 1)
        self._show_sensitivity()

    def _get(self, name: str):
        if self.own:
            return self.own.values()[name]
        return self.settings.get("spectrogram", name)

    def _set(self, **values) -> None:
        if self.own:
            self.own.set(**values)
        else:
            self.settings.set("spectrogram", **values)

    def _config(self) -> dict:
        """Spectrogram settings with this view's own levels and palette."""
        cfg = self.settings.section("spectrogram")
        if self.own:
            values = self.own.values()
            cfg.update({name: values[name] for name in NAMES})
        return cfg

    def set_sensitivity(self, value: float) -> None:
        if self.own and self._get("db_min") is None:      # keep the range steady from now on
            self._fit()
        self._set(sensitivity_db=float(value))
        self._show_sensitivity()
        self._redraw()

    def _fit(self) -> bool:
        """Set the dB range from what is currently displayed."""
        found = auto_range(self._result[0][1]) if self._result is not None else None
        if found is None:
            return False
        self._set(db_min=found[0], db_max=found[1])
        return True

    def auto_levels(self) -> None:
        if self._fit():
            self._set(sensitivity_db=0.0)
            self._show_sensitivity()
            self._redraw()

    def _show_sensitivity(self) -> None:
        value = self._get("sensitivity_db")
        self.sensitivity_slider.blockSignals(True)
        self.sensitivity_slider.setValue(int(round(value)))
        self.sensitivity_slider.blockSignals(False)
        self.sensitivity_label.setText(f"{value:+.0f} dB")

    def _redraw(self) -> None:
        if self._result is not None:
            self._apply(*self._result)

    def set_source(self, buffer, network: bool = False, levels=None) -> None:
        """A network station is shown in counts, with its own ``levels`` if given."""
        if levels is not None or self.network:
            self.own = levels
            self._show_sensitivity()
        self.buffer, self.network = buffer, network
        self.image.clear()
        self._view_key = None
        self.last = None
        self._result = None

    def reset_zoom(self) -> None:
        self._view_key = None

    def _choose_channel(self, text: str) -> None:
        if text:
            self.settings.set("spectrogram", channel=text)

    def _channel(self, available: list[str]) -> str:
        if available != self.channels:
            self.channels = list(available)
            self.channel_box.blockSignals(True)
            self.channel_box.clear()
            self.channel_box.addItems(available)
            self.channel_box.blockSignals(False)
        wanted = self.settings.get("spectrogram", "channel")
        chosen = wanted if wanted in available else (available[0] if available else "")
        self.channel_box.blockSignals(True)
        self.channel_box.setCurrentText(chosen)
        self.channel_box.blockSignals(False)
        return chosen

    def refresh(self, t0: float, t1: float, available: list[str]) -> None:
        if self.buffer is None:
            return
        nslc = self._channel(available)
        if not nslc:
            self.image.clear()
            return
        cfg = self._config()
        self.palette_box.blockSignals(True)
        self.palette_box.setCurrentText(cfg["palette"])
        self.palette_box.blockSignals(False)
        self._show_sensitivity()
        self.plot.setBackground(self.settings.get("waveform", "background"))
        scale, units = 1.0, "counts"
        if self.settings.get("waveform", "units") == "physical" and not self.network:
            value = self.sensitivity(nslc.split(".")[-1])
            if value:
                scale, units = 1.0 / value, "SI units"
        pad = cfg["fft_size"] / (self.buffer.sample_rate(nslc) or 100.0)
        segments = self.buffer.get(nslc, t0 - pad, t1 + pad)
        columns = max(200, min(1600, self.plot.width()))

        def work():
            spec = sp.compute(segments, t0, t1, fft_size=cfg["fft_size"], overlap=cfg["overlap"],
                              window=cfg["window"], scale=scale, max_columns=columns)
            if spec is None:
                return None
            top = cfg["fmax"] if 0 < cfg["fmax"] <= spec.freqs[-1] else spec.freqs[-1]
            low = min(cfg["fmin"], top * 0.9)
            if cfg["scale"] == "log":
                freqs, image = sp.to_log_frequency(spec, max(low, 0.1), top)
                extent = (np.log10(freqs[0]), np.log10(freqs[-1]))
            else:
                keep = (spec.freqs >= low) & (spec.freqs <= top)
                image, df = spec.db[keep], spec.freqs[1]
                extent = (spec.freqs[keep][0] - df / 2, spec.freqs[keep][-1] + df / 2)
            return spec, image, extent, units

        self._worker.run(work, lambda result, err: self._apply(result, t0, t1) if result else self.image.clear())

    def _apply(self, result, t0, t1) -> None:
        spec, image, (low, high), units = result
        cfg = self._config()
        self.last = spec
        self._result = (result, t0, t1)
        gain = cfg["sensitivity_db"]
        low_db, high_db = cfg["db_min"], cfg["db_max"]
        if low_db is None:                       # a station not adjusted yet follows its data
            low_db, high_db = auto_range(image) or (0.0, 10.0)
        db_min, db_max = low_db - gain, max(high_db, low_db + 1) - gain
        cmap = colormap(cfg["palette"], cfg["custom_palette"])
        self.bar.setColorMap(cmap)
        self.bar.setLevels((db_min, db_max))
        # gaps (NaN) are drawn transparent
        lut = cmap.getLookupTable(0.0, 1.0, 256, alpha=True)
        scaled = np.nan_to_num((image - db_min) / (db_max - db_min), nan=-1.0)
        rgba = lut[np.clip(scaled * 255, 0, 255).astype(np.uint8)]
        rgba[..., 3] = np.where(np.isnan(image), 0, 255)
        self.image.setImage(rgba, autoLevels=False, levels=None, lut=None)
        width = spec.column_seconds * image.shape[1]
        self.image.setRect(QRectF(float(spec.times[0] - spec.column_seconds / 2), float(low),
                                  float(width), float(high - low)))
        self.plot.setXRange(t0, t1, padding=0)
        axis = self.plot.getAxis("left")
        key = (cfg["scale"], round(float(low), 3), round(float(high), 3))
        if key != self._view_key:
            self._view_key = key
            self.plot.setYRange(low, high, padding=0)
        if cfg["scale"] == "log":
            ticks = [(np.log10(f), f"{f:g}") for f in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200)
                     if low <= np.log10(f) <= high]
            axis.setTicks([ticks])
        else:
            axis.setTicks(None)
        self.info.setText(f"dB re 1 {units}²/Hz · FFT {cfg['fft_size']} · {cfg['window']}")

    def export_image(self, path: str) -> bool:
        return self.plot.grab().save(path)

    def export_dialog(self) -> None:
        if self.last is None:
            error(self, "There is no spectrogram to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export spectrogram", "spectrogram.png", "PNG image (*.png)")
        if path and not self.export_image(path if path.lower().endswith(".png") else path + ".png"):
            error(self, "The image could not be written.")
