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
    fun axialMm(t: Double): Double = MARGIN_MM + (row(t) + turn(t)) * advanceMm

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
    private var mmPerCount = 0f
    private var showHistory = false
    private var band = ""
    private var newestSeen = 0.0
    private var advanced = 0.0

    /** Starts again at the left edge; with [history] the sheet is filled with what is already held. */
    fun restart(history: Boolean = false) {
        anchored = false
        sheet = null
        showHistory = history
    }

    /** Paint everything on the sheet again, for example after the image was lost. */
    fun repaint() { sheet = null }

    fun update(buffer: SampleBuffer?, period: Double, gain: Float, low: Double, high: Double): TapeUpdate {
        val empty = buffer == null || buffer.isEmpty()
        val end = if (buffer == null || empty) null else buffer.endTime()
        val t = clock.now(end)
        if (period != geometry.period) {
            geometry = DrumGeometry(period)
            restart()
        }
        if ("$low $high" != band) {
            band = "$low $high"
            mmPerCount = 0f                                // the usual size of the trace changes
        }
        val key = "$gain $low $high"
        if (key != settings) { settings = key; sheet = null }
        if (end != null && end != newestSeen) {
            newestSeen = end
            advanced = monotonic()
        }
        // while a server is still sending history, wait for it before choosing where the sheet begins
        val catchingUp = !anchored && end != null && clock.wallTime() - end > 90 &&
            monotonic() - advanced < 5
        if (empty || end == null || catchingUp) {
            val rest = geometry.axialMm(t)
            return TapeUpdate(t, false, emptyList(), rest, rest, false)
        }
        val begin = buffer.startTime()
        if (!anchored) {
            // normally the pen starts at the left edge; "history" fills most of the sheet behind it
            val start = if (showHistory) maxOf(begin, t - geometry.sheetSeconds + 2 * geometry.period) else t
            geometry = geometry.anchoredAt(start)
            anchored = true
            sheet = null
        }
        if (mmPerCount == 0f) chooseScale(buffer, low, high)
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
        if (mmPerCount > 0 && last > painted) {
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
                    if (!previous.isNaN()) { lo = minOf(lo, previous); hi = maxOf(hi, previous) }
                    strokes.add(Stroke(Math.floorMod(c, columns.toLong()).toInt(), axial + lo, axial + hi))
                    previous = data.data[maxOf(0, stop - 1)]
                }
                c++
            }
            painted = last
        }
        if (mmPerCount > 0 && end - t > -0.5) {
            val now = deflection(buffer, t - 0.5, t + 1 / buffer.rate, gain, low, high)
            for (i in now.data.indices.reversed()) if (!now.data[i].isNaN()) { pen = now.data[i]; break }
        }
        val rest = geometry.axialMm(t)
        return TapeUpdate(t, clear, strokes, rest + (pen ?: 0f), rest, pen != null)
    }

    /** Sizes the trace from the station's own data, once, so the chart stays consistent. */
    private fun chooseScale(buffer: SampleBuffer, low: Double, high: Double) {
        val end = buffer.endTime()
        if (end - maxOf(buffer.startTime(), end - 600) < 5) return
        val from = maxOf(buffer.startTime(), end - 600)
        val data = counts(buffer, from, end, low, high)
        val typical = maxOf(amplitude(data.data, 0f, 0.9), 1f)
        mmPerCount = TYPICAL_MM / typical
    }

    /** Filtered or offset-free counts for a stretch of time, including the history needed. */
    private fun counts(buffer: SampleBuffer, from: Double, to: Double, low: Double, high: Double): Window {
        val filtering = high > low
        val warm = if (filtering) Bandpass.warmupSeconds(low) else ZERO_SECONDS
        val window = buffer.read(from - warm, to)
        val filtered = if (filtering) Bandpass.design(low, high, window.rate)?.apply(window.data) else null
        val values = filtered ?: window.data.copyOf()
        if (filtered == null) {
            // subtract the mean of the preceding seconds, so the pen stays on its line
            val size = (ZERO_SECONDS * window.rate).toInt().coerceAtLeast(1)
            var sum = 0.0
            var n = 0
            for (i in values.indices) {
                val raw = window.data[i]
                if (!raw.isNaN()) { sum += raw; n++ }
                if (i >= size) {
                    val old = window.data[i - size]
                    if (!old.isNaN()) { sum -= old; n-- }
                }
                if (!raw.isNaN()) values[i] = (raw - sum / n).toFloat()
            }
        }
        val skip = ((from - window.start) * window.rate + 0.5).toInt().coerceIn(0, values.size)
        return Window(window.start + skip / window.rate, window.rate, values.copyOfRange(skip, values.size))
    }

    private fun deflection(buffer: SampleBuffer, from: Double, to: Double, gain: Float, low: Double,
                           high: Double): Window {
        val data = counts(buffer, from, to, low, high)
        for (i in data.data.indices) {
            val v = data.data[i]
            if (!v.isNaN()) data.data[i] = (v * mmPerCount * gain).coerceIn(-LIMIT_MM, LIMIT_MM)
        }
        return data
    }

    private companion object {
        const val TYPICAL_MM = 0.8f       // where the usual background is drawn
        const val LIMIT_MM = 12f
        const val ZERO_SECONDS = 10.0
    }
}
