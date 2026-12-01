package net.seisstation.core

import kotlin.math.abs
import kotlin.math.ceil

/**
 * One continuous run of evenly spaced samples of one channel. Gaps are several segments; they are never
 * joined or filled. [data] holds the values as received (raw counts, unless read from a file of decimals).
 */
class Segment(
    /** "AM.R0000.00.EHZ" */
    val nslc: String,
    /** UTC seconds of the first sample. */
    val start: Double,
    val rate: Double,
    val data: DoubleArray,
    /** Every value is a whole number that fits 32 bits. */
    val integer: Boolean = true,
) {
    init { require(rate > 0) { "sample rate must be positive" } }

    val size: Int get() = data.size

    /** Where the next sample would be. */
    val end: Double get() = start + size / rate
    val channel: String get() = nslc.substringAfterLast('.')
    val simulated: Boolean get() = nslc.startsWith("XX.SIMUL")

    fun slice(from: Int, to: Int): Segment {
        val a = from.coerceIn(0, size)
        val b = to.coerceIn(a, size)
        if (a == 0 && b == size) return this
        return Segment(nslc, start + a / rate, rate, data.copyOfRange(a, b), integer)
    }

    /** The samples with from <= time < to. */
    fun between(from: Double, to: Double): Segment {
        // tolerant of the rounding of large times and of infinities
        fun index(t: Double) = ceil(((t - start) * rate).coerceIn(-1.0, size + 1.0) - 1e-3).toInt()
        val a = maxOf(0, index(from))
        return slice(a, maxOf(a, index(to)))
    }

    fun isFollowedBy(other: Segment) = other.nslc == nslc && abs(other.rate - rate) < 1e-6 &&
        abs(other.start - end) <= 0.5 / rate && other.integer == integer

    companion object {
        fun of(nslc: String, start: Double, rate: Double, samples: IntArray) =
            Segment(nslc, start, rate, DoubleArray(samples.size) { samples[it].toDouble() })

        /** Joins exactly contiguous segments of each channel; gaps remain gaps. */
        fun merge(segments: List<Segment>): List<Segment> {
            val sorted = segments.filter { it.size > 0 }.sortedWith(compareBy<Segment> { it.nslc }.thenBy { it.start })
            val out = ArrayList<Segment>()
            var i = 0
            while (i < sorted.size) {
                var j = i
                var length = sorted[i].size
                while (j + 1 < sorted.size && sorted[j].isFollowedBy(sorted[j + 1])) length += sorted[++j].size
                if (j == i) out.add(sorted[i]) else {
                    val data = DoubleArray(length)
                    var at = 0
                    for (k in i..j) { sorted[k].data.copyInto(data, at); at += sorted[k].size }
                    out.add(Segment(sorted[i].nslc, sorted[i].start, sorted[i].rate, data, sorted[i].integer))
                }
                i = j + 1
            }
            return out
        }
    }
}
