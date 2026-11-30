package net.seisstation.core

import kotlin.math.floor

/** One line of the drum chart. [envelope] covers the whole row from left to right. */
class DrumRow(val start: Double, val envelope: Envelope)

class DrumPage(
    val rows: List<DrumRow>,          // oldest first
    val rowSeconds: Int,
    val fullScale: Float,             // counts that reach one row height from the centre line
    val newest: Double,               // time of the latest sample, 0 without data
)

object Drum {
    /** Rows begin on whole multiples of their length, counted in local time. */
    fun rowStart(time: Double, rowSeconds: Int, utcOffsetSeconds: Int = 0): Double =
        floor((time + utcOffsetSeconds) / rowSeconds) * rowSeconds - utcOffsetSeconds

    /**
     * The chart ending with the row that holds the newest sample, so it never draws beyond the data.
     * [filter] may be null. [gain] above 1 makes the trace taller.
     */
    fun page(
        buffer: SampleBuffer, rows: Int, rowSeconds: Int, columns: Int, gain: Float = 1f,
        low: Double = 0.0, high: Double = 0.0, utcOffsetSeconds: Int = 0,
    ): DrumPage {
        if (buffer.isEmpty() || rows < 1 || columns < 1) return DrumPage(emptyList(), rowSeconds, 1f, 0.0)
        val newest = buffer.endTime()
        val last = rowStart(newest - 1e-3, rowSeconds, utcOffsetSeconds)
        val first = last - (rows - 1) * rowSeconds.toDouble()
        val oldest = buffer.startTime()
        val filter = if (high > low) Bandpass.design(low, high, buffer.rate) else null
        val warm = if (filter != null) Bandpass.warmupSeconds(low) else 0.0
        val pieces = ArrayList<Triple<Double, FloatArray, Float>>()
        val sizes = ArrayList<Float>()
        for (r in 0 until rows) {
            val start = first + r * rowSeconds
            if (start + rowSeconds <= oldest || start >= newest) continue
            val window = buffer.read(start - warm, start + rowSeconds)
            var data = window.data
            if (filter != null) data = filter.apply(data)
            val skip = ((start - window.start) * window.rate + 0.5).toInt().coerceIn(0, data.size)
            val row = data.copyOfRange(skip, data.size)
            val offset = mean(row)
            pieces.add(Triple(start, row, offset))
            val size = amplitude(row, offset, 0.99)
            if (size > 0) sizes.add(size)
        }
        // one scale for the whole page, set by a typical row so that a quake stands out
        sizes.sort()
        val typical = if (sizes.isEmpty()) 1f else sizes[sizes.size / 2]
        val fullScale = maxOf(typical * 4f / gain, 1e-6f)
        val result = pieces.map { (start, row, offset) ->
            val total = (rowSeconds * buffer.rate + 0.5).toInt()
            DrumRow(start, Envelope.of(row, 0, total, columns, offset))
        }
        return DrumPage(result, rowSeconds, fullScale, newest)
    }
}
