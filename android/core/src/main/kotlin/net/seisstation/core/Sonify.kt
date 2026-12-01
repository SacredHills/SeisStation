package net.seisstation.core

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.math.sqrt

data class AudioSettings(
    /** Time compression: the data are played this many times faster. */
    val speed: Double = 100.0,
    val pitch: Double = 1.0,
    val gain: Double = 1.0,
    val loop: Boolean = false,
    val sampleRate: Int = 44100,
    /** Playing fewer samples a second than the output rate slows and lowers the sound; 0 for normal. */
    val playbackRate: Int = 0,
) {
    val slow: Double get() = if (playbackRate <= 0) 1.0 else maxOf(1.0, sampleRate.toDouble() / playbackRate)
}

/**
 * Ground motion played faster so that it becomes audible, processed as the desktop program does
 * (app/audio/sonification.py). This is NOT a microphone recording of an earthquake. The result is
 * normalised to its peak, multiplied by the gain and clipped.
 */
object Sonifier {
    const val MAX_OUTPUT_SECONDS = 1200
    private const val MAX_INPUT = 20_000_000

    /** One channel on a continuous time axis; gaps become silence. */
    fun assemble(segments: List<Segment>): Pair<DoubleArray, Double> {
        val sorted = segments.sortedBy { it.start }
        require(sorted.isNotEmpty()) { "no data to play" }
        require(sorted.map { it.nslc }.distinct().size == 1) { "choose a single channel" }
        val rate = sorted[0].rate
        require(sorted.all { abs(it.rate - rate) <= 1e-6 }) { "sample rate changes within the selection" }
        val start = sorted[0].start
        val total = Math.rint((sorted.maxOf { it.end } - start) * rate)
        require(total <= MAX_INPUT) { "selection too long for audio playback" }
        val out = DoubleArray(total.toInt())
        for (s in sorted) {
            val mean = s.data.average()
            val values = DoubleArray(s.size) { s.data[it] - mean }
            val ramp = minOf(values.size / 2, (rate * 0.1).toInt())
            for (i in 0 until ramp) {
                val gain = if (ramp == 1) 0.0 else i.toDouble() / (ramp - 1)
                values[i] *= gain
                values[values.size - 1 - i] *= gain
            }
            val at = Math.rint((s.start - start) * rate).toInt()
            val n = minOf(values.size, out.size - at)
            if (n > 0) values.copyInto(out, at, 0, n)
        }
        return out to rate
    }

    fun sonify(segments: List<Segment>, settings: AudioSettings): FloatArray {
        var (data, rate) = assemble(segments)
        require(data.size / rate / settings.speed * settings.slow <= MAX_OUTPUT_SECONDS) {
            "audio would exceed 20 minutes; increase time compression or the playback rate"
        }
        require(data.size >= 4) { "selection too short" }
        if (data.size > 30) data = highpass(data, minOf(0.1, rate / 10), rate)
        // stretched here, so the sound output always receives its normal rate
        var audio = resample(data, settings.sampleRate * settings.slow / (rate * settings.speed))
        if (abs(settings.pitch - 1.0) > 1e-3) {
            val length = audio.size
            val shifted = resample(vocoder(audio, settings.pitch), 1.0 / settings.pitch)
            audio = shifted.copyOf(length)
        }
        var peak = 0f
        for (v in audio) peak = maxOf(peak, abs(v))
        val scale = if (peak > 0) 0.9 / peak else 1.0
        for (i in audio.indices) audio[i] = (audio[i] * scale * settings.gain).toFloat().coerceIn(-1f, 1f)
        return audio
    }

    /** Second order Butterworth high pass run forwards and backwards, like SciPy's sosfiltfilt. */
    fun highpass(x: DoubleArray, corner: Double, rate: Double): DoubleArray {
        val k = kotlin.math.tan(PI * corner / rate)
        val a0 = 1 + sqrt(2.0) * k + k * k
        val b0 = 1 / a0
        val b1 = -2 / a0
        val b2 = 1 / a0
        val a1 = 2 * (k * k - 1) / a0
        val a2 = (1 - sqrt(2.0) * k + k * k) / a0
        val pad = 9
        require(x.size > pad) { "selection too short" }
        val n = x.size + 2 * pad
        val y = DoubleArray(n)
        for (i in 0 until pad) {
            y[i] = 2 * x[0] - x[pad - i]
            y[n - 1 - i] = 2 * x[x.size - 1] - x[x.size - 1 - (pad - i)]
        }
        x.copyInto(y, pad)
        // the state of a filter that has seen a constant input for ever
        val steady = (b0 + b1 + b2) / (1 + a1 + a2)
        val s1 = steady - b0
        val s2 = b2 - a2 * steady
        fun run(indices: IntProgression) {
            val first = y[indices.first]
            var z1 = s1 * first
            var z2 = s2 * first
            for (i in indices) {
                val input = y[i]
                val output = b0 * input + z1
                z1 = b1 * input - a1 * output + z2
                z2 = b2 * input - a2 * output
                y[i] = output
            }
        }
        run(0 until n)
        run(n - 1 downTo 0)
        return y.copyOfRange(pad, pad + x.size)
    }

    /** The closest fraction with a denominator no larger than [largest], as Python's limit_denominator. */
    fun fraction(value: Double, largest: Long = 2000): Pair<Long, Long> {
        val exact = java.math.BigDecimal(value)
        var n = exact.unscaledValue()
        var d = java.math.BigInteger.TEN.pow(maxOf(0, exact.scale()))
        if (exact.scale() < 0) n *= java.math.BigInteger.TEN.pow(-exact.scale())
        val common = n.gcd(d)
        if (common.signum() != 0) { n /= common; d /= common }
        val limit = largest.toBigInteger()
        if (d <= limit) return n.toLong() to d.toLong()
        val zero = java.math.BigInteger.ZERO
        val one = java.math.BigInteger.ONE
        var p0 = zero; var q0 = one; var p1 = one; var q1 = zero
        var num = n
        var den = d
        while (true) {
            val a = num / den
            val q2 = q0 + a * q1
            if (q2 > limit) break
            val p2 = p0 + a * p1
            p0 = p1; q0 = q1; p1 = p2; q1 = q2
            val rest = num - a * den
            num = den; den = rest
        }
        val k = (limit - q0) / q1
        val two = 2.toBigInteger()
        return if (two * den * (q0 + k * q1) <= d) p1.toLong() to q1.toLong()
        else (p0 + k * p1).toLong() to (q0 + k * q1).toLong()
    }

    private fun bessel(x: Double): Double {
        var sum = 1.0
        var term = 1.0
        var k = 1
        while (term > sum * 1e-17) {
            term *= (x / (2 * k)) * (x / (2 * k))
            sum += term
            k++
        }
        return sum
    }

    /** Band limited resampling by output rate / input rate, like SciPy's resample_poly. */
    fun resample(x: DoubleArray, ratio: Double): FloatArray {
        var (up, down) = fraction(ratio)
        require(up > 0) { "ratio too small" }
        if (up == down) return FloatArray(x.size) { x[it].toFloat() }
        val largest = maxOf(up, down).toInt()
        val half = 10 * largest
        val cutoff = 1.0 / largest
        val filter = DoubleArray(2 * half + 1)
        val norm = bessel(5.0)
        var total = 0.0
        for (i in filter.indices) {
            val m = (i - half).toDouble()
            val sinc = if (m == 0.0) cutoff else sin(PI * cutoff * m) / (PI * m)
            val r = m / half
            filter[i] = sinc * bessel(5.0 * sqrt(maxOf(0.0, 1 - r * r))) / norm
            total += filter[i]
        }
        for (i in filter.indices) filter[i] *= up / total
        val length = (x.size * up + down - 1) / down
        require(length <= Int.MAX_VALUE / 4) { "audio too long" }
        return FloatArray(length.toInt()) { m ->
            val centre = m * down + half
            var first = Math.floorDiv(centre - 2 * half + up - 1, up)
            if (first < 0) first = 0
            val last = minOf(x.size - 1L, Math.floorDiv(centre, up))
            var sum = 0.0
            var k = first
            while (k <= last) {
                sum += x[k.toInt()] * filter[(centre - k * up).toInt()]
                k++
            }
            sum.toFloat()
        }
    }

    /** Stretches in time by [stretch] (above 1 is longer) keeping the frequencies: a phase vocoder. */
    private fun vocoder(input: FloatArray, stretch: Double, n: Int = 2048): DoubleArray {
        val hop = n / 4
        val x = if (input.size < n) input.copyOf(n) else input
        val frames = (x.size - n) / hop + 1
        val step = 1.0 / stretch
        val count = kotlin.math.ceil((frames - 1) / step).toInt()
        if (count <= 0) return DoubleArray(x.size) { x[it].toDouble() }
        val window = DoubleArray(n) { 0.5 - 0.5 * cos(2 * PI * it / (n - 1)) }
        val bins = n / 2 + 1

        class Frame(val magnitude: DoubleArray, val phase: DoubleArray)
        val cache = HashMap<Int, Frame>()
        fun frame(i: Int): Frame = cache.getOrPut(i) {
            val re = DoubleArray(n) { window[it] * x[i * hop + it] }
            val im = DoubleArray(n)
            fft(re, im)
            Frame(DoubleArray(bins) { hypot(re[it], im[it]) }, DoubleArray(bins) { atan2(im[it], re[it]) })
        }

        val expected = DoubleArray(bins) { 2 * PI * hop * it / n }
        val phase = frame(0).phase.copyOf()
        val out = DoubleArray(count * hop + n)
        val norm = DoubleArray(out.size)
        val re = DoubleArray(n)
        val im = DoubleArray(n)
        for (k in 0 until count) {
            val position = k * step
            val i = position.toInt()
            val part = position - i
            val a = frame(i)
            val b = frame(i + 1)
            cache.keys.removeAll { it < i }
            for (j in 0 until bins) {
                val magnitude = (1 - part) * a.magnitude[j] + part * b.magnitude[j]
                re[j] = magnitude * cos(phase[j])
                im[j] = magnitude * sin(phase[j])
            }
            im[0] = 0.0
            im[bins - 1] = 0.0
            for (j in 1 until bins - 1) { re[n - j] = re[j]; im[n - j] = -im[j] }
            for (j in 0 until n) im[j] = -im[j]          // inverse transform through the forward one
            fft(re, im)
            val at = k * hop
            for (j in 0 until n) {
                out[at + j] += window[j] * re[j] / n
                norm[at + j] += window[j] * window[j]
            }
            for (j in 0 until bins) {
                val delta = b.phase[j] - a.phase[j] - expected[j]
                phase[j] += expected[j] + delta - 2 * PI * Math.rint(delta / (2 * PI))
            }
        }
        for (i in out.indices) out[i] /= maxOf(norm[i], 1e-3)
        return out
    }
}
