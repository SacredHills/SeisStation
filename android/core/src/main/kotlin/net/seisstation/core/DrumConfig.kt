package net.seisstation.core

import kotlin.math.PI
import kotlin.math.roundToInt
import kotlin.math.tan

/** The drum settings of the desktop program that apply to the phone. Lengths are in millimetres. */
data class DrumConfig(
    /** Recording time scale: seconds per turn (60 / rpm). */
    val secondsPerTurn: Double = 60.0,
    val circumferenceMm: Double = 600.0,
    val widthMm: Double = 300.0,
    /** How far the pen moves along the drum each turn. */
    val advanceMm: Double = 10.0,
    /** One flat row per turn instead of a continuous spiral. */
    val stepped: Boolean = false,
    /** The front of the drum moves down instead of up. */
    val frontDown: Boolean = false,
    /** A new sheet begins at the left edge; otherwise each place on the paper is a fixed time of day. */
    val leftEdge: Boolean = true,
    /** Channel on the drum; blank follows the channel shown on screen. */
    val channel: String = "",
    val zeroAdjustMm: Double = 0.0,
    val maxDeflectionMm: Double = 15.0,
    /** Trailing average taken out so that the pen stays on its line; 0 switches it off. */
    val autoZeroSeconds: Double = 10.0,
    /** Pen dynamics: damping ratio (0 off) and natural frequency. */
    val damping: Double = 0.7,
    val penFrequency: Double = 15.0,
    val gridMinorSeconds: Double = 1.0,
    val gridMajorSeconds: Double = 10.0,
    val gridAxialMm: Double = 5.0,
    /** Trace thickness in quarter millimetres, as the desktop program counts it. */
    val tracePx: Double = 2.2,
    /** ARGB colour of the trace; 0 for the usual inks. */
    val traceColor: Int = 0,
    /** How strongly the ruled grid shows, from 0 (hidden) to 1; the lettering is not affected. */
    val gridOpacity: Double = 1.0,
    /** Only the edges of the paper stop the pen; otherwise [maxDeflectionMm] does. */
    val fullTravel: Boolean = true,
) {
    /** The same settings with every value inside the range the desktop program accepts. */
    fun limited(): DrumConfig {
        fun Double.within(low: Double, high: Double, otherwise: Double) =
            if (isFinite()) coerceIn(low, high) else otherwise
        val width = widthMm.within(50.0, 1500.0, 300.0)
        return copy(
            secondsPerTurn = secondsPerTurn.within(1.0, 60000.0, 60.0),
            circumferenceMm = circumferenceMm.within(100.0, 3000.0, 600.0),
            widthMm = width,
            advanceMm = advanceMm.within(0.5, 200.0, 10.0),
            zeroAdjustMm = zeroAdjustMm.within(-50.0, 50.0, 0.0),
            maxDeflectionMm = maxDeflectionMm.within(0.5, 200.0, 15.0),
            autoZeroSeconds = autoZeroSeconds.within(0.0, 120.0, 10.0),
            damping = damping.within(0.0, 2.0, 0.7),
            penFrequency = penFrequency.within(0.5, 45.0, 15.0),
            gridMinorSeconds = gridMinorSeconds.within(0.1, 3600.0, 1.0),
            gridMajorSeconds = gridMajorSeconds.within(0.5, 3600.0, 10.0),
            gridAxialMm = gridAxialMm.within(1.0, 100.0, 5.0),
            tracePx = tracePx.within(0.5, 8.0, 2.2),
            gridOpacity = gridOpacity.within(0.0, 1.0, 1.0),
        )
    }

    val geometry: DrumGeometry
        get() = DrumGeometry(secondsPerTurn, circumferenceMm, widthMm,
            minOf(advanceMm, widthMm - 2 * DrumGeometry.MARGIN_MM), stepped = stepped)
}

enum class InputUnits { AUTOMATIC, COUNTS, PHYSICAL }

/** How samples become pen movement. Instrument values are kept apart from display gains. */
data class Calibration(
    val name: String = AUTOMATIC_NAME,
    val units: InputUnits = InputUnits.AUTOMATIC,
    val physicalName: String = "m/s",
    /** Counts per physical unit. */
    val sensitivity: Double = 3.9965e8,
    val factor: Double = 1.0,
    val zeroOffset: Double = 0.0,
    val mmPerCount: Double = 0.002,
    val mmPerUnit: Double = 8.0e5,
    // display only, not a calibration
    val stylusGain: Double = 1.0,
    val needleSensitivity: Double = 1.0,
) {
    /** Pen travel per count, or null when it is chosen from the data. */
    fun scale(): Double? = when (units) {
        InputUnits.AUTOMATIC -> null
        InputUnits.COUNTS -> mmPerCount
        InputUnits.PHYSICAL -> factor / sensitivity * mmPerUnit
    }

    companion object {
        const val AUTOMATIC_NAME = "Automatic"

        val BUILT_IN = listOf(
            Calibration(),
            Calibration("Default (raw counts)", InputUnits.COUNTS),
            Calibration("Ground velocity (RS1D V7+ nominal)", InputUnits.PHYSICAL),
        )

        /** Nominal Raspberry Shake sensitivities (±10 %): velocity, acceleration, pressure. */
        val MODELS: List<Pair<String, Triple<Double?, Double?, Double?>>> = listOf(
            "RS1D V7+" to Triple(3.9965e8, null, null),
            "RS1D V6" to Triple(3.81e8, null, null),
            "RS1D V4/V5" to Triple(4.69e8, null, null),
            "RS3D V5+" to Triple(3.60e8, null, null),
            "RS3D V3" to Triple(3.53e8, null, null),
            "RS4D V6+" to Triple(3.9965e8, 3.845e5, null),
            "RS4D V5" to Triple(3.36e8, 3.87e5, null),
            "RS4D V4" to Triple(4.05e8, 3.96e5, null),
            "RS&BOOM" to Triple(3.9965e8, null, 56000.0),
            "RBOOM" to Triple(null, null, 56000.0),
        )
    }
}

/** Counts to pen deflection, the same steps as the desktop program. */
object Deflection {
    const val MAX_PEN_SECONDS = 2.0

    /** The pen as a damped second order system, as a finite impulse response of unit gain. */
    fun penKernel(rate: Double, frequency: Double, damping: Double): DoubleArray {
        if (damping <= 0) return doubleArrayOf(1.0)
        var wn = 2 * PI * minOf(frequency, 0.45 * rate)
        wn = 2 * rate * tan(wn / (2 * rate))             // pre-warp for the bilinear transform
        val k = 2 * rate
        val a0 = k * k + 2 * damping * wn * k + wn * wn
        val a1 = (-2 * k * k + 2 * wn * wn) / a0
        val a2 = (k * k - 2 * damping * wn * k + wn * wn) / a0
        val b0 = wn * wn / a0
        val length = (minOf(MAX_PEN_SECONDS, 8.0 / (minOf(damping, 1.0) * wn) + 0.1) * rate).toInt() + 1
        val response = DoubleArray(length)
        for (n in 0 until length) {
            var y = when (n) { 0 -> b0; 1 -> 2 * b0; 2 -> b0; else -> 0.0 }
            if (n >= 1) y -= a1 * response[n - 1]
            if (n >= 2) y -= a2 * response[n - 2]
            response[n] = y
        }
        val sum = response.sum()
        for (n in 0 until length) response[n] /= sum
        return response
    }

    /** Subtracts the mean of the trailing [seconds] from each sample; gaps (NaN) do not count. */
    fun autoZero(values: FloatArray, rate: Double, seconds: Double) {
        val size = (seconds * rate).roundToInt()
        if (size <= 1) return
        val source = values.copyOf()
        var sum = 0.0
        var count = 0
        for (i in values.indices) {
            val x = source[i]
            if (!x.isNaN()) { sum += x; count++ }
            if (i >= size) {
                val old = source[i - size]
                if (!old.isNaN()) { sum -= old; count-- }
            }
            if (!x.isNaN()) values[i] = (x - sum / count).toFloat()
        }
    }

    /** Pen movement in millimetres for counts that already have their zero taken out. */
    fun toMillimetres(values: FloatArray, rate: Double, mmPerCount: Double, config: DrumConfig): FloatArray {
        val scaled = FloatArray(values.size) { (values[it] * mmPerCount).toFloat() }
        val kernel = penKernel(rate, config.penFrequency, config.damping)
        // with full travel no sample needs to go further than the paper is wide; the edges stop it
        val limit = if (config.fullTravel) config.widthMm else config.maxDeflectionMm
        val result = FloatArray(values.size) { Float.NaN }
        var first = 0                                    // start of the current run without gaps
        for (i in scaled.indices) {
            if (scaled[i].isNaN()) { first = i + 1; continue }
            var y = scaled[i].toDouble()
            if (kernel.size > 1) {
                y = 0.0
                for (k in kernel.indices) y += kernel[k] * scaled[maxOf(first, i - k)]
            }
            result[i] = (y + config.zeroAdjustMm).coerceIn(-limit, limit).toFloat()
        }
        return result
    }
}
