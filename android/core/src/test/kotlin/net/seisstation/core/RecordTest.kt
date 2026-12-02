package net.seisstation.core

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.DataInputStream
import java.io.File
import java.nio.file.Files
import java.util.Random
import kotlin.math.abs
import kotlin.math.sin

/** Detection, matching, files, recording and audio, against the desktop program where it matters. */
class RecordTest {
    private fun lines(name: String) =
        javaClass.getResourceAsStream("/$name")!!.bufferedReader().readLines().filter { it.isNotBlank() }

    private fun numbers(name: String) = lines(name).map { it.trim().toInt() }.toIntArray()

    private fun temporary() = Files.createTempDirectory("seis").toFile().apply { deleteOnExit() }

    // ---- detection -----------------------------------------------------------------

    @Test fun detectionsMatchTheDesktopProgram() {
        val signal = numbers("detector_signal.txt")
        val usual = DetectorConfig()
        val cases = mapOf(
            "usual" to usual,
            "unfiltered" to usual.copy(filterEnabled = false, separationSeconds = 5.0, minEventSeconds = 4.0),
            "short_max" to usual.copy(maxEventSeconds = 8.0, onThreshold = 3.0),
        )
        val expected = lines("detector_events.txt").map { it.split(" ") }.groupBy { it[0] }
        for ((name, config) in cases) {
            val found = ArrayList<Pair<DetectionKind, Detection>>()
            var id = 0L
            val detector = EventDetector(config, { 0.0 }, { ++id }) { kind, event ->
                if (kind != DetectionKind.START) found.add(kind to event)
            }
            var i = 0
            while (i < signal.size) {
                var n = 137
                val gaps = listOf(70000 until 70100, 100250 until 100400)
                val inside = gaps.firstOrNull { i in it }
                if (inside != null) { i = inside.last + 1; continue }
                for (gap in gaps) if (i < gap.first && gap.first < i + n) n = gap.first - i
                val end = minOf(signal.size, i + n)
                detector.process(Segment.of("XX.TEST.00.EHZ", 1000.0 + i / 100.0, 100.0, signal.copyOfRange(i, end)))
                i += n
            }
            detector.finish()
            val want = expected.getValue(name)
            assertEquals(name, want.size, found.size)
            for ((row, got) in want.zip(found)) {
                val (kind, event) = got
                assertEquals(name, row[1], kind.name.lowercase())
                assertEquals(name, row[2].toDouble(), event.start, 0.02)
                assertEquals(name, row[3].toDouble(), event.end!!, 0.02)
                assertEquals(name, row[4].toDouble(), event.peakRatio, row[4].toDouble() * 0.01)
                assertEquals(name, row[5].toDouble(), event.peakAmplitude, row[5].toDouble() * 0.001)
                assertEquals(name, row[6] == "1", event.clipped)
                assertEquals(name, row[7] == "1", event.dataGap)
            }
        }
    }

    @Test fun overridesApplyToOneChannel() {
        val config = DetectorConfig(overrides = """{"ENZ": {"on_threshold": 6, "off_threshold": 9}}""")
        assertEquals(6.0, config.forChannel("ENZ").onThreshold, 0.0)
        assertEquals(6.0, config.forChannel("ENZ").offThreshold, 0.0)
        assertEquals(4.0, config.forChannel("EHZ").onThreshold, 0.0)
        assertNull(DetectorConfig.parseOverrides("not json"))
    }

    // ---- matching ------------------------------------------------------------------

    @Test fun travelTimesAreCloseToTauP() {
        var worst = 0.0
        var large = 0
        var count = 0
        for (line in lines("traveltimes.txt")) {
            val v = line.split(" ").map { it.toDouble() }
            for ((shear, truth) in listOf(false to v[2], true to v[3])) {
                if (truth < 0) continue
                val got = Iasp91.time(v[0], v[1], shear) ?: continue
                count++
                val error = abs(got - truth)
                if (error > 3) large++ else worst = maxOf(worst, error)
            }
        }
        println("travel times: $count compared, worst of the close ones $worst s, $large further off")
        assertTrue(count > 1000)
        assertTrue("$large of $count far off", large <= count / 100)
    }

    @Test fun matchingAgreesWithTheDesktopProgram() {
        val start = 1_800_000_000.0
        val home = Home(34.0, -118.0)
        val quakes = ArrayList<Quake>()
        var differences = 0
        var matched = 0
        val rows = lines("matcher.txt")
        for (row in rows.dropLast(1)) {
            val v = row.split(" ")
            val quake = Quake(v[0], v[1].toDouble(), v[2].toDouble(), v[3].toDouble(), v[4].toDoubleOrNull(),
                v[5].toDoubleOrNull(), "", "")
            quakes.add(quake)
            val found = Matcher.match(start, home, listOf(quake)).firstOrNull()
            if (v[6] == "none") {
                if (found != null) differences++
            } else if (found == null || !found.category.startsWith(v[6])) {
                differences++
            } else {
                matched++
                assertEquals(v[8].toDouble(), found.distanceKm, 0.5)
                assertEquals(v[9].toDouble(), found.predictedP - start, 3.0)
                assertEquals(v[7].toDouble(), found.score, 0.05)
            }
        }
        println("matching: $matched agree, $differences differ at a limit")
        assertTrue(matched > 100)
        assertTrue("$differences differ", differences <= 3)
        val ranked = rows.last().split(" ").drop(1)
        // near ties may swap places, because the travel times here are interpolated
        val mine = Matcher.match(start, home, quakes).map { it.quake.id }
        assertEquals(ranked.first(), mine.first())
        assertTrue("$mine", mine.count { it in ranked } >= ranked.size - 1)
    }

    @Test fun usgsProductsAreRead() {
        val details = UsgsDetails.parse("""{"properties": {"url": "https://u/x", "felt": 12, "products": {
            "origin": [{}], "shakemap": [{"preferredWeight": 2, "properties": {"maxmmi": "5.1"},
            "contents": {"download/intensity.jpg": {"url": "https://u/i.jpg"}}}]}}}""")
        assertEquals(listOf("origin", "shakemap"), details.products)
        assertEquals(12, details.felt)
        assertEquals("https://u/x/shakemap", details.shakeMapPage)
        assertEquals("https://u/i.jpg", details.shakeMapImage)
        assertEquals("5.1", details.maxIntensity)
        assertNull(UsgsDetails.parse("""{"properties": {}}""").shakeMapPage)
    }

    // ---- files ---------------------------------------------------------------------

    private fun noise(count: Int, size: Int, seed: Long = 5) =
        Random(seed).let { r -> IntArray(count) { (r.nextLong() % (size + 1L)).toInt() } }

    @Test fun miniSeedRoundTripsEveryStepSize() {
        val values = noise(1000, 7) + noise(1000, 400) + noise(1000, 20000) + noise(500, 8_000_000) +
            noise(200, 2_000_000_000)
        val segment = Segment.of("AM.R0000.00.EHZ", 1_767_323_045.123456, 100.0, values)
        val bytes = MiniSeedWriter.encode(listOf(segment))
        assertEquals(0, bytes.size % 512)
        assertTrue(bytes.size < values.size * 4)
        val back = MiniSeed.read(bytes)
        assertEquals(1, back.size)
        assertEquals("AM.R0000.00.EHZ", back[0].nslc)
        assertEquals(segment.start, back[0].start, 1e-5)
        assertArrayEquals(segment.data, back[0].data, 0.0)
    }

    @Test fun miniSeedKeepsGapsDecimalsAndUnusualRates() {
        val a = Segment.of("XX.TEST..EHZ", 100.0, 100.0, intArrayOf(1, 2, 3))
        val b = Segment.of("XX.TEST..EHZ", 200.0, 100.0, intArrayOf(4))
        val c = Segment("XX.TEST..LDF", 5.0, 0.5, doubleArrayOf(1.5, -2.25), integer = false)
        val d = Segment.of("XX.TEST..BHZ", 5.0, 12.5, intArrayOf(9, 8))
        val back = MiniSeed.read(MiniSeedWriter.encode(listOf(a, b, c, d)))
        assertEquals(4, back.size)
        assertEquals(12.5, back[0].rate, 1e-6)
        assertEquals(listOf(100.0, 200.0), back.filter { it.channel == "EHZ" }.map { it.start })
        val decimals = back.first { it.channel == "LDF" }
        assertEquals(0.5, decimals.rate, 1e-9)
        assertFalse(decimals.integer)
        assertArrayEquals(c.data, decimals.data, 0.0)
    }

    @Test fun sacCarriesTheDataAndWhatIsKnown() {
        val segment = Segment.of("AM.R0000.00.EHZ", 1_767_323_045.123456, 100.0, noise(500, 8_000_000))
        val origin = OriginInfo("ci12345678", segment.start - 12.5, 34.5, -117.5, 8.0, 3.2)
        val bytes = Sac.encode(segment, StationInfo(34.0, -118.0), origin, 3.9965e8)
        val back = Sac.read(bytes)
        assertEquals(segment.nslc, back.nslc)
        assertEquals(segment.start, back.start, 2e-6)
        assertEquals(100.0, back.rate, 0.0)
        assertArrayEquals(segment.data, back.data, 0.0)
        val headers = Sac.headers(bytes).toMap()
        assertEquals("COUNTS", headers["kuser0"])
        assertEquals("UNCONFRM", headers["kuser2"])
        assertEquals("ci12345678", headers["kevnm"])
        assertEquals(-12.5, headers.getValue("o").toDouble(), 0.01)
        assertEquals("34", headers["stla"])
        assertNull(headers["stel"])
        assertNull(Sac.headers(Sac.encode(segment)).toMap()["mag"])
    }

    @Test fun sacExportNamesEveryStretch() {
        val folder = temporary()
        val parts = listOf(Segment.of("AM.R0000.00.EHZ", 0.0, 100.0, intArrayOf(1)),
            Segment.of("AM.R0000.00.EHZ", 10.0, 100.0, intArrayOf(2)))
        assertEquals(listOf("EHZ.sac", "EHZ_02.sac"), Sac.export(parts, folder).map { it.name })
        assertEquals(listOf("EHZ-2.sac", "EHZ_02-2.sac"), Sac.export(parts, folder).map { it.name })
        assertEquals(2, WaveFiles.read(folder.listFiles()!!.sorted()).map { it.start }.distinct().size)
    }

    @Test fun csvHasOneRowPerSample() {
        val out = java.io.ByteArrayOutputStream()
        Csv.write(listOf(Segment.of("AM.R0000.00.EHZ", 1_767_323_045.5, 100.0, intArrayOf(7, -8))), out)
        assertEquals("nslc,time_utc,epoch_seconds,value\r\n" +
            "AM.R0000.00.EHZ,2026-01-02T03:04:05.500Z,1767323045.500000,7\r\n" +
            "AM.R0000.00.EHZ,2026-01-02T03:04:05.510Z,1767323045.510000,-8\r\n", out.toString())
    }

    @Test fun aBufferCanBeExportedAroundItsGaps() {
        val buffer = SampleBuffer(60.0)
        buffer.add(10.0, 100.0, intArrayOf(1, 2, 3))
        buffer.addValues(20.0, 100.0, doubleArrayOf(4.5))
        val parts = buffer.segments("AM.R0000.00.EHZ", 0.0, 30.0)
        assertEquals(listOf(10.0, 20.0), parts.map { Math.round(it.start * 100) / 100.0 })
        assertTrue(parts[0].integer)
        assertFalse(parts[1].integer)
        assertArrayEquals(doubleArrayOf(1.0, 2.0, 3.0), parts[0].data, 0.0)
    }

    // ---- audio ---------------------------------------------------------------------

    @Test fun audioMatchesTheDesktopProgram() {
        val x = numbers("audio_signal.txt")
        val parts = listOf(Segment.of("XX.TEST.00.EHZ", 0.0, 100.0, x.copyOfRange(0, 1700)),
            Segment.of("XX.TEST.00.EHZ", 19.0, 100.0, x.copyOfRange(1700, x.size)))
        val cases = mapOf(
            "usual" to AudioSettings(),
            "pitched" to AudioSettings(pitch = 1.5, gain = 0.7),
            "slowed" to AudioSettings(speed = 60.0, sampleRate = 22050, playbackRate = 8000),
            "lower" to AudioSettings(speed = 1000.0, pitch = 0.5, sampleRate = 48000),
        )
        for ((name, settings) in cases) {
            val bytes = javaClass.getResourceAsStream("/audio_$name.f32")!!.readBytes()
            val input = DataInputStream(bytes.inputStream())
            val want = FloatArray(bytes.size / 4) { input.readFloat() }
            val got = Sonifier.sonify(parts, settings)
            assertEquals(name, want.size, got.size)
            var worst = 0f
            for (i in want.indices) worst = maxOf(worst, abs(want[i] - got[i]))
            println("audio $name: ${got.size} samples, largest difference $worst")
            assertTrue("$name differs by $worst", worst < 0.002f)
        }
    }

    @Test fun wavIsSixteenBitMono() {
        val out = java.io.ByteArrayOutputStream()
        Wav.write(floatArrayOf(0f, 1f, -1f, 2f), 44100, out)
        val bytes = out.toByteArray()
        assertEquals(52, bytes.size)
        assertEquals("RIFF", String(bytes, 0, 4))
        assertEquals(32767, (bytes[46].toInt() and 255) or (bytes[47].toInt() shl 8))
    }

    @Test(expected = IllegalArgumentException::class)
    fun audioLongerThanTwentyMinutesIsRefused() {
        Sonifier.sonify(listOf(Segment.of("XX.T..EHZ", 0.0, 100.0, IntArray(200_000))), AudioSettings(speed = 1.0))
    }

    // ---- recording -----------------------------------------------------------------

    private class Run(val folder: File, recording: RecordingSettings = RecordingSettings(continuous = true, minFreeMb = 0)) {
        var now = 1_767_323_000.0
        val found = ArrayList<Pair<DetectionKind, Detection>>()
        val library = Library(folder)
        val log = StationLog(folder, library, DetectorConfig(), recording,
            { channels -> mapOf("station" to mapOf("latitude" to 34.0, "longitude" to -118.0),
                "sensitivities" to channels.associateWith { 3.9965e8 }) },
            { kind, event -> found.add(kind to event) }, { now }, { now })

        /** Feeds one second packets of noise from [from] to [to], with a burst of strong motion. */
        fun feed(from: Int, to: Int, burst: IntRange = IntRange.EMPTY) {
            for (second in from until to) {
                val random = Random(second.toLong())
                val size = if (second in burst) 4000 else 100
                val data = IntArray(100) { (random.nextGaussian() * size + 500 * sin(it / 3.0)).toInt() }
                now = 1_767_323_000.0 + second + 1
                log.add(Segment.of("AM.R0000.00.EHZ", now - 1, 100.0, data))
                log.tick()
            }
        }
    }

    @Test fun anEventIsDetectedAndRecordedWithWhatCameBefore() {
        val folder = temporary()
        val run = Run(folder)
        run.feed(0, 200, 100..107)
        run.log.flush()
        assertEquals(listOf(DetectionKind.START, DetectionKind.END), run.found.map { it.first })
        val event = run.library.events().single().detection
        assertEquals(1_767_323_100.0, event.start, 1.0)
        assertEquals("complete", event.recordingStatus)
        val files = File(event.recordingPath)
        assertTrue(File(files, "event_info.json").exists())
        assertTrue(File(files, "EHZ.sac").exists())
        assertFalse(File(files, "waveform.mseed.part").exists())
        val data = loadRecording(files).single()
        assertEquals(event.start - 30, data.start, 0.02)
        assertEquals(event.end!! + 60, data.end, 0.02)
        val continuous = run.library.recordings().single { it.kind == "continuous" }
        assertEquals(200.0, continuous.end!! - continuous.start, 0.01)
        assertEquals(20000, loadRecording(File(continuous.path)).sumOf { it.size })
        // everything is still there after a restart
        val again = Library(folder)
        assertEquals(event, again.events().single().detection)
        assertEquals(run.library.recordings(), again.recordings())
    }

    @Test fun dataSentAgainAfterARestartAreNotRecordedTwice() {
        val folder = temporary()
        val first = Run(folder)
        first.feed(0, 150, 100..107)
        first.log.flush()
        val second = Run(folder)
        second.feed(0, 220, 100..107)
        second.log.flush()
        assertTrue(second.found.isEmpty())
        assertEquals(1, second.library.events().size)
        val continuous = second.library.recordings().single { it.kind == "continuous" }
        val data = loadRecording(File(continuous.path))
        assertEquals(22000, data.sumOf { it.size })
        assertEquals(1, data.size)
    }

    @Test fun anInterruptedEventRecordingIsRecovered() {
        val folder = temporary()
        val first = Run(folder)
        first.feed(0, 112, 100..120)
        first.log.flush()
        assertNull(first.library.events().single().detection.end)
        val second = Run(folder)
        val event = second.library.events().single().detection
        assertNotNull(event.end)
        assertTrue(event.dataGap)
        assertEquals("interrupted", event.recordingStatus)
        assertTrue(loadRecording(File(event.recordingPath)).single().size > 3000)
    }

    @Test fun manualRecordingsAndDeletion() {
        val folder = temporary()
        val run = Run(folder, RecordingSettings(continuous = false, eventRecording = false, minFreeMb = 0))
        run.feed(0, 10)
        run.log.startManual()
        run.feed(10, 40)
        assertTrue(run.log.recorder.manualRunning)
        run.log.stopManual()
        val record = run.library.recordings().single()
        assertEquals("manual", record.kind)
        assertEquals("complete", record.status)
        assertEquals(30.0, record.end!! - record.start, 0.01)
        run.log.recorder.delete(record)
        assertTrue(run.library.recordings().isEmpty())
        assertFalse(File(record.path).exists())
        val outside = record.copy(id = 99, path = temporary().path)
        assertTrue(runCatching { run.log.recorder.delete(outside) }.isFailure)
        assertTrue(File(outside.path).exists())
    }

    @Test fun oldContinuousDataAreRemovedWhenAsked() {
        val folder = temporary()
        val run = Run(folder, RecordingSettings(continuous = true, eventRecording = false, retentionDays = 1, minFreeMb = 0))
        run.feed(0, 20)
        run.log.close()
        val path = run.library.recordings().single().path
        run.now += 3 * 86400
        run.log.recorder.applyRetention()
        assertTrue(run.library.recordings().isEmpty())
        assertFalse(File(path).exists())
    }

    @Test fun matchesAreKeptWithTheDetection() {
        val folder = temporary()
        val run = Run(folder)
        run.feed(0, 200, 100..107)
        val event = run.library.events().single().detection
        val quake = Quake("ci1", event.start - 8, 34.3, -118.2, 7.0, 3.1, "5 km \"north\" of Somewhere", "https://x")
        run.library.setMatches(event.id, Matcher.match(event.start, Home(34.0, -118.0), listOf(quake)))
        val kept = Library(folder).events().single()
        assertTrue(kept.searched)
        assertEquals(quake, kept.matches.single().quake)
        run.log.delete(kept)
        assertTrue(run.library.events().isEmpty())
    }
}
