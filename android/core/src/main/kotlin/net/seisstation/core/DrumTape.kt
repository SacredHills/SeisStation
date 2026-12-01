package net.seisstation.core

import kotlin.math.floor

/**
 * Time to paper for the 3D drum, as in the desktop program. The paper wraps a drum that turns once
 * every [period] seconds while the pen moves along the axis (a helical chart).
 */
data class DrumGeometry(
    val period: Double = 60.0,
    val circumferenceMm: Double = 600.0,
    val widthMm: Double = 300.0,
    val advanceMm: Double = 10.0,
    val firstRevolution: Long = 0,
    val stepped: Boolean = false,
) {
    val radiusMm: Double get() = circumferenceMm / (2 * Math.PI)
    val rows: Int get() = maxOf(1, ((widthMm - 2 * MARGIN_MM) / advanceMm + 1e-9).toInt())
    val sheetSeconds: Double get() = rows * period

    fun revolution(t: Double): Long = floor(t / period + 1e-9).toLong()

    /** Fraction of the way round the drum, 0 to 1. */
    fun turn(t: Double): Double = (t / period - revolution(t)).coerceIn(0.0, 1.0)

    fun anchoredAt(t: Double) = copy(firstRevolution = revolution(t))

    fun sheet(t: Double): Long = Math.floorDiv(revolution(t) - firstRevolution, rows.toLong())

    fun sheetStart(sheet: Long): Double = (firstRevolution + sheet * rows) * period

    fun row(t: Double): Int = Math.floorMod(revolution(t) - firstRevolution, rows.toLong()).toInt()

    /** Where the pen rests along the axis. */
    fun axialMm(t: Double): Double = MARGIN_MM + (row(t) + if (stepped) 0.5 else turn(t)) * advanceMm

    companion object {
        const val MARGIN_MM = 12.0
    }
}

/** A vertical stroke on the paper image: column [x] (around the drum) from [low] to [high] (along the axis, mm). */
class Stroke(val x: Int, val low: Float, val high: Float)

/**
 * The live drum clock. Rotation follows elapsed time. The pen can only write where there are data,
 * so the drum runs behind the newest sample by as much as the arrivals need.
 */
class DrumClock(
    private val wall: () -> Double = { System.currentTimeMillis() / 1000.0 },
    private val monotonic: () -> Double = { System.nanoTime() / 1e9 },
    var stall: Double = 20.0,
) {
    fun wallTime(): Double = wall()

    private var time: Double? = null
    private var mono = 0.0
    private var lag: Double? = null
    private var end: Double? = null
    private var arrived: Double? = null
    private val needs = ArrayDeque<Pair<Double, Double>>()

    fun now(dataEnd: Double?): Double {
        val m = monotonic()
        val step = if (time != null) m - mono else 0.0
        mono = m
        val previousEnd = end
        if (dataEnd != null && (previousEnd == null || kotlin.math.abs(dataEnd - previousEnd) > 1e-6)) {
            arrival(m, dataEnd)
        }
        val a = arrived
        val t = if (a != null && m - a < stall) {
            follow(m, step, end!!)
        } else {                                  // no data: keep turning from where it is
            lag = null
            time?.plus(step) ?: wall()
        }
        time = t
        return t
    }

    private fun arrival(m: Double, dataEnd: Double) {
        val previous = end
        val since = arrived
        end = dataEnd
        if (previous == null) {
            // data already held count only if they are current
            arrived = if (kotlin.math.abs(wall() - dataEnd) < 60) m else null
            return
        }
        arrived = m
        // a large step is history arriving at once, not an ordinary packet
        if (dataEnd < previous || dataEnd - previous > 90 || since == null || m - since >= stall) {
            lag = null                            // a new stream or the end of an outage
            needs.clear()
        } else {
            needs.addLast(m to m - previous)      // the older data had to last until now
        }
    }

    private fun follow(m: Double, step: Double, dataEnd: Double): Double {
        while (needs.isNotEmpty() && m - needs.first().first > 60) needs.removeFirst()
        var wanted = m - dataEnd
        for (n in needs) wanted = maxOf(wanted, n.second)
        wanted += 0.4
        val current = lag
        if (current == null || kotlin.math.abs(wanted - current) > 30) {
            lag = wanted
            return m - wanted
        }
        val change = wanted - current
        val next = current + if (change > 0) minOf(change, 0.5 * step) else maxOf(change, -0.15 * step)
        val t = maxOf(time!!, minOf(m - next, dataEnd))      // never backwards, never past the data
        lag = m - t
        return t
    }
}

/** What to show after [DrumTape.update]. */
class TapeUpdate(
    val time: Double,
    val newSheet: Boolean,          // the paper has to be cleared before drawing the strokes
    val strokes: List<Stroke>,
    val penMm: Double,              // pen position along the axis, with deflection
    val restMm: Double,             // pen position without deflection
    val writing: Boolean,
)

/** Keeps the paper in step with a channel's data, one image column at a time. */
class DrumTape(
    val columns: Int,
    private val clock: DrumClock = DrumClock(),
    private val monotonic: () -> Double = { System.nanoTime() / 1e9 },
) {
    var geometry = DrumGeometry()
        private set
    private var anchored = false
    private var sheet: Long? = null
    private var painted = 0L
    private var oldest = Double.MAX_VALUE
    private var settings = ""
    private var mmPerCount = 0.0
    private var showHistory = false
    private var band = ""
    private var newestSeen = 0.0
    private var advanced = 0.0

    private var config = DrumConfig()
    private var calibration = Calibration()
    private var offset = 0.0

    /** Starts again at the left edge; with [history] the sheet is filled with what is already held. */
    fun restart(history: Boolean = false) {
        anchored = false
        sheet = null
        showHistory = history
        mmPerCount = 0.0
    }

    /** Paint everything on the sheet again, for example after the image was lost. */
    fun repaint() { sheet = null }

    /** Takes new settings; a different layout starts a new sheet. */
    private fun configure(wanted: DrumConfig, how: Calibration, gain: Float, low: Double, high: Double) {
        val new = wanted.geometry
        if (geometry.copy(firstRevolution = 0) != new || config.leftEdge != wanted.leftEdge) {
            geometry = new
            anchored = false
            sheet = null
        }
        // the usual size of the trace depends on what is taken out of the signal
        val input = "$low $high ${wanted.autoZeroSeconds} ${how.units}"
        if (input != band) {
            band = input
            mmPerCount = 0.0
        }
        val look = "$wanted $how $gain"
        if (look != settings) {
            settings = look
            sheet = null
        }
        config = wanted
        calibration = how
    }

    fun update(buffer: SampleBuffer?, period: Double, gain: Float, low: Double, high: Double) =
        update(buffer, DrumConfig(secondsPerTurn = period), Calibration(), gain, low, high)

    /**
     * Brings the paper up to date. [gain] only enlarges the drawing; a [high] above [low] band-pass
     * filters it.
     */
    fun update(buffer: SampleBuffer?, wanted: DrumConfig, how: Calibration, gain: Float, low: Double,
               high: Double): TapeUpdate {
        configure(wanted, how, gain, low, high)
        val empty = buffer == null || buffer.isEmpty()
        val end = if (buffer == null || empty) null else buffer.endTime()
        val t = clock.now(end)
        if (end != null && end != newestSeen) {
            newestSeen = end
            advanced = monotonic()
        }
        // while a server is still sending history, wait for it before choosing where the sheet begins
        val catchingUp = config.leftEdge && !anchored && end != null && clock.wallTime() - end > 90 &&
            monotonic() - advanced < 5
        if (empty || end == null || catchingUp) {
            val rest = geometry.axialMm(t) + config.zeroAdjustMm
            return TapeUpdate(t, false, emptyList(), rest, rest, false)
        }
        buffer!!
        val begin = buffer.startTime()
        if (!anchored) {
            // normally the pen starts at the left edge; "history" fills most of the sheet behind it
            if (config.leftEdge) {
                val start = if (showHistory) maxOf(begin, t - geometry.sheetSeconds + 2 * geometry.period) else t
                geometry = geometry.anchoredAt(start)
            }
            anchored = true
            sheet = null
        }
        if (mmPerCount == 0.0) chooseScale(buffer, low, high)
        val column = geometry.period / columns
        val current = geometry.sheet(t)
        val first = floor(geometry.sheetStart(current) / column + 0.5).toLong()
        val last = floor(minOf(t, end) / column + 1e-6).toLong()
        // older data arriving late fill in the part of the sheet already passed
        val earlier = begin < oldest - 1 && painted > first
        oldest = begin
        val clear = sheet != current || last < painted - 2 || earlier
        if (clear) { sheet = current; painted = first }
        val strokes = ArrayList<Stroke>()
        var pen: Float? = null
        if (mmPerCount != 0.0 && last > painted) {
            val from = maxOf(painted * column, begin - column)
            val data = deflection(buffer, from, last * column + column, gain, low, high)
            var previous = Float.NaN
            var c = maxOf(painted, floor(from / column).toLong())
            var i = ((c * column - data.start) * data.rate).toInt().coerceAtLeast(0)
            if (i > 0 && i <= data.data.size) previous = data.data[i - 1]
            while (c < last) {
                val stop = minOf(data.data.size, ((((c + 1) * column) - data.start) * data.rate + 1e-3).toInt())
                var lo = Float.NaN
                var hi = Float.NaN
                while (i < stop) {
                    val v = data.data[i++]
                    if (v.isNaN()) { previous = Float.NaN; continue }
                    if (lo.isNaN() || v < lo) lo = v
                    if (hi.isNaN() || v > hi) hi = v
                }
                // fewer samples than columns: hold the line from the sample before
                if (lo.isNaN() && !previous.isNaN() && data.rate * column < 1) { lo = previous; hi = previous }
                if (!lo.isNaN()) {
                    val middle = (c + 0.5) * column
                    val axial = geometry.axialMm(middle).toFloat()
                    // a new row does not join the one before
                    if (!previous.isNaN() && geometry.row(middle) == geometry.row(middle - column)) {
                        lo = minOf(lo, previous); hi = maxOf(hi, previous)
                    }
                    strokes.add(Stroke(Math.floorMod(c, columns.toLong()).toInt(), axial + lo, axial + hi))
                    previous = data.data[maxOf(0, stop - 1)]
                }
                c++
            }
            painted = last
        }
        if (mmPerCount != 0.0 && end - t > -0.5) {
            val now = deflection(buffer, t - 0.5, t + 1 / buffer.rate, gain, low, high)
            for (i in now.data.indices.reversed()) if (!now.data[i].isNaN()) { pen = now.data[i]; break }
        }
        val rest = geometry.axialMm(t)
        val still = rest + config.zeroAdjustMm
        // the pen cannot leave the paper
        val tip = (if (pen != null) rest + pen else still).coerceIn(0.0, config.widthMm)
        return TapeUpdate(t, clear, strokes, tip, still, pen != null)
    }

    /**
     * The calibration describes your own instrument. The automatic size is taken from the data, once,
     * so that the chart stays consistent.
     */
    private fun chooseScale(buffer: SampleBuffer, low: Double, high: Double) {
        val fixed = calibration.scale()
        if (fixed != null) {
            mmPerCount = fixed
            offset = calibration.zeroOffset
            return
        }
        val end = buffer.endTime()
        if (end - maxOf(buffer.startTime(), end - 600) < 5) return
        val from = maxOf(buffer.startTime(), end - 600)
        offset = 0.0
        if (high <= low) {
            // the middle value, so that data without auto-zero still sit on the line
            val raw = buffer.read(from, end).data.filter { !it.isNaN() }.sorted()
            if (raw.isEmpty()) return
            offset = raw[raw.size / 2].toDouble()
        }
        val data = counts(buffer, from, end, low, high)
        val typical = maxOf(amplitude(data.data, 0f, 0.9), 1f)
        mmPerCount = TYPICAL_MM / typical
    }

    private fun history() = config.autoZeroSeconds + if (config.damping > 0) Deflection.MAX_PEN_SECONDS else 0.0

    /** Filtered counts with their zero taken out, starting early enough for the pen. */
    private fun counts(buffer: SampleBuffer, from: Double, to: Double, low: Double, high: Double): Window {
        val filtering = high > low
        val warm = (if (filtering) Bandpass.warmupSeconds(low) else 0.0) + history()
        val window = buffer.read(from - warm, to)
        val values = FloatArray(window.data.size) { (window.data[it] - offset).toFloat() }
        val filtered = if (filtering) Bandpass.design(low, high, window.rate)?.apply(values) else null
        val result = filtered ?: values
        Deflection.autoZero(result, window.rate, config.autoZeroSeconds)
        return Window(window.start, window.rate, result)
    }

    private fun deflection(buffer: SampleBuffer, from: Double, to: Double, gain: Float, low: Double,
                           high: Double): Window {
        val data = counts(buffer, from, to, low, high)
        val scale = mmPerCount * gain * calibration.stylusGain * calibration.needleSensitivity
        val mm = Deflection.toMillimetres(data.data, data.rate, scale, config)
        val skip = ((from - data.start) * data.rate + 0.5).toInt().coerceIn(0, mm.size)
        return Window(data.start + skip / data.rate, data.rate, mm.copyOfRange(skip, mm.size))
    }

    private companion object {
        const val TYPICAL_MM = 0.8       // where the usual background is drawn
    }
}
