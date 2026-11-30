package net.seisstation.core

import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.math.tan

object Geo {
    const val EARTH_RADIUS_KM = 6371.0088
    const val MAX_MERCATOR_LATITUDE = 85.0511

    fun distanceKm(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
        val p1 = Math.toRadians(lat1)
        val p2 = Math.toRadians(lat2)
        val dp = p2 - p1
        val dl = Math.toRadians(lon2 - lon1)
        val a = sin(dp / 2) * sin(dp / 2) + cos(p1) * cos(p2) * sin(dl / 2) * sin(dl / 2)
        return 2 * EARTH_RADIUS_KM * asin(minOf(1.0, sqrt(a)))
    }

    /** Web Mercator: both axes run 0..1, x eastwards from 180° W and y southwards from the north. */
    fun mercatorX(longitude: Double) = (longitude + 180) / 360

    fun mercatorY(latitude: Double): Double {
        val phi = Math.toRadians(latitude.coerceIn(-MAX_MERCATOR_LATITUDE, MAX_MERCATOR_LATITUDE))
        return 0.5 - ln(tan(Math.PI / 4 + phi / 2)) / (2 * Math.PI)
    }

    fun longitude(x: Double) = x * 360 - 180

    fun latitude(y: Double) = Math.toDegrees(2 * kotlin.math.atan(kotlin.math.exp((0.5 - y) * 2 * Math.PI)) - Math.PI / 2)

    /** Points at the same distance from a centre, as (latitude, longitude) pairs. */
    fun circle(lat: Double, lon: Double, radiusKm: Double, points: Int = 120): List<Pair<Double, Double>> {
        val d = radiusKm / EARTH_RADIUS_KM
        val p1 = Math.toRadians(lat)
        return (0..points).map { i ->
            val bearing = 2 * Math.PI * i / points
            val p2 = asin(sin(p1) * cos(d) + cos(p1) * sin(d) * cos(bearing))
            val l2 = kotlin.math.atan2(sin(bearing) * sin(d) * cos(p1), cos(d) - sin(p1) * sin(p2))
            Math.toDegrees(p2) to lon + Math.toDegrees(l2)
        }
    }
}
