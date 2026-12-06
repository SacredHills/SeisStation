package net.seisstation.core

import java.util.Locale

/** A town from Natural Earth's populated places (public domain). */
data class Place(val name: String, val region: String, val country: String, val latitude: Double, val longitude: Double)

/** The nearest listed town to a position. The list holds towns, not every village. */
class Places(text: String) {
    private val places: List<Place> = text.lineSequence()
        .filter { it.isNotBlank() && !it.startsWith("#") }
        .mapNotNull { line ->
            val c = line.split('\t')
            val lat = c.getOrNull(3)?.toDoubleOrNull()
            val lon = c.getOrNull(4)?.toDoubleOrNull()
            if (c.size >= 5 && lat != null && lon != null) Place(c[0], c[1], c[2], lat, lon) else null
        }.toList()

    /** The closest town and its distance in km, or null with an empty list. */
    fun nearest(latitude: Double, longitude: Double): Pair<Place, Double>? =
        places.minByOrNull { Geo.distanceKm(latitude, longitude, it.latitude, it.longitude) }
            ?.let { it to Geo.distanceKm(latitude, longitude, it.latitude, it.longitude) }

    /** For example `near Riverside, California · 12 km`. */
    fun label(latitude: Double, longitude: Double): String {
        val (place, km) = nearest(latitude, longitude) ?: return ""
        val where = if (place.region.isNotEmpty() && place.region != place.name) place.region else place.country
        val distance = String.format(Locale.ROOT, "%,.0f km", km)
        return if (where.isEmpty()) "near ${place.name} · $distance" else "near ${place.name}, $where · $distance"
    }
}
