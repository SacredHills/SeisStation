package net.seisstation.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin
import kotlin.random.Random

class StationWatchTest {
    private val station = RemoteStation("XX", "TEST", "", "HHZ", 34.0, -117.0)

    /** Test noise, with an added 5 Hz burst from [burst] seconds on. Not real ground motion. */
    private fun samples(seconds: Int, burst: Int): IntArray {
        val random = Random(4)
        return IntArray(seconds * 100) { i ->
            val noise = random.nextInt(-50, 51)
            if (i >= burst * 100 && i < (burst + 5) * 100) noise + (2000 * sin(2 * PI * 5 * i / 100.0)).toInt()
            else noise
        }
    }

    @Test fun noticesASuddenSignalForAWhile() {
        var now = 1000.0 + 65
        val watch = StationWatch(listOf(station), 5.0) { now }
        watch.add("XX.TEST", "HHZ", 1000.0, 100.0, samples(65, 60))
        assertTrue(watch.moving("XX.TEST"))
        assertEquals(1065.0, watch.buffer("XX.TEST")!!.endTime(), 1e-6)
        now += 60
        assertFalse(watch.moving("XX.TEST"))
    }

    @Test fun quietDataAndOtherChannelsDoNothing() {
        val watch = StationWatch(listOf(station), 5.0) { 1065.0 }
        watch.add("XX.TEST", "HHN", 1000.0, 100.0, samples(65, 60))
        assertTrue(watch.buffer("XX.TEST")!!.isEmpty())
        watch.add("XX.TEST", "HHZ", 1000.0, 100.0, samples(65, 1000))
        assertFalse(watch.moving("XX.TEST"))
        assertNull(watch.buffer("XX.NONE"))
    }
}
