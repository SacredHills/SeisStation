"""Drum calibration profiles and mechanics."""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QInputDialog, QLabel,
                               QLineEdit, QVBoxLayout)

from app.drum.drum_calibration import display_gain, mm_per_count
from app.models.calibration_profile import CalibrationProfile
from app.ui.general_settings import SectionPage
from app.ui.widgets import button, confirm, error, row

DEFAULT_NAME = CalibrationProfile().name

GROUPS = (
    ("1 · Raw ADC counts", (
        ("zero_offset_counts", "Zero offset (counts)", -1e9, 1e9, 3),
        ("mm_per_count", "Pen travel per count (mm), when input is counts", 1e-9, 1e4, 9))),
    ("2 · Instrument calibration (physical values)", (
        ("sensitivity", "Instrument sensitivity (counts per physical unit)", 1e-6, 1e14, 3),
        ("calibration_factor", "Calibration factor", 1e-6, 1e6, 6),
        ("mm_per_unit", "Physical displacement scale (mm per physical unit)", 1e-9, 1e13, 6))),
    ("3 · Display-only gain (not a calibration)", (
        ("stylus_gain", "Stylus gain", 0.001, 1000, 3),
        ("needle_sensitivity", "Needle sensitivity", 0.001, 1000, 3))),
)


class CalibrationPage(SectionPage):
    section = "drum"
    intro = ("A calibration profile converts samples to pen movement. Instrument values describe your sensor; "
             "display gains only enlarge or shrink the drawing. The built-in sensitivities are nominal "
             "manufacturer figures, not a measurement of your unit.")

    def extra(self):
        box = QGroupBox("Calibration profile")
        layout = QVBoxLayout(box)
        self.profiles = QComboBox()
        self.profiles.activated.connect(lambda _: self.select(self.profiles.currentText()))
        layout.addLayout(row(self.profiles, button("New copy…", self.new), button("Delete…", self.delete),
                             button("Restore profile defaults", self.restore_profile)))
        self.inputs = {}
        form = QFormLayout()
        self.input_units = QComboBox()
        self.input_units.addItem("Raw counts", "counts")
        self.input_units.addItem("Physical units (instrument calibrated)", "physical")
        form.addRow("Input units", self.input_units)
        self.physical_units = QLineEdit()
        form.addRow("Physical unit name", self.physical_units)
        layout.addLayout(form)
        for title, fields in GROUPS:
            group = QGroupBox(title)
            gform = QFormLayout(group)
            for key, label, low, high, decimals in fields:
                spin = QDoubleSpinBox()
                spin.setDecimals(decimals)
                spin.setRange(low, high)
                spin.setKeyboardTracking(False)
                self.inputs[key] = spin
                gform.addRow(label, spin)
            layout.addWidget(group)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addLayout(row(button("Save profile", self.save, primary=True),
                             button("Use nominal sensitivity of the station model", self.nominal)))
        layout.addWidget(self.summary)
        self.layout_.insertWidget(2, box)

    def refresh(self):
        super().refresh()
        names = self.controller.repos.calibrations.names()
        self.profiles.clear()
        self.profiles.addItems(names)
        self.profiles.setCurrentText(self.controller.calibration().name)
        self.load(self.controller.calibration())

    def load(self, profile: CalibrationProfile):
        self.input_units.setCurrentIndex(self.input_units.findData(profile.input_units))
        self.physical_units.setText(profile.physical_units)
        for key, spin in self.inputs.items():
            spin.setValue(getattr(profile, key))
        drum = self.settings.section("drum")
        unit = (f"{mm_per_count(profile):.4g} mm per count" if profile.input_units == "counts" else
                f"{profile.mm_per_unit:.4g} mm per {profile.physical_units} "
                f"(= {mm_per_count(profile):.4g} mm per count)")
        self.summary.setText(f"Saved profile: {unit}; combined display-only gain ×{display_gain(profile, drum):g}.")

    def current(self, name: str) -> CalibrationProfile:
        values = {key: spin.value() for key, spin in self.inputs.items()}
        return CalibrationProfile(name=name, input_units=self.input_units.currentData(),
                                  physical_units=self.physical_units.text().strip() or "units", **values)

    def select(self, name: str):
        self.settings.set("drum", profile=name)
        self.refresh()

    def save(self):
        name = self.controller.calibration().name
        self.controller.repos.calibrations.save_profile(self.current(name))
        self.controller.publish("settings", ("drum", ["profile"]))
        self.load(self.controller.calibration())

    def new(self):
        name, ok = QInputDialog.getText(self, "New calibration profile", "Profile name:")
        name = name.strip()
        if not ok or not name:
            return
        if name in self.controller.repos.calibrations.names():
            error(self, "A profile with this name already exists.")
            return
        self.controller.repos.calibrations.save_profile(self.current(name))
        self.select(name)

    def delete(self):
        name = self.controller.calibration().name
        if name == DEFAULT_NAME:
            error(self, "The default profile cannot be deleted.")
        elif confirm(self, f"Delete the calibration profile “{name}”?"):
            self.controller.repos.calibrations.delete(name)
            self.select(DEFAULT_NAME)

    def restore_profile(self):
        name = self.controller.calibration().name
        if confirm(self, f"Reset “{name}” to default values?"):
            self.controller.repos.calibrations.save_profile(CalibrationProfile(name=name))
            self.controller.publish("settings", ("drum", ["profile"]))
            self.refresh()

    def nominal(self):
        channel = self.settings.get("drum", "channel").split(".")[-1] or "EHZ"
        value = self.controller.sensitivity(channel)
        if not value:
            error(self, f"No nominal sensitivity is known for {channel} on this model.")
            return
        from app.models.channel import describe_channel
        self.inputs["sensitivity"].setValue(value)
        self.physical_units.setText(describe_channel(channel).units)
        self.input_units.setCurrentIndex(self.input_units.findData("physical"))
