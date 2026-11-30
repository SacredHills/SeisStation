package net.seisstation.core

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.log10
import kotlin.math.sin
import kotlin.math.sqrt

private data class C(val re: Double, val im: Double) {
    operator fun plus(o: C) = C(re + o.re, im + o.im)
    operator fun minus(o: C) = C(re - o.re, im - o.im)
    operator fun times(o: C) = C(re * o.re - im * o.im, re * o.im + im * o.re)
    operator fun times(s: Double) = C(re * s, im * s)
    operator fun div(o: C): C {
        val d = o.re * o.re + o.im * o.im
        return C((re * o.re + im * o.im) / d, (im * o.re - re * o.im) / d)
    }
    fun abs() = hypot(re, im)
    fun root(): C {
        val m = abs()
        val r = sqrt((m + re) / 2)
        val i = sqrt((m - re) / 2)
        return C(r, if (im < 0) -i else i)
    }
}

/**
 * Causal Butterworth band-pass (4th order, as second order sections), matching the desktop program.
 * Gaps (NaN) are kept and restart the filter.
 */
class Bandpass private constructor(private val sections: Array<DoubleArray>) {
    /** Filters a whole stretch of data at once. */
    fun apply(input: FloatArray): FloatArray {
        val stream = Stream()
        return FloatArray(input.size) { n ->
            val value = input[n]
            if (value.isNaN()) { stream.reset(); Float.NaN } else stream.next(value.toDouble()).toFloat()
        }
    }

    fun stream() = Stream()

    /** Carries the filter state from one piece of a continuous signal to the next. */
    inner class Stream {
        private val z1 = DoubleArray(sections.size)
        private val z2 = DoubleArray(sections.size)
        private var running = false

        fun reset() { running = false }

        fun next(value: Double): Double {
            if (!running) {
                // start in steady state at the first value to limit the transient
                z1.fill(0.0); z2.fill(0.0)
                z1[0] = -sections[0][0] * value
                z2[0] = sections[0][2] * value
                running = true
            }
            var x = value
            for (s in sections.indices) {
                val c = sections[s]
                val y = c[0] * x + z1[s]
                z1[s] = c[1] * x - c[3] * y + z2[s]
                z2[s] = c[2] * x - c[4] * y
                x = y
            }
            return x
        }
    }

    companion object {
        private const val ORDER = 4

        /** Null when the corners do not fit the sample rate. */
        fun design(low: Double, high: Double, rate: Double): Bandpass? {
            val upper = minOf(high, 0.95 * rate / 2)
            val lower = maxOf(low, 1e-3)
            if (rate <= 0 || lower >= upper) return null
            val k = 2 * rate
            val wl = k * kotlin.math.tan(PI * lower / rate)
            val wh = k * kotlin.math.tan(PI * upper / rate)
            val bw = wh - wl
            val w0sq = wl * wh
            val poles = ArrayList<C>()
            for (i in 0 until ORDER) {
                val angle = PI * (2 * i + ORDER + 1) / (2.0 * ORDER)
                val half = C(cos(angle), sin(angle)) * (bw / 2)
                val root = (half * half - C(w0sq, 0.0)).root()
                for (s in listOf(half + root, half - root)) {
                    val z = (C(k, 0.0) + s) / (C(k, 0.0) - s)
                    if (z.im > 0) poles.add(z)          // its conjugate completes the section
                }
            }
            check(poles.size == ORDER) { "filter design failed" }
            poles.sortBy { it.abs() }
            val centre = 2 * atan(sqrt(w0sq) / k)
            val e1 = C(cos(centre), -sin(centre))
            val e2 = e1 * e1
            val sections = Array(ORDER) { i ->
                val p = poles[i]
                val a1 = -2 * p.re
                val a2 = p.re * p.re + p.im * p.im
                val num = C(1.0, 0.0) - e2
                val den = C(1.0, 0.0) + e1 * a1 + e2 * a2
                val g = 1.0 / (num / den).abs()
                doubleArrayOf(g, 0.0, -g, a1, a2)
            }
            return Bandpass(sections)
        }

        /** Earlier data to run through the filter so its start-up has died away. */
        fun warmupSeconds(low: Double) = (8.0 / maxOf(low, 1e-3)).coerceIn(10.0, 120.0)
    }
}

/** In-place radix-2 FFT. The size must be a power of two. */
fun fft(re: DoubleArray, im: DoubleArray) {
    val n = re.size
    require(n > 0 && n and (n - 1) == 0 && im.size == n)
    var j = 0
    for (i in 1 until n) {
        var bit = n shr 1
        while (j and bit != 0) { j = j xor bit; bit = bit shr 1 }
        j = j or bit
        if (i < j) {
            re[i] = re[j].also { re[j] = re[i] }
            im[i] = im[j].also { im[j] = im[i] }
        }
    }
    var len = 2
    while (len <= n) {
        val step = -2 * PI / len
        for (k in 0 until len / 2) {
            val wr = cos(step * k)
            val wi = sin(step * k)
            var a = k
            while (a < n) {
                val b = a + len / 2
                val tr = re[b] * wr - im[b] * wi
                val ti = re[b] * wi + im[b] * wr
                re[b] = re[a] - tr; im[b] = im[a] - ti
                re[a] += tr; im[a] += ti
                a += len
            }
        }
        len = len shl 1
    }
}

/** [db] holds [columns] x [bins] power spectral density values in dB; NaN where data are missing. */
class Spectrogram(val columns: Int, val bins: Int, val maxFrequency: Double, val db: FloatArray) {
    fun at(column: Int, bin: Int) = db[column * bins + bin]

    companion object {
        /** Columns are evenly spaced over the window, each from [size] samples around its centre. */
        fun compute(window: Window, columns: Int, size: Int = 256): Spectrogram? {
            if (columns < 1 || window.rate <= 0 || window.data.size < size) return null
            val bins = size / 2 + 1
            val db = FloatArray(columns * bins) { Float.NaN }
            val taper = DoubleArray(size) { 0.5 - 0.5 * cos(2 * PI * it / size) }
            val norm = window.rate * taper.sumOf { it * it }
            val re = DoubleArray(size)
            val im = DoubleArray(size)
            val perColumn = window.data.size.toDouble() / columns
            for (c in 0 until columns) {
                val start = ((c + 0.5) * perColumn).toInt() - size / 2
                if (start < 0 || start + size > window.data.size) continue
                var sum = 0.0
                var gap = false
                for (i in 0 until size) {
                    val v = window.data[start + i]
                    if (v.isNaN()) { gap = true; break }
                    sum += v
                }
                if (gap) continue
                val mean = sum / size
                for (i in 0 until size) { re[i] = (window.data[start + i] - mean) * taper[i]; im[i] = 0.0 }
                fft(re, im)
                for (b in 0 until bins) {
                    var power = (re[b] * re[b] + im[b] * im[b]) / norm
                    if (b != 0 && b != size / 2) power *= 2
                    db[c * bins + b] = (10 * log10(power + 1e-30)).toFloat()
                }
            }
            return Spectrogram(columns, bins, window.rate / 2, db)
        }
    }
}

/** Lowest and highest value in each of [columns] slices; NaN for slices without data. */
class Envelope(val low: FloatArray, val high: FloatArray) {
    companion object {
        fun of(data: FloatArray, from: Int, to: Int, columns: Int, offset: Float = 0f): Envelope {
            val low = FloatArray(columns) { Float.NaN }
            val high = FloatArray(columns) { Float.NaN }
            val span = (to - from).toDouble()
            if (span <= 0 || columns <= 0) return Envelope(low, high)
            for (i in maxOf(from, 0) until minOf(to, data.size)) {
                val v = data[i] - offset
                if (v.isNaN()) continue
                val c = (((i - from) / span) * columns).toInt().coerceIn(0, columns - 1)
                if (low[c].isNaN() || v < low[c]) low[c] = v
                if (high[c].isNaN() || v > high[c]) high[c] = v
            }
            return Envelope(low, high)
        }
    }
}

fun mean(data: FloatArray, from: Int = 0, to: Int = data.size): Float {
    var sum = 0.0
    var n = 0
    for (i in maxOf(from, 0) until minOf(to, data.size)) {
        val v = data[i]
        if (!v.isNaN()) { sum += v; n++ }
    }
    return if (n == 0) 0f else (sum / n).toFloat()
}

/** A robust size of the signal: the given quantile of the distance from zero (sampled for speed). */
fun amplitude(data: FloatArray, offset: Float = 0f, quantile: Double = 0.995): Float {
    val step = maxOf(1, data.size / 20000)
    val values = FloatArray(data.size / step + 1)
    var n = 0
    var i = 0
    while (i < data.size) {
        val v = data[i]
        if (!v.isNaN()) values[n++] = abs(v - offset)
        i += step
    }
    if (n == 0) return 0f
    values.sort(0, n)
    return values[((n - 1) * quantile).toInt()]
}
