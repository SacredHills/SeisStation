package net.seisstation.core

import java.util.Locale

/** A place from GeoNames' populated places (CC BY 4.0, geonames.org). */
data class Place(val name: String, val region: String, val country: String, val latitude: Double, val longitude: Double)

/** The nearest listed place to a position. The list holds places of about 500 people and more. */
class Places(text: String) {
    private val places: List<Place> = text.lineSequence()
        .filter { it.isNotBlank() && !it.startsWith("#") }
        .mapNotNull { line ->
            val c = line.split('\t')
            val lat = c.getOrNull(3)?.toDoubleOrNull()
            val lon = c.getOrNull(4)?.toDoubleOrNull()
            if (c.size >= 5 && lat != null && lon != null) Place(c[0], c[1], c[2], lat, lon) else null
        }.toList()

    private val lats = DoubleArray(places.size) { places[it].latitude }
    private val lons = DoubleArray(places.size) { places[it].longitude }

    /** The closest town and its distance in km, or null with an empty list. */
    fun nearest(latitude: Double, longitude: Double): Pair<Place, Double>? {
        if (places.isEmpty()) return null
        // a cheap flat-earth search over the whole list, then the exact distance for the winner
        val scale = Math.cos(Math.toRadians(latitude))
        var best = 0
        var bestSquare = Double.MAX_VALUE
        for (i in lats.indices) {
            val dy = lats[i] - latitude
            val dx = ((lons[i] - longitude + 540.0) % 360.0 - 180.0) * scale
            val square = dy * dy + dx * dx
            if (square < bestSquare) { bestSquare = square; best = i }
        }
        val p = places[best]
        return p to Geo.distanceKm(latitude, longitude, p.latitude, p.longitude)
    }

    /** For example `near Riverside, California · 12 km`. */
    fun label(latitude: Double, longitude: Double): String {
        val (place, km) = nearest(latitude, longitude) ?: return ""
        val where = if (place.region.isNotEmpty() && place.region != place.name) place.region else place.country
        val distance = String.format(Locale.ROOT, "%,.0f km", km)
        return if (where.isEmpty()) "near ${place.name} · $distance" else "near ${place.name}, $where · $distance"
    }
}
