package net.seisstation.core

import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.sqrt

data class Pick(val station: String, val latitude: Double, val longitude: Double, val time: Double)

data class StationPoint(val station: String, val latitude: Double, val longitude: Double)

/** An automatic estimate of where and when waves started. Not a confirmed earthquake; no magnitude. */
class Estimate(
    val origin: Double,
    val latitude: Double,
    val longitude: Double,
    val rms: Double,
    val picks: List<Pick>,
    val id: Int = 0,
    val updated: Double = 0.0,
) {
    val stations: Int get() = picks.size

    fun with(picks: List<Pick> = this.picks, id: Int = this.id, updated: Double = this.updated) =
        Estimate(origin, latitude, longitude, rms, picks, id, updated)
}

/**
 * Looks for a place and time from which P waves would reach several stations when they triggered.
 * A port of the desktop program's grid search.
 */
object Associator {
    const val WINDOW = 100.0          // picks of one event arrive within this many seconds
    const val TOLERANCE = 1.8         // largest accepted travel time residual (s)
    private const val MAX_RMS = 1.2
    private const val MAX_PICKS = 24

    private class Found(val latitude: Double, val longitude: Double, val origin: Double, val rms: Double,
                        val keep: BooleanArray) {
        val count = keep.count { it }
    }

    fun locate(picks: List<Pick>, active: List<StationPoint>, minStations: Int = 5): Estimate? {
        // earliest pick of each station
        val first = picks.sortedBy { it.time }.distinctBy { it.station }.take(MAX_PICKS)
        if (first.size < minStations) return null
        // start around the earliest arrivals: the source is usually near them
        val lead = first.take(3)
        var found = search(first, lead.sumOf { it.latitude } / lead.size, lead.sumOf { it.longitude } / lead.size,
            4.0, 0.25) ?: return null
        if (found.count < minStations) return null
        found = search(first, found.latitude, found.longitude, 0.3, 0.03) ?: found
        if (found.count < minStations || found.rms > MAX_RMS) return null
        val used = first.filterIndexed { i, _ -> found.keep[i] }
        // a real wave front triggers most of the stations it has passed
        val own = used.map { Geo.distanceKm(found.latitude, found.longitude, it.latitude, it.longitude) }.sorted()
        val reach = own[minStations - 1]
        val inside = active.filter {
            Geo.distanceKm(found.latitude, found.longitude, it.latitude, it.longitude) <= reach
        }.map { it.station }.toSet()
        if (inside.isNotEmpty()) {
            val triggered = used.count { it.station in inside }
            if (triggered.toDouble() / inside.size < 0.6) return null
        }
        if (own[0] > 350) return null          // no nearby station: too poorly constrained
        return Estimate(found.origin, found.latitude, found.longitude, found.rms, used)
    }

    /** The best grid node: most picks explained, then the smallest residual. */
    private fun search(picks: List<Pick>, centreLat: Double, centreLon: Double, half: Double, step: Double): Found? {
        val n = picks.size
        val stretch = maxOf(0.2, cos(Math.toRadians(centreLat)))
        val rows = ceil((2 * half + step / 2) / step).toInt()
        val lonStep = step / stretch
        val columns = ceil((2 * half / stretch + step / 2) / lonStep).toInt()
        val origins = DoubleArray(n)
        val best = DoubleArray(n)
        var bestScore = Double.NEGATIVE_INFINITY
        var bestReference = 0
        var bestLat = 0.0
        var bestLon = 0.0
        // longitudes outside, latitudes inside: ties go to the same node as on the desktop
        for (c in 0 until columns) {
            val lon = centreLon - half / stretch + c * lonStep
            for (r in 0 until rows) {
                val lat = (centreLat - half + r * step).coerceIn(-89.0, 89.0)
                for (i in 0 until n) {
                    origins[i] = picks[i].time -
                        TravelTimes.time(Geo.distanceKm(lat, lon, picks[i].latitude, picks[i].longitude))
                }
                // try each pick's implied origin time as the reference: outliers cannot drag it
                for (reference in 0 until n) {
                    var count = 0
                    var sum = 0.0
                    for (i in 0 until n) {
                        val residual = origins[i] - origins[reference]
                        if (abs(residual) <= TOLERANCE) { count++; sum += residual * residual }
                    }
                    val cost = sum / maxOf(count, 1)
                    val score = count - minOf(sqrt(cost) / (2 * TOLERANCE), 0.99)
                    if (score > bestScore) {
                        bestScore = score; bestReference = reference; bestLat = lat; bestLon = lon
                        origins.copyInto(best)
                    }
                }
            }
        }
        val reference = best[bestReference]
        var origin = average(best) { abs(it - reference) <= TOLERANCE } ?: return null
        val near = origin
        origin = average(best) { abs(it - near) <= TOLERANCE } ?: return null
        val keep = BooleanArray(n) { abs(best[it] - near) <= TOLERANCE }
        var sum = 0.0
        var count = 0
        for (i in 0 until n) if (keep[i]) { sum += (best[i] - origin) * (best[i] - origin); count++ }
        return Found(bestLat, bestLon, origin, sqrt(sum / count), keep)
    }

    private inline fun average(values: DoubleArray, keep: (Double) -> Boolean): Double? {
        var sum = 0.0
        var count = 0
        for (v in values) if (keep(v)) { sum += v; count++ }
        return if (count == 0) null else sum / count
    }
}
