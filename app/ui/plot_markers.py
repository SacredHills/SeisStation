"""Time markers on live plots, reused from one refresh to the next.

Live views redraw several times a second. Creating and destroying graphics items at that
rate gives Qt and Python many chances to disagree about which objects still exist, which
can corrupt memory, so each marker is created once and then only moved or hidden.
"""
from __future__ import annotations

import pyqtgraph as pg


class Markers:
    """Vertical lines or shaded time spans of one style on one plot."""

    def __init__(self, plot, make):
        self.plot, self.make = plot, make        # make() -> a new line or region
        self.items: list = []

    def show(self, values) -> None:
        for i, value in enumerate(values):
            if i == len(self.items):
                item = self.make()
                self.plot.addItem(item, ignoreBounds=True)
                self.items.append(item)
            item = self.items[i]
            if isinstance(item, pg.LinearRegionItem):
                item.setRegion(value)
            else:
                item.setValue(value)
            item.setVisible(True)
        for item in self.items[len(values):]:
            item.setVisible(False)

    @property
    def shown(self) -> list:
        return [item for item in self.items if item.isVisible()]


def lines(plot, color: str, width: float = 1.5) -> Markers:
    return Markers(plot, lambda: pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(color, width=width)))


def gap_spans(plot) -> Markers:
    def make():
        region = pg.LinearRegionItem((0, 0), movable=False, brush=pg.mkBrush(248, 113, 113, 45),
                                     pen=pg.mkPen(248, 113, 113, 120))
        region.setZValue(-5)
        return region

    return Markers(plot, make)
