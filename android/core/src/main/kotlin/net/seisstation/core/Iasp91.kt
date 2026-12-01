package net.seisstation.core

import java.io.DataInputStream
import kotlin.math.abs

/**
 * First P and S arrival times of the IASP91 model by distance and source depth, interpolated from a table
 * made with ObsPy TauP (tools/make_traveltimes.py). Used to compare detections with the USGS catalogue.
 */
object Iasp91 {
    private class Table(val depths: FloatArray, val distances: FloatArray, val times: Array<Array<ShortArray>>)

    private val table: Table by lazy {
        val stream = Iasp91::class.java.getResourceAsStream("/iasp91.bin") ?: error("travel time table is missing")
        DataInputStream(stream.buffered()).use { input ->
            val depths = input.readInt()
            val distances = input.readInt()
            val z = FloatArray(depths) { input.readFloat() }
            val x = FloatArray(distances) { input.readFloat() }
            Table(z, x, Array(2) { Array(depths) { ShortArray(distances) { input.readShort() } } })
        }
    }

    /** Seconds from the origin to the first arrival; null where no such phase arrives. */
    fun time(distanceDegrees: Double, depthKm: Double, shear: Boolean): Double? {
        val t = table
        val rows = t.times[if (shear) 1 else 0]
        val (i, fx) = locate(t.distances, distanceDegrees)
        val (k, fz) = locate(t.depths, depthKm)
        fun along(row: ShortArray): Double? {
            val a = row[i].toInt()
            val b = row[i + 1].toInt()
            if (a < 0 || b < 0) {
                val near = if (fx < 0.5) a else b
                return if (near < 0) null else near / 10.0
            }
            // where one phase gives way to a much later one there is a jump, not a slope
            if (abs(b - a) / 10.0 > 25 * (t.distances[i + 1] - t.distances[i])) return (if (fx < 0.5) a else b) / 10.0
            return (a + (b - a) * fx) / 10.0
        }
        val upper = along(rows[k])
        val lower = along(rows[k + 1])
        if (upper == null || lower == null) return if (fz < 0.5) upper else lower
        return upper + (lower - upper) * fz
    }

    private fun locate(axis: FloatArray, value: Double): Pair<Int, Double> {
        var low = 0
        var high = axis.size - 1
        while (high - low > 1) {
            val middle = (low + high) / 2
            if (axis[middle] <= value) low = middle else high = middle
        }
        val fraction = (value - axis[low]) / (axis[low + 1] - axis[low])
        return low to fraction.coerceIn(0.0, 1.0)
    }
}
