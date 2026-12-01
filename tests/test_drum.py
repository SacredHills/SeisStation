import random

import numpy as np
import pytest
from PySide6.QtGui import QImage

from app.acquisition.data_buffer import DataBuffer
from app.app_config import defaults
from app.drum import drum_calibration as dc
from app.drum import trace_renderer
from app.drum.drum_animation import DrumClock
from app.drum.drum_controller import DrumController
from app.drum.drum_geometry import MARGIN_MM, ChartGeometry, cylinder_mesh
from app.drum.paper_surface import PaperSurface
from app.drum.playback_controller import PlaybackController
from app.drum.stylus import stylus_pose
from app.models.waveform import Segment
from app.models.calibration_profile import CalibrationProfile
from conftest import T0, noise, segment

NSLC = "AM.R0000.00.EHZ"


def drum(**changes):
    return {**defaults()["drum"], "auto_zero_seconds": 0.0, "damping": 0.0, **changes}


def geometry(**changes):
    return ChartGeometry.from_settings(drum(**changes))


def test_timeline_mapping():
    g = geometry(rpm=1.0, advance_mm=10.0, width_mm=300.0)
    assert g.period == 60 and g.rows == 27 and g.paper_speed_mm_s == 10
    base = g.sheet_start(1000)
    sheet, row, u, axial = g.locate(base)
    assert (sheet, row, u) == (1000, 0, 0) and axial == MARGIN_MM
    sheet, row, u, axial = g.locate(base + 90)
    assert (sheet, row) == (1000, 1) and u == pytest.approx(0.5) and axial == pytest.approx(MARGIN_MM + 15)
    assert g.angle_degrees(base + 15) == pytest.approx(-90)          # default: the front moves up
    assert geometry(rotation="down").angle_degrees(base + 15) == pytest.approx(90)
    assert g.sheet_of(base + g.sheet_seconds) == 1001                # predictable wrapping
    assert g.locate(base + g.sheet_seconds)[1] == 0
    assert g.locate(base - 1)[1] == g.rows - 1
    stepped = geometry(chart_mode="stepped")
    assert stepped.locate(base + 1)[3] == stepped.locate(base + 59)[3]
    assert all(g.locate(base + 60 * i + 59.999)[3] <= g.width_mm - MARGIN_MM + 1e-6 for i in range(g.rows))


def test_needle_stops_at_the_edges_of_the_paper():
    settings = drum()
    g = geometry()
    for counts, edge in ((10 ** 7, g.width_mm), (-10 ** 7, 0.0)):
        data = np.full(1000, counts, dtype=np.int32)
        pose = stylus_pose(T0 + 5.0, [Segment("XX.SIMUL.00.EHZ", T0, 100.0, data)], CalibrationProfile(),
                           settings, g)
        assert pose.writing and pose.axial_mm == edge
        assert pose.axial_mm - pose.deflection_mm == pytest.approx(float(g.locate(T0 + 5)[3]))


def test_rpm_changes_time_scale():
    assert geometry(rpm=0.25).period == 240 and geometry(rpm=4).period == 15


def test_calibration_counts_physical_and_display_gain():
    counts = np.array([0, 1000, -1000])
    profile = CalibrationProfile(mm_per_count=0.002)
    assert dc.deflection_mm(counts, 100, profile, drum()).tolist() == [0, 2, -2]
    assert dc.deflection_mm(counts, 100, profile, drum(amplitude_gain=3))[1] == pytest.approx(6)
    physical = CalibrationProfile(input_units="physical", sensitivity=1e6, mm_per_unit=5000,
                                  calibration_factor=2)
    assert dc.deflection_mm(counts, 100, physical, drum())[1] == pytest.approx(1000 / 1e6 * 2 * 5000)
    offset = CalibrationProfile(mm_per_count=0.002, zero_offset_counts=500, stylus_gain=2,
                                needle_sensitivity=3)
    assert dc.deflection_mm(counts, 100, offset, drum())[1] == pytest.approx(500 * 0.002 * 6)
    assert dc.deflection_mm(counts, 100, profile, drum(zero_adjust_mm=1.5))[0] == 1.5
    limited = drum(full_travel=False, max_deflection_mm=4)
    assert dc.deflection_mm(counts * 1000, 100, profile, limited)[1] == 4
    # full travel: far past the old limit, stopped only at the width of the paper
    assert dc.deflection_mm(counts * 50, 100, profile, drum(max_deflection_mm=4))[1] == pytest.approx(100)
    assert dc.deflection_mm(counts * 1000, 100, profile, drum(width_mm=300))[1:].tolist() == [300, -300]
    assert counts.tolist() == [0, 1000, -1000]


def test_damping_and_auto_zero_are_reproducible_from_partial_history():
    data = noise(120) + 4000
    settings = drum(auto_zero_seconds=5.0, damping=0.7)
    profile = CalibrationProfile()
    full = dc.deflection_mm(data, 100, profile, settings)
    start = 6000 - int(dc.history_seconds(settings) * 100)
    part = dc.deflection_mm(data[start:], 100, profile, settings)
    assert np.allclose(full[6000:], part[6000 - start:], atol=1e-9)
    assert abs(full[2000:].mean()) < 0.05
    step = np.r_[np.zeros(100), np.full(300, 1000)]
    under = dc.deflection_mm(step, 100, profile, drum(damping=0.2, pen_frequency=3))
    over = dc.deflection_mm(step, 100, profile, drum(damping=1.5, pen_frequency=3))
    assert under.max() > 2.4 and over.max() <= 2.001 and under[-1] == pytest.approx(2, abs=1e-3)


def paper(settings, data, chunks):
    g = ChartGeometry.from_settings(settings)
    surface = PaperSurface(g, settings)
    t0 = g.sheet_start(g.sheet_of(T0))
    surface.new_sheet(g.sheet_of(T0))
    blank = surface.image.copy()
    seg = segment(t0, data=data)
    column = trace_renderer.column_seconds(surface)
    last = int((t0 + len(data) / 100) / column)
    first = int(round(t0 / column))
    edges = np.linspace(first, last, chunks + 1).astype(int)
    for a, b in zip(edges, edges[1:]):
        trace_renderer.paint(surface, [seg], CalibrationProfile(), settings, int(a), int(b))
    return surface, blank, g, t0


def pixels(image: QImage):
    return np.frombuffer(bytes(image.constBits()), np.uint8).reshape(image.height(), image.width(), 4)


def test_trace_lands_at_the_mapped_position(qapp):
    settings = drum(trace_px=1.0)
    data = np.full(9000, 2500, dtype=np.int32)         # +5 mm
    surface, blank, g, t0 = paper(settings, data, 1)
    changed = (np.abs(pixels(surface.image).astype(int) - pixels(blank)).sum(axis=2) > 60)
    for seconds in (15.0, 45.0, 75.0):
        _, _, u, axial = g.locate(t0 + seconds)
        x = int(u * surface.width)
        rows = np.nonzero(changed[:, x])[0]
        expected = (axial + 5.0) * surface.scale
        assert len(rows) and np.min(np.abs(rows - expected)) <= 1.5, seconds
    # nothing painted beyond the data (second revolution stops half way)
    _, _, u, axial = g.locate(t0 + 120.0)
    assert not changed[int((axial + 5) * surface.scale) - 2:int((axial + 5) * surface.scale) + 3,
                       int(u * surface.width) + 20].any()


def test_incremental_painting_is_deterministic(qapp):
    settings = drum(auto_zero_seconds=3.0, damping=0.7)
    data = (noise(100, amplitude=900)).astype(np.int32)
    once = paper(settings, data, 1)[0].image
    again = paper(settings, data, 1)[0].image
    many = paper(settings, data, 237)[0].image
    assert once == again
    difference = np.abs(pixels(once).astype(int) - pixels(many))
    assert (difference > 40).mean() < 1e-4


def test_stylus_follows_data_and_rests_in_gaps():
    settings = drum()
    g = ChartGeometry.from_settings(settings)
    data = np.arange(1000, dtype=np.int32)
    parts = [segment(T0, data=data)]
    pose = stylus_pose(T0 + 5.0, parts, CalibrationProfile(), settings, g)
    assert pose.writing and pose.deflection_mm == pytest.approx(500 * 0.002)
    assert pose.axial_mm == pytest.approx(float(g.locate(T0 + 5)[3]) + 1.0)
    rest = stylus_pose(T0 + 50, parts, CalibrationProfile(), settings, g)
    assert not rest.writing and rest.deflection_mm == 0


def test_clock_follows_elapsed_time_not_frames():
    wall, mono = [1000.0], [0.0]
    clock = DrumClock(lambda: wall[0], lambda: mono[0])

    def step(end_behind=0.5):
        wall[0] += 3.3
        mono[0] += 3.3
        return clock.now(wall[0] - end_behind)
    clock.now(999.5)
    for _ in range(3):                     # few, irregular frames; the clock learns the packet length
        first = step()
    for _ in range(3):
        later = step()
    assert later - first == pytest.approx(9.9)
    end = wall[0] - 0.5
    for _ in range(10):                    # the data stop; after a short wait the drum turns on alone
        wall[0] += 3.3
        mono[0] += 3.3
        stalled = clock.now(end)
    assert stalled > end + 5


def test_playback_controller():
    mono = [0.0]
    play = PlaybackController(100.0, 200.0, speed=10, monotonic=lambda: mono[0])
    play.play()
    mono[0] = 3
    assert play.position == 130 and play.fraction == pytest.approx(0.3)
    play.pause()
    mono[0] = 50
    assert play.position == 130
    play.seek(500)
    assert play.position == 200
    play.play()
    mono[0] = 100
    assert play.position == 200 and not play.playing
    with pytest.raises(ValueError):
        PlaybackController(5, 5)


def test_controller_playback_matches_full_render_and_handles_backfill(qapp):
    settings = drum(auto_zero_seconds=2.0)
    g = ChartGeometry.from_settings(settings)
    t0 = g.sheet_start(g.sheet_of(T0))
    data = noise(200, amplitude=800)

    def render(positions, order):
        buffer = DataBuffer()
        mono = [0.0]
        playback = PlaybackController(t0, t0 + 200, monotonic=lambda: mono[0])
        controller = DrumController(buffer, settings, CalibrationProfile())
        controller.set_source(buffer, playback)
        for i in order:
            buffer.add(segment(t0 + i * 10, data=data[i * 1000:(i + 1) * 1000]))
        for p in positions:
            playback.seek(t0 + p)
            state = controller.update()
        return controller, state

    direct, state = render([180], range(20))
    stepped, _ = render([3, 47.7, 48, 120, 180], range(20))
    assert state.pose.writing and state.angle == pytest.approx(g.angle_degrees(t0 + 180))
    assert (np.abs(pixels(direct.surface.image).astype(int) - pixels(stepped.surface.image)) > 40).mean() < 1e-4

    buffer = DataBuffer()
    playback = PlaybackController(t0, t0 + 200)
    controller = DrumController(buffer, settings, CalibrationProfile())
    controller.set_source(buffer, playback)
    for i in [0, 1, 3, 4]:
        buffer.add(segment(t0 + i * 10, data=data[i * 1000:(i + 1) * 1000]))
    playback.seek(t0 + 50)
    controller.update()
    before = controller.surface.image.copy()
    buffer.add(segment(t0 + 20, data=data[2000:3000]))
    controller.update()
    assert controller.surface.image != before
    full, _ = render([50], range(5))
    assert (np.abs(pixels(full.surface.image).astype(int) - pixels(controller.surface.image)) > 40).mean() < 1e-4
    playback.seek(t0 + g.sheet_seconds + 1)         # new sheet is blank again
    sheet = controller.surface.sheet
    controller.set_source(buffer, PlaybackController(t0, t0 + 10_000))
    controller.playback.seek(t0 + g.sheet_seconds + 1)
    controller.update()
    assert controller.surface.sheet == sheet + 1


@pytest.mark.parametrize("direction", (1, -1))
def test_cylinder_mesh_faces_outward(direction):
    vertices, indices = cylinder_mesh(10, 20, slices=16, direction=direction)
    positions, normals = vertices[:, :3], vertices[:, 3:6]
    for a, b, c in indices.reshape(-1, 3):
        face = np.cross(positions[b] - positions[a], positions[c] - positions[a])
        assert np.dot(face, normals[a] + normals[b] + normals[c]) > 0
    assert vertices[:, 6:].min() == 0 and vertices[:, 6:].max() == 1


@pytest.mark.parametrize("rotation", ("up", "down"))
def test_written_paper_sits_under_the_stylus_in_both_rotations(rotation):
    """Paper for time t is at the front, and older paper has moved the chosen way."""
    g = geometry(rotation=rotation)
    t = g.sheet_start(1000) + 12.0
    alpha = np.radians(g.angle_degrees(t))
    def front(when):         # (height, depth) of that instant's paper after rotating the drum
        theta = g.direction * 2 * np.pi * (when / g.period % 1.0)
        return np.sin(theta - alpha), np.cos(theta - alpha)
    assert front(t) == pytest.approx((0.0, 1.0), abs=1e-6)
    older_height = front(t - 2.0)[0]
    assert older_height > 0 if rotation == "up" else older_height < 0


@pytest.mark.parametrize("direction", (1, -1))
def test_2d_projection_keeps_one_pixel_lines_to_the_edges(direction):
    from app.drum.drum_renderer import project_paper
    around = np.full((2000, 40, 4), 240, np.uint8)
    around[::50] = 10                                    # one pixel lines, 40 of them
    out = project_paper(around, 0.31, direction, cy=200.0, radius_px=190.0, first=10, last=390, width_px=40)
    assert out.shape == (380, 40, 4)
    dark = out[:, 0, 0] < 100
    runs = np.count_nonzero(np.diff(dark.astype(int)) == 1) + int(dark[0])
    assert 19 <= runs <= 21                              # half the circumference is visible


def test_left_edge_mode_starts_at_the_left_and_restarts_on_layout_change(qapp):
    buffer = DataBuffer()
    start = T0 + 137.0
    buffer.add(segment(start=start, data=noise(90), channel="EHZ"))
    settings = drum(sheet_start="left edge")
    controller = DrumController(buffer, settings, CalibrationProfile())
    controller.set_source(buffer, PlaybackController(start, start + 90))
    controller.playback.seek(start + 30)
    state = controller.update()
    left = MARGIN_MM + 2 * controller.geometry.advance_mm     # first or second revolution
    assert state.pose.axial_mm - state.pose.deflection_mm <= left
    # a display-only change keeps the sheet where it was
    first = controller.geometry.first_revolution
    controller.configure({**settings, "amplitude_gain": 3.0}, CalibrationProfile())
    controller.update()
    assert controller.geometry.first_revolution == first
    # a new speed starts again at the left edge
    controller.playback.seek(start + 80)
    controller.configure({**settings, "rpm": 6.0}, CalibrationProfile())
    controller.playback = None
    controller.clock.now = lambda _end: start + 80
    state = controller.update()
    assert state.pose.axial_mm - state.pose.deflection_mm <= MARGIN_MM + controller.geometry.advance_mm


def test_time_of_day_mode_is_unchanged():
    assert drum()["sheet_start"] == "time of day"
    assert geometry().first_revolution == 0


@pytest.mark.parametrize("packet,latency,jitter,pc_error", [
    (0.25, 0.1, 1.5, 0.0),      # UDP over uneven wifi
    (0.25, 0.1, 0.0, 5.0),      # computer clock ahead of the instrument
    (4.0, 1.0, 0.0, 0.0),       # SeedLink records
    (10.0, 2.0, 1.0, -3.0),
    (0.25, 0.1, 0.0, 300.0),
])
def test_live_needle_stays_on_the_data(packet, latency, jitter, pc_error):
    """The stylus can only write where data exist; the drum must not run ahead of them."""
    chance = random.Random(1)
    now = [0.0]
    clock = DrumClock(lambda: 1000 + now[0] + pc_error, lambda: now[0])
    end, next_end, arrives, previous = None, 2.0 + packet, 2.0 + packet + latency, None
    while now[0] < 180:
        if now[0] >= arrives:
            end = 1000 + next_end
            next_end += packet
            arrives = next_end + latency + chance.random() * jitter
        t = clock.now(end)
        if now[0] > 60:
            assert t <= end + 0.5, now[0]                  # writing
            assert 0 < t - previous < 0.05, now[0]         # always turning, never jumping
            assert end - t < packet + latency + jitter + 2  # and not needlessly far behind
        previous = t
        now[0] += 0.033


def test_drum_clock_recovers_after_an_outage():
    now = [0.0]
    clock = DrumClock(lambda: 1000 + now[0], lambda: now[0])
    end, previous = None, None
    while now[0] < 300:
        if not 100 < now[0] < 200 and (end is None or 1000 + now[0] - 0.35 >= end):
            end = 1000 + now[0] - 0.1
        t = clock.now(end)
        if previous is not None:
            assert t >= previous
        if 130 < now[0] < 200:
            assert t - previous == pytest.approx(0.033)    # keeps turning without data
        if now[0] > 230:
            assert t <= end + 0.5 and end - t < 2
        previous = t
        now[0] += 0.033
