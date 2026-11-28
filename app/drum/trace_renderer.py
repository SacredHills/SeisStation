"""Rasterise the waveform onto the paper, one pixel column at a time.

A column covers ``period / width_px`` seconds and is drawn from the minimum to
the maximum deflection inside it (joined to the previous sample). Each column is
painted once from the data alone, so drawing incrementally gives the same chart
as drawing everything at once, whatever the frame rate.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QLineF, Qt
from PySide6.QtGui import QPainter, QPen

from app.drum.drum_calibration import deflection_mm, history_seconds
from app.drum.paper_surface import PaperSurface


def column_seconds(surface: PaperSurface) -> float:
    return surface.geometry.period / surface.width


def columns_for(segment, profile, drum, surface: PaperSurface, first_col: int, last_col: int):
    """Pixel extents for global columns [first_col, last_col) covered by one segment.

    Returns arrays (column, y_low, y_high) with y in image pixels.
    """
    width = column_seconds(surface)
    t0, t1 = first_col * width, last_col * width
    piece = segment.slice_time(t0 - history_seconds(drum) - 2 * width, t1 + width)
    if not piece.npts:
        return None
    mm = deflection_mm(piece.data, piece.sample_rate, profile, drum)
    times = piece.times()
    column = np.floor(times / width + 1e-3).astype(np.int64)    # epsilon > float rounding
    keep = (column >= first_col) & (column < last_col)
    if not keep.any():
        return None
    start = int(np.argmax(keep))
    column, times, values = column[keep], times[keep], mm[keep]
    sheet, row, u, axial = surface.geometry.locate((column + 0.5) * width)
    y = (axial + values) * surface.scale
    unique, first = np.unique(column, return_index=True)
    low = np.minimum.reduceat(y, first)
    high = np.maximum.reduceat(y, first)
    # join each column to the last value before it (same row only)
    previous = np.empty(len(unique))
    previous[1:] = y[first[1:] - 1]
    previous[0] = (axial[0] + mm[start - 1]) * surface.scale if start > 0 else y[0]
    rows = row[first]
    same_row = np.ones(len(unique), dtype=bool)
    same_row[1:] = rows[1:] == rows[:-1]
    same_row[1:] &= unique[1:] - unique[:-1] <= 2
    same_row[0] = start > 0 and (unique[0] % surface.width) != 0
    low = np.where(same_row, np.minimum(low, previous), low)
    high = np.where(same_row, np.maximum(high, previous), high)
    return unique, low, high, sheet[first]


def paint(surface: PaperSurface, segments, profile, drum, first_col: int, last_col: int) -> int:
    """Draw global columns [first_col, last_col) onto the current sheet."""
    painter = QPainter(surface.image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(surface.ink(), drum["trace_px"])
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    drawn = 0
    for segment in segments:
        result = columns_for(segment, profile, drum, surface, first_col, last_col)
        if result is None:
            continue
        columns, low, high, sheets = result
        lines = [QLineF((c % surface.width) + 0.5, a, (c % surface.width) + 0.5, max(b, a + 0.35))
                 for c, a, b, s in zip(columns.tolist(), low.tolist(), high.tolist(), sheets.tolist())
                 if s == surface.sheet]
        painter.drawLines(lines)
        drawn += len(lines)
    painter.end()
    if drawn:
        surface.revision += 1
    return drawn
