package net.seisstation.core

/**
 * IASP91 first arrival times for a source 10 km deep, made with ObsPy TauP by tools/make_fixtures.py
 * from the desktop program's table.
 */
object TravelTimes {
    const val MAX_DISTANCE_DEGREES = 15.0

    private val distance = doubleArrayOf(
        0.000, 22.239, 44.478, 66.717, 88.956, 111.195, 133.434, 155.673,
        177.912, 200.151, 222.390, 277.988, 333.585, 389.183, 444.780, 500.378,
        555.975, 611.573, 667.170, 722.768, 778.366, 833.963, 889.561, 945.158,
        1000.756, 1056.353, 1111.951, 1167.548, 1223.146, 1278.743, 1334.341, 1389.939,
        1445.536, 1501.134, 1556.731, 1612.329, 1667.926,
    )
    private val primary = doubleArrayOf(
        1.724, 4.201, 7.854, 11.622, 15.422, 19.234, 22.811, 25.575,
        28.325, 31.076, 33.827, 40.703, 47.579, 54.454, 61.328, 68.201,
        75.073, 81.943, 88.812, 95.679, 102.545, 109.408, 116.270, 123.129,
        129.985, 136.839, 143.691, 150.539, 157.384, 164.226, 171.065, 177.900,
        184.731, 191.559, 198.382, 205.201, 212.015,
    )
    private val secondary = doubleArrayOf(
        2.976, 7.252, 13.558, 20.063, 26.621, 33.201, 39.457, 44.917,
        49.865, 54.812, 59.760, 72.127, 84.492, 96.855, 109.214, 121.571,
        133.923, 146.271, 158.614, 170.951, 183.282, 195.606, 207.924, 220.233,
        232.534, 244.827, 257.110, 269.383, 281.647, 293.899, 306.140, 318.369,
        330.586, 342.789, 354.980, 367.156, 379.318,
    )

    val maxDistanceKm: Double get() = distance.last()

    /** Seconds for the wave to travel a distance along the surface (held constant beyond the table). */
    fun time(distanceKm: Double, shear: Boolean = false): Double =
        interpolate(distanceKm, distance, if (shear) secondary else primary)

    /** How far a wave has travelled after [elapsed] seconds; null once beyond the table. */
    fun radiusKm(elapsed: Double, shear: Boolean = false): Double? {
        val times = if (shear) secondary else primary
        if (elapsed > times.last()) return null
        if (elapsed <= times.first()) return 0.0
        return interpolate(elapsed, times, distance)
    }

    private fun interpolate(x: Double, from: DoubleArray, to: DoubleArray): Double {
        if (x <= from.first()) return to.first()
        if (x >= from.last()) return to.last()
        var low = 0
        var high = from.size - 1
        while (high - low > 1) {
            val middle = (low + high) / 2
            if (from[middle] <= x) low = middle else high = middle
        }
        val span = from[high] - from[low]
        return if (span <= 0) to[low] else to[low] + (to[high] - to[low]) * (x - from[low]) / span
    }
}
