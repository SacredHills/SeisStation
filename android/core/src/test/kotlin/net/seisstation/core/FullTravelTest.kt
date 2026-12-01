package net.seisstation.core

import org.junit.Assert.assertEquals
import org.junit.Test

class FullTravelTest {
    @Test fun onlyThePaperLimitsAFullTravelPen() {
        val counts = floatArrayOf(0f, 100_000f, -1_000_000_000f)
        val full = DrumConfig(autoZeroSeconds = 0.0, damping = 0.0)
        val free = Deflection.toMillimetres(counts, 100.0, 0.001, full)
        assertEquals(100.0, free[1].toDouble(), 1e-3)       // far past the 15 mm maximum
        assertEquals(-300.0, free[2].toDouble(), 1e-3)      // the width of the paper
        val limited = Deflection.toMillimetres(counts, 100.0, 0.001, full.copy(fullTravel = false))
        assertEquals(15.0, limited[1].toDouble(), 1e-3)
        assertEquals(-15.0, limited[2].toDouble(), 1e-3)
    }
}
