package net.seisstation.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs
import kotlin.random.Random

private fun lines(name: String): List<String> =
    DetectionTest::class.java.getResourceAsStream("/$name")!!.use { String(it.readBytes()) }.trim().lines()

private fun noise(count: Int, size: Int, seed: Int): IntArray {
    val random = Random(seed)
    return IntArray(count) { (random.nextInt(-size, size + 1) + random.nextInt(-size, size + 1)) / 2 }
}

private fun ring(count: Int = 16): List<RemoteStation> {
    val random = Random(4)
    return (0 until count).map {
        RemoteStation("XT", "S$it", "", "HHZ", 36.5 + random.nextDouble(-1.8, 1.8),
            -119.5 + random.nextDouble(-2.2, 2.2), 10.0 * it)
    }
}

class DetectionTest {
    @Test fun pickerMatchesDesktop() {
        val signal = lines("picker_signal.txt").map { it.trim().toInt() }.toIntArray()
        val expected = lines("picker_picks.txt").map { it.trim().toDouble() }
        val picker = Picker(5.0)
        val picks = ArrayList<Double>()
        var i = 0
        while (i < signal.size) {
            var start = 1000 + i / 100.0
            if (i >= 137 * 120) start += 30.0
            picks += picker.process(start, 100.0, signal.copyOfRange(i, minOf(signal.size, i + 137)))
            i += 137
        }
        assertEquals(expected.size, picks.size)
        for ((a, b) in expected.zip(picks)) assertEquals(a, b, 0.011)
    }

    @Test fun associatorMatchesDesktop() {
        var minimum = 5
        val stations = ArrayList<StationPoint>()
        val picks = ArrayList<Pick>()
        var cases = 0
        var found = 0
        for (line in lines("associator.txt")) {
            val p = line.split(' ')
            when (p[0]) {
                "case" -> { minimum = p[1].toInt(); stations.clear(); picks.clear() }
                "station" -> stations.add(StationPoint(p[1], p[2].toDouble(), p[3].toDouble()))
                "pick" -> picks.add(Pick(p[1], p[2].toDouble(), p[3].toDouble(), p[4].toDouble()))
                "none" -> { cases++; assertNull("case $cases", Associator.locate(picks, stations, minimum)) }
                "estimate" -> {
                    cases++
                    found++
                    val e = Associator.locate(picks, stations, minimum)
                    assertNotNull("case $cases", e)
                    assertTrue("case $cases at ${e!!.latitude} ${e.longitude}",
                        Geo.distanceKm(p[1].toDouble(), p[2].toDouble(), e.latitude, e.longitude) < 4)
                    assertEquals("case $cases", p[3].toDouble(), e.origin, 0.3)
                    assertEquals("case $cases", p[4].toDouble(), e.rms, 0.1)
                    assertEquals("case $cases", p[5].toInt(), e.stations)
                }
            }
        }
        assertEquals(60, cases)
        assertTrue(found > 20)
    }

    @Test fun stationChoiceMatchesDesktop() {
        val stations = ArrayList<RemoteStation>()
        for (line in lines("choose.txt")) {
            val p = line.trim().split(' ')
            if (p[0] == "station") {
                val (network, code) = p[1].split('.')
                stations.add(RemoteStation(network, code, "", "HHZ", p[2].toDouble(), p[3].toDouble(), p[4].toDouble()))
            } else {
                val chosen = WaveMonitor.choose(stations, p[1].toInt(), 400.0).map { it.key }
                assertEquals("count ${p[1]}", p.drop(2), chosen)
            }
        }
    }

    @Test fun wavesGrowAndEnd() {
        val p = listOf(0.0, 10.0, 30.0, 60.0).map { TravelTimes.radiusKm(it)!! }
        assertEquals(p.sorted(), p)
        assertEquals(0.0, p[0], 0.0)
        assertTrue(p[3] in 300.0..500.0)
        assertTrue(TravelTimes.radiusKm(60.0, true)!! < p[3])
        assertNull(TravelTimes.radiusKm(5000.0))
        assertEquals(60.0, TravelTimes.time(p[3]), 0.01)
    }

    /** Data in one second packets from 16 stations; waves from a made up source reach them. */
    @Test fun monitorEstimatesOnceFromStreamedWaveforms() {
        val stations = ring()
        var now = 2000.0
        val monitor = WaveMonitor(stations, clock = { now })
        val origin = 2040.0
        val onsets = stations.associate {
            it.key to origin + TravelTimes.time(Geo.distanceKm(36.9, -119.0, it.latitude, it.longitude))
        }
        val found = ArrayList<Estimate>()
        for (second in 0 until 130) {
            val start = 2000.0 + second
            for ((i, s) in stations.withIndex()) {
                val data = noise(100, 100, 1000 * i + second)
                val onset = onsets.getValue(s.key)
                if (onset < start + 1 && onset > start - 6) {
                    val burst = noise(100, 3000, 7000 * i + second)
                    for (k in data.indices) if (start + k / 100.0 >= onset) data[k] += burst[k]
                }
                monitor.add(s.key, "HHZ", start, 100.0, data)
                monitor.add(s.key, "HHN", start, 100.0, noise(100, 30000, second))     // not used
            }
            now = start + 1.5
            found += monitor.tick()
        }
        assertEquals(1, found.size)
        val e = found[0]
        assertTrue(Geo.distanceKm(36.9, -119.0, e.latitude, e.longitude) < 20)
        assertTrue(abs(e.origin - origin) < 3)
        assertEquals(1, monitor.estimates().size)
        assertTrue(monitor.estimates()[0].stations >= e.stations)
        assertEquals(StationActivity.LIVE, monitor.activity().getValue(stations[0].key))
        now += 1000
        monitor.tick()
        assertTrue(monitor.estimates().isEmpty())
        assertEquals(StationActivity.SILENT, monitor.activity().getValue(stations[0].key))
    }

    @Test fun ownStationTakesPart() {
        var now = 100.0
        val monitor = WaveMonitor(ring(4), clock = { now })
        monitor.addHome("AM.R0000", Home(36.5, -119.5), 99.0, 100.0, noise(100, 100, 1))
        for ((i, s) in ring(4).withIndex()) monitor.addPick(Pick(s.key, s.latitude, s.longitude, 100.0 + i))
        monitor.addPick(Pick("AM.R0000", 36.5, -119.5, 400.0))
        assertTrue(monitor.tick().isEmpty())          // too late to belong to the others
    }

    @Test fun tapeStartsAtTheLeftAndNeverDrawsWithoutData() {
        var wall = 6000.0
        var mono = 50.0
        val clock = DrumClock({ wall }, { mono })
        val tape = DrumTape(6000, clock, { mono })
        val buffer = SampleBuffer(3600.0)
        assertTrue(tape.update(null, 60.0, 1f, 0.7, 9.0).strokes.isEmpty())
        buffer.add(5940.0, 100.0, noise(6000, 500, 3))
        var drawn = 0
        var last = 0.0
        var first: Stroke? = null
        for (step in 0 until 600) {                       // 60 s of packets every 0.5 s
            if (step % 5 == 0 && step < 300) {
                buffer.add(6000.0 + step / 10.0, 100.0, noise(50, 500, step))
            }
            wall += 0.1
            mono += 0.1
            val u = tape.update(buffer, 60.0, 1f, 0.7, 9.0)
            assertTrue("drum went backwards", u.time >= last - 1e-9)
            last = u.time
            if (first == null) first = u.strokes.firstOrNull()
            drawn += u.strokes.size
            // nothing is drawn beyond the newest sample
            val limit = tape.geometry.axialMm(buffer.endTime()) + 16
            assertTrue(u.strokes.all { it.high <= limit })
        }
        assertNotNull(first)
        assertTrue(first!!.low < DrumGeometry.MARGIN_MM + 16)      // starts at the left edge
        assertTrue(drawn in 1000..4000)
        // the data stopped half way: the pen lifted
        assertTrue(!tape.update(buffer, 60.0, 1f, 0.7, 9.0).writing)
    }

    @Test fun tapeWaitsForHistoryToArrive() {
        var mono = 10.0
        val tape = DrumTape(2048, DrumClock({ 10_000.0 }, { mono }), { mono })
        val buffer = SampleBuffer(3600.0)
        for (step in 0 until 20) {                     // an hour of history arriving quickly
            buffer.add(6200.0 + step * 180, 100.0, noise(18000, 500, step))
            mono += 0.2
            assertTrue(tape.update(buffer, 60.0, 1f, 0.0, 0.0).strokes.isEmpty())
        }
        buffer.add(9800.0, 100.0, noise(20000, 500, 99))      // caught up
        mono += 1.0
        tape.update(buffer, 60.0, 1f, 0.0, 0.0)
        assertTrue("sheet begins at the present", abs(tape.geometry.sheetStart(0) - 10_000.0) < 61)
        // earlier data on request
        tape.restart(history = true)
        val u = tape.update(buffer, 60.0, 1f, 0.0, 0.0)
        assertTrue(u.newSheet)
        assertTrue(u.strokes.size > 20_000)
    }

    @Test fun penMatchesDesktop() {
        val cases = mapOf("pen_a" to (0.7 to 15.0), "pen_b" to (0.2 to 5.0), "pen_c" to (1.5 to 40.0))
        for ((name, c) in cases) {
            val expected = lines("$name.txt").map { it.trim().toDouble() }
            val got = Deflection.penKernel(100.0, c.second, c.first)
            assertEquals(name, expected.size, got.size)
            for (i in expected.indices) assertEquals("$name $i", expected[i], got[i], 1e-9)
        }
        val signal = lines("signal.txt").map { it.trim().toFloat() }.toFloatArray()
        val values = FloatArray(signal.size) { signal[it] - 5000f }
        Deflection.autoZero(values, 100.0, 10.0)
        val config = DrumConfig(zeroAdjustMm = 1.5, maxDeflectionMm = 4.0, fullTravel = false)
        val got = Deflection.toMillimetres(values, 100.0, 0.004 * 1.5 * 0.8 * 1.2, config)
        val expected = lines("deflection.txt").map { it.trim().toDouble() }
        for (i in expected.indices) assertEquals("sample $i", expected[i], got[i].toDouble(), 0.01)
    }

    @Test fun drumSettingsChangeTheSheet() {
        var mono = 10.0
        val tape = DrumTape(2048, DrumClock({ 10_000.0 }, { mono }), { mono })
        val buffer = SampleBuffer(3600.0)
        buffer.add(9000.0, 100.0, noise(100_000, 500, 5))
        val timeOfDay = DrumConfig(leftEdge = false, stepped = true)
        val u = tape.update(buffer, timeOfDay, Calibration(), 1f, 0.0, 0.0)
        assertEquals(0L, tape.geometry.firstRevolution)
        assertTrue(u.strokes.isNotEmpty())             // what is held appears at its time of day
        val rows = u.strokes.map { ((it.low + it.high) / 2 - DrumGeometry.MARGIN_MM) / 10 }
        assertTrue("stepped rows stay level", rows.count { abs(it - Math.floor(it) - 0.5) < 0.3 } > rows.size * 0.9)
        // another speed is another layout
        mono += 1
        tape.update(buffer, timeOfDay.copy(secondsPerTurn = 300.0), Calibration(), 1f, 0.0, 0.0)
        assertEquals(300.0, tape.geometry.period, 0.0)
        // a fixed calibration draws large counts at the pen's limit
        mono += 1
        val loud = tape.update(buffer, timeOfDay, Calibration("x", InputUnits.COUNTS, mmPerCount = 10.0), 1f,
            0.0, 0.0)
        assertTrue(loud.newSheet)
        assertTrue(loud.strokes.maxOf { it.high - it.low } > 25)
        val tiny = DrumConfig(widthMm = 50.0, advanceMm = 200.0).limited().geometry
        assertEquals(1, tiny.rows)
        assertEquals(1.0, DrumConfig(secondsPerTurn = -5.0).limited().secondsPerTurn, 0.0)
    }

    @Test fun drumGeometryFollowsTheDesktopRules() {
        val g = DrumGeometry(60.0).anchoredAt(125.0)
        assertEquals(27, g.rows)
        assertEquals(120.0, g.sheetStart(0), 1e-9)
        assertEquals(0, g.row(125.0))
        assertEquals(12 + (1 + 0.5) * 10, g.axialMm(210.0), 1e-9)
        assertEquals(1, g.sheet(120.0 + g.sheetSeconds))
        assertEquals(-1, g.sheet(119.0))
    }
}
