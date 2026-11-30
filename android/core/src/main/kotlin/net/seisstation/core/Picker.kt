package net.seisstation.core

import kotlin.math.abs
import kotlin.math.roundToInt

/** Recursive STA/LTA on the squared signal; the ratio is 0 while the long average warms up. */
class StaLta(staSeconds: Double, ltaSeconds: Double, rate: Double) {
    private val nsta = maxOf(1, (staSeconds * rate).roundToInt())
    private val nlta = maxOf(nsta + 1, (ltaSeconds * rate).roundToInt())
    private var warm = 0
    private var energy = 0.0
    private var sta = 0.0
    private var lta = 0.0

    fun next(value: Double): Double {
        val power = value * value
        if (warm < nlta) {
            energy += power
            if (++warm >= nlta) {
                sta = energy / nlta
                lta = sta
            }
            return 0.0
        }
        sta += (power - sta) / nsta
        lta += (power - lta) / nlta
        return sta / maxOf(lta, 1e-12)
    }
}

/** Finds sudden onsets (arrival picks) in one station's vertical channel, as the desktop program does. */
class Picker(private val threshold: Double = 5.0) {
    private var rate = 0.0
    private var next: Double? = null
    private var lastPick = Double.NEGATIVE_INFINITY
    private var armed = true
    private var filter: Bandpass.Stream? = null
    private var ratio: StaLta? = null
    private var mean: Double? = null

    private fun restart(sampleRate: Double) {
        rate = sampleRate
        filter = Bandpass.design(LOW, HIGH, sampleRate)?.stream()
        ratio = StaLta(STA, LTA, sampleRate)
        mean = null
        armed = true
    }

    /** The onset times in this next piece of data. Late data are ignored; a gap starts a new warm up. */
    fun process(start: Double, sampleRate: Double, samples: IntArray): List<Double> {
        if (samples.isEmpty() || sampleRate <= 0) return emptyList()
        val delta = 1 / sampleRate
        val expected = next
        if (expected != null && start < expected - 0.5 * delta) return emptyList()
        if (abs(rate - sampleRate) > 1e-9 || expected == null || start > expected + 0.5 * delta) restart(sampleRate)
        next = start + samples.size * delta
        val offset = mean ?: samples.average().also { mean = it }
        val picks = ArrayList<Double>(1)
        for (i in samples.indices) {
            val x = samples[i] - offset
            val value = ratio!!.next(filter?.next(x) ?: x)
            if (armed) {
                if (value >= threshold) {
                    val time = start + i * delta
                    if (time - lastPick >= DEAD_TIME) {
                        picks.add(time)
                        lastPick = time
                    }
                    armed = false
                }
            } else if (value < REARM_RATIO) {
                armed = true
            }
        }
        return picks
    }

    private companion object {
        const val STA = 0.5
        const val LTA = 20.0
        const val LOW = 1.5
        const val HIGH = 10.0
        const val REARM_RATIO = 1.5
        const val DEAD_TIME = 20.0
    }
}
