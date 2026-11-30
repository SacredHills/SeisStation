package net.seisstation.core

import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.roundToLong

/** Samples on an even time grid. Missing data are NaN and stay missing. */
class Window(val start: Double, val rate: Double, val data: FloatArray) {
    val end: Double get() = start + if (rate > 0) data.size / rate else 0.0
}

/**
 * Rolling buffer for one channel, holding the newest [seconds] of data.
 * Late packets are written into their place; anything older than the buffer is dropped.
 */
class SampleBuffer(private val seconds: Double) {
    private var ring = FloatArray(0)
    private var origin = 0.0          // time of grid index 0
    private var head = 0L             // one past the newest index
    private var tail = 0L             // oldest index holding data

    var rate = 0.0
        private set

    /** Counts changes, so a view can tell whether it has to redraw. */
    var version = 0L
        private set

    @Synchronized fun isEmpty() = head == tail

    @Synchronized fun startTime(): Double = origin + if (rate > 0) tail / rate else 0.0

    @Synchronized fun endTime(): Double = if (head == tail) 0.0 else origin + head / rate

    @Synchronized fun clear() {
        head = 0; tail = 0; rate = 0.0; ring = FloatArray(0); version++
    }

    @Synchronized fun add(start: Double, sampleRate: Double, samples: IntArray) {
        if (sampleRate <= 0 || samples.isEmpty() || !start.isFinite()) return
        if (rate <= 0 || abs(sampleRate - rate) > rate * 0.001) restart(start, sampleRate)
        var first = ((start - origin) * rate).roundToLong()
        if (first >= head + ring.size) {                // a jump longer than the buffer
            restart(start, sampleRate)
            first = 0
        }
        val newHead = maxOf(head, first + samples.size)
        val oldest = newHead - ring.size
        if (first + samples.size <= oldest) return
        if (head == tail) { head = first; tail = first }
        // blank whatever the new data skips over, so old values never show through
        var i = maxOf(head, newHead - ring.size)
        while (i < first) { ring[slot(i)] = Float.NaN; i++ }
        if (first < tail) {
            var j = maxOf(first + samples.size, oldest)
            while (j < tail) { ring[slot(j)] = Float.NaN; j++ }
            tail = maxOf(first, oldest)
        }
        for (k in samples.indices) {
            val index = first + k
            if (index >= oldest) ring[slot(index)] = samples[k].toFloat()
        }
        head = maxOf(newHead, head)
        tail = maxOf(tail, head - ring.size)
        version++
    }

    /** The data between two times, padded with NaN where there is none. */
    @Synchronized fun read(from: Double, to: Double): Window {
        if (rate <= 0 || to <= from) return Window(from, rate, FloatArray(0))
        val first = ceil((from - origin) * rate - 1e-6).toLong()
        val last = floor((to - origin) * rate - 1e-6).toLong() + 1
        val count = (last - first).coerceIn(0L, ring.size.toLong() * 2).toInt()
        val out = FloatArray(count) { Float.NaN }
        val a = maxOf(first, tail)
        val b = minOf(first + count, head)
        var i = a
        while (i < b) { out[(i - first).toInt()] = ring[slot(i)]; i++ }
        return Window(origin + first / rate, rate, out)
    }

    private fun restart(start: Double, sampleRate: Double) {
        val size = ceil(seconds * sampleRate).toInt().coerceIn(16, MAX_SAMPLES)
        if (ring.size != size) ring = FloatArray(size)
        rate = sampleRate; origin = start; head = 0; tail = 0
    }

    private fun slot(index: Long) = Math.floorMod(index, ring.size.toLong()).toInt()

    companion object {
        const val MAX_SAMPLES = 4_000_000      // 16 MB
    }
}
