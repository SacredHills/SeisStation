package net.seisstation.core

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

/** Reference files come from ObsPy, SciPy and the desktop program (tools/make_fixtures.py). */
private fun bytes(name: String): ByteArray =
    CoreTest::class.java.getResourceAsStream("/$name")!!.use { it.readBytes() }

private fun numbers(name: String) = String(bytes(name)).trim().lines().map { it.trim().toDouble() }

private fun records(name: String): List<MiniSeedRecord> {
    val all = bytes("$name.mseed")
    assertEquals(0, all.size % 512)
    return (all.indices step 512).map { MiniSeed.decode(all, it, 512) }
}

class CoreTest {
    private fun checkDecoding(name: String) {
        val expected = numbers("$name.txt").map { it.toInt() }.toIntArray()
        val list = records(name)
        val joined = list.flatMap { it.samples.asList() }.toIntArray()
        assertArrayEquals(name, expected, joined)
        assertEquals("XX.TEST.00.EHZ", list[0].key)
        assertEquals(100.0, list[0].sampleRate, 1e-9)
        assertEquals(1772600767.123456, list[0].start, 2e-4)
        var next = list[0].start
        for (r in list) {
            assertEquals(next, r.start, 2e-4)
            next = r.start + r.samples.size / r.sampleRate
        }
    }

    @Test fun nearestTownLabel() {
        val places = Places("# comment\nRiverside\tCalifornia\tUnited States of America\t33.942\t-117.398\n" +
            "Paris\tParis\tFrance\t48.867\t2.333\n")
        assertEquals("near Riverside, California · 1 km", places.label(33.95, -117.4))
        assertEquals("near Paris, France · 2 km", places.label(48.85, 2.35))
    }
    @Test fun stationsAreSpreadOut() {
        fun st(code: String, lat: Double, lon: Double, d: Double) = RemoteStation("AM", code, "00", "EHZ", lat, lon, d)
        val list = listOf(
            st("FAR", 34.6, -117.0, 66.0), st("NEAR", 34.0, -117.0, 1.0),
            st("CLOSE", 34.01, -117.0, 2.0),   // about 1 km from NEAR
            st("OK", 34.2, -117.0, 22.0),      // about 22 km from NEAR
            st("FARTWIN", 34.605, -117.0, 66.5), // about 0.5 km from FAR
        )
        assertEquals(listOf("NEAR", "OK", "FAR"), list.spreadOut(16.09).map { it.code })
        // everything within 30 km is kept, the twin far away is still dropped
        assertEquals(listOf("NEAR", "CLOSE", "OK", "FAR"), list.spreadOut(16.09, 30.0).map { it.code })
        assertEquals(5, list.spreadOut(0.0).size)
    }
    @Test fun decodesSteim2() = checkDecoding("steim2")
    @Test fun decodesSteim1() = checkDecoding("steim1")
    @Test fun decodesLittleEndian() = checkDecoding("steim2le")
    @Test fun decodesInt32() = checkDecoding("int32")
    @Test fun decodesInt16() = checkDecoding("int16")

    @Test(expected = MiniSeedError::class)
    fun refusesDamagedData() {
        val data = bytes("steim2.mseed").copyOf(512)
        for (i in 200 until 220) data[i] = (data[i] + 1).toByte()
        MiniSeed.decode(data)
    }

    @Test fun filterMatchesDesktop() {
        val x = numbers("signal.txt").map { it.toFloat() }.toFloatArray()
        val bands = mapOf("band_a" to (0.7 to 9.0), "band_b" to (0.1 to 2.0),
            "band_c" to (1.0 to 45.0), "band_d" to (5.0 to 20.0))
        for ((name, band) in bands) {
            val expected = numbers("$name.txt")
            val out = Bandpass.design(band.first, band.second, 100.0)!!.apply(x)
            val worst = expected.indices.maxOf { abs(expected[it] - out[it]) }
            assertTrue("$name differs by $worst", worst < 0.05)
        }
    }

    @Test fun filterRestartsAfterGap() {
        val f = Bandpass.design(1.0, 10.0, 100.0)!!
        val data = FloatArray(300) { 1000f }
        data[150] = Float.NaN
        val out = f.apply(data)
        assertTrue(out[150].isNaN())
        assertTrue(abs(out[151]) < 1e-3 && abs(out[299]) < 1e-3)
        assertNull(Bandpass.design(60.0, 80.0, 100.0))
    }

    @Test fun spectrogramMatchesDesktop() {
        val x = numbers("signal.txt").map { it.toFloat() }.toFloatArray()
        val s = Spectrogram.compute(Window(0.0, 100.0, x), 20, 256)!!
        val expected = String(bytes("spectrogram.txt")).trim().lines().map { line ->
            line.trim().split(Regex("\\s+")).map { it.toDoubleOrNull() ?: Double.NaN }
        }
        assertEquals(20, expected.size)
        for (c in 0 until 20) for (b in 0 until s.bins) {
            val want = expected[c][b]
            val got = s.at(c, b).toDouble()
            if (want.isNaN()) assertTrue(got.isNaN()) else if (want > -20) assertEquals(want, got, 0.01)
        }
    }

    @Test fun bufferKeepsGapsAndLateData() {
        val b = SampleBuffer(10.0)
        b.add(100.0, 10.0, intArrayOf(1, 2, 3))
        b.add(101.0, 10.0, intArrayOf(7, 8))
        var w = b.read(100.0, 101.2)
        assertEquals(12, w.data.size)
        assertTrue(w.data[5].isNaN())
        assertEquals(7f, w.data[10])
        b.add(100.5, 10.0, intArrayOf(5, 6))               // a late packet fills its place
        w = b.read(100.0, 101.2)
        assertEquals(5f, w.data[5])
        assertEquals(101.2, b.endTime(), 1e-9)
    }

    @Test fun bufferDropsOldDataAndRestartsAfterLongJump() {
        val b = SampleBuffer(2.0)                          // 20 samples
        b.add(0.0, 10.0, IntArray(15) { it })
        b.add(1.5, 10.0, IntArray(15) { 15 + it })
        assertEquals(1.0, b.startTime(), 1e-9)
        assertEquals(10f, b.read(1.0, 3.0).data[0])
        assertTrue(b.read(0.0, 1.0).data.all { it.isNaN() })
        b.add(500.0, 10.0, intArrayOf(9))
        assertEquals(500.0, b.startTime(), 1e-9)
        assertTrue(b.read(1.0, 3.0).data.all { it.isNaN() })
        b.add(499.0, 10.0, intArrayOf(4))                  // older, but still inside the buffer
        assertEquals(499.0, b.startTime(), 1e-9)
        val w = b.read(499.0, 500.1)
        assertEquals(4f, w.data[0]); assertTrue(w.data[5].isNaN()); assertEquals(9f, w.data[10])
    }

    @Test fun bufferNeverShowsOverwrittenValues() {
        val b = SampleBuffer(2.0)
        b.add(0.0, 10.0, IntArray(20) { 1 })
        b.add(2.9, 10.0, intArrayOf(2))
        val w = b.read(1.0, 3.0)
        assertEquals(10, w.data.count { it == 1f })
        assertEquals(9, w.data.count { it.isNaN() })
    }

    @Test fun drumRowsFollowTheClockAndStopAtTheData() {
        assertEquals(3600.0, Drum.rowStart(4000.0, 900), 1e-9)
        val b = SampleBuffer(7200.0)
        b.add(900.0, 10.0, IntArray(10000) { if (it % 2 == 0) 100 else -100 })   // 900 .. 1900 s
        val page = Drum.page(b, 4, 900, 90)
        assertEquals(listOf(900.0, 1800.0), page.rows.map { it.start })
        assertEquals(1900.0, page.newest, 1e-6)
        assertEquals(400f, page.fullScale, 1f)
        val current = page.rows.last().envelope
        assertEquals(-100f, current.low[0], 1f)
        assertTrue("nothing is drawn past the newest sample", current.high[11].isNaN())
        assertTrue(Drum.page(SampleBuffer(10.0), 4, 900, 90).rows.isEmpty())
        assertEquals(2, Drum.page(b, 4, 900, 90, low = 0.5, high = 4.0).rows.size)
    }

    @Test fun datacast() {
        val p = Datacast.parse("{'EHZ', 1507760140.530, 614, -916, 1095}".toByteArray())!!
        assertEquals("EHZ", p.channel)
        assertArrayEquals(intArrayOf(614, -916, 1095), p.samples)
        assertNull(Datacast.parse("{'EHZ', 1507760140.530, 614, , 1}".toByteArray()))
        assertNull(Datacast.parse("{'EHZ', 1507760140.530, 99999999999}".toByteArray()))
        assertNull(Datacast.parse("hello".toByteArray()))
        val rates = RateDetector()
        fun packet(t: Double) = DatacastPacket("EHZ", t, IntArray(25))
        assertEquals(0, rates.update(packet(10.0)))
        assertEquals(0, rates.update(packet(10.25)))
        assertEquals(100, rates.update(packet(10.5)))
        assertEquals(100, rates.update(packet(11.0)))      // one lost datagram
    }

    @Test fun json() {
        val v = Json.parse("""{"a":[1,-2.5e2,true,null,"xA\n"],"b":{}}""") as Map<*, *>
        assertEquals(listOf(1.0, -250.0, true, null, "xA\n"), v["a"])
        for (bad in listOf("{", "[1,]", "{\"a\" 1}", "[1] x", "tru", "\"abc")) {
            assertTrue(bad, runCatching { Json.parse(bad) }.exceptionOrNull() is JsonError)
        }
    }

    // test data only: these are not real earthquakes
    private val feed = """{"type":"FeatureCollection","features":[
      {"id":"test1","properties":{"mag":3.4,"place":"test place A","time":1000000000,"url":"u","status":"reviewed"},
       "geometry":{"coordinates":[-117.0,34.0,8.2]}},
      {"id":"test2","properties":{"mag":6.5,"place":"test place B","time":1000500000},
       "geometry":{"coordinates":[140.0,36.0,null]}},
      {"id":"test3","properties":{"mag":null,"time":1000100000},"geometry":{"coordinates":[-117.1,34.1,1]}},
      {"id":"gone","properties":{"mag":5.0,"time":1,"status":"deleted"},"geometry":{"coordinates":[0,0,0]}},
      {"id":"bad","properties":{"mag":1.0},"geometry":{"coordinates":[0,0,0]}}]}"""

    @Test fun quakesAreParsedNewestFirstWithoutInventingValues() {
        val q = Usgs.parse(feed)
        assertEquals(listOf("test2", "test3", "test1"), q.map { it.id })
        assertNull(q[0].depthKm); assertNull(q[1].magnitude)
        assertEquals(1000500.0, q[0].time, 1e-9)
    }

    @Test fun filtersAndAlerts() {
        val q = Usgs.parse(feed)
        val home = Home(34.0, -117.2)
        assertEquals(listOf("test3", "test1"), q.filter { QuakeFilter(0.0, 100.0).accepts(it, home) }.map { it.id })
        assertEquals(listOf("test2", "test1"), q.filter { QuakeFilter(2.5).accepts(it, home) }.map { it.id })
        val rules = AlertRules(3.0, 100.0, 6.0, 1e7)
        val (first, remembered) = rules.select(q, null, home, 1001000.0)
        assertTrue(first.isEmpty()); assertEquals(3, remembered.size)
        val (fresh, seen) = rules.select(q, emptySet(), home, 1001000.0)
        assertEquals(listOf("test2", "test1"), fresh.map { it.id })
        assertTrue(rules.select(q, seen, home, 1001000.0).first.isEmpty())
        assertEquals(listOf("test2"), rules.select(q, emptySet(), null, 1001000.0).first.map { it.id })
        assertTrue(AlertRules(maxAgeSeconds = 10.0).select(q, emptySet(), home, 2000000.0).first.isEmpty())
    }

    @Test fun stationTable() {
        val text = """#Network | Station | Location | Channel | Latitude | Longitude | Elevation | SampleRate
CI|AAA|--|EHZ|34.5|-117.0|1|100
CI|AAA|--|HHZ|34.5|-117.0|1|100
CI|BBB|10|BHZ|34.1|-117.0|1|40
CI|BBB|00|BHZ|34.1|-117.0|1|40
CI|CCC|--|HHE|34.0|-117.0|1|100
junk line"""
        val s = Stations.parse(text, 34.0, -117.0)
        assertEquals(listOf("CI.BBB", "CI.AAA"), s.map { it.key })
        assertEquals("00BHZ.D", s[0].request.selector)
        assertEquals("HHZ.D", s[1].request.selector)
        assertEquals(11.1, s[0].distanceKm, 0.1)
        assertTrue(Stations.parse("", 0.0, 0.0).isEmpty())
        assertTrue(Stations.url(34.0, -117.0, 300.0, 0.0).contains("maxradius=2.698"))
    }

    @Test fun onlyStreamingStationsAreOffered() {
        val now = 1_796_000_000.0                    // 2026-11-30T..Z
        val recent = java.time.Instant.ofEpochSecond(now.toLong() - 30)
        val old = java.time.Instant.ofEpochSecond(now.toLong() - 7200)
        val listing = """FDSN:CI_ADO__H_H_Z/MSEED $old $recent
FDSN:CI_PASC_00_B_H_Z/MSEED $old $recent
FDSN:CI_GONE__H_H_Z/MSEED $old $old
rubbish"""
        val live = Stations.parseLive(listing, now)
        assertEquals(setOf("CI.ADO..HHZ", "CI.PASC.00.BHZ"), live)
        val table = """#Network|Station|Location|Channel|Latitude|Longitude
CI|ADO|--|HHZ|34.5|-117.4
CI|PASC|00|HHZ|34.1|-118.1
CI|PASC|00|BHZ|34.1|-118.1
CI|SSS|--|HHZ|34.0|-117.5"""
        val stations = Stations.parse(table, 34.0, -117.5, live)
        assertEquals(listOf("CI.ADO" to "HHZ", "CI.PASC" to "BHZ"), stations.map { it.key to it.channel })
    }

    @Test fun geography() {
        assertEquals(111.19, Geo.distanceKm(0.0, 0.0, 1.0, 0.0), 0.01)
        assertEquals(0.5, Geo.mercatorY(0.0), 1e-9)
        assertEquals(34.0, Geo.latitude(Geo.mercatorY(34.0)), 1e-7)
        for ((lat, lon) in Geo.circle(34.0, -117.0, 300.0, 8)) {
            assertNotNull(lat); assertEquals(300.0, Geo.distanceKm(34.0, -117.0, lat, lon), 0.01)
        }
    }
}
