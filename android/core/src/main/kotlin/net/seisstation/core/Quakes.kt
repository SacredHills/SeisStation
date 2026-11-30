package net.seisstation.core

/** An earthquake as USGS reports it. Values USGS leaves out stay missing. */
data class Quake(
    val id: String,
    val time: Double,
    val latitude: Double,
    val longitude: Double,
    val depthKm: Double?,
    val magnitude: Double?,
    val place: String,
    val url: String,
    val type: String = "earthquake",
    val tsunami: Boolean = false,
    val status: String = "",
)

data class Home(val latitude: Double, val longitude: Double)

/** What to list: at least this magnitude (0 = all), optionally only within [radiusKm] of home. */
data class QuakeFilter(val minMagnitude: Double = 0.0, val radiusKm: Double? = null) {
    fun accepts(q: Quake, home: Home?): Boolean {
        if (minMagnitude > 0 && (q.magnitude == null || q.magnitude < minMagnitude)) return false
        if (radiusKm == null || home == null) return true
        return Geo.distanceKm(home.latitude, home.longitude, q.latitude, q.longitude) <= radiusKm
    }
}

/** Which new earthquakes deserve a notification. */
data class AlertRules(
    val nearbyMagnitude: Double = 3.0,
    val radiusKm: Double = 300.0,
    val worldMagnitude: Double = 6.0,
    val maxAgeSeconds: Double = 3 * 3600.0,
) {
    fun matches(q: Quake, home: Home?, now: Double): Boolean {
        val magnitude = q.magnitude ?: return false
        if (now - q.time > maxAgeSeconds) return false
        if (magnitude >= worldMagnitude) return true
        if (home == null || magnitude < nearbyMagnitude) return false
        return Geo.distanceKm(home.latitude, home.longitude, q.latitude, q.longitude) <= radiusKm
    }

    /**
     * Quakes to announce, newest first, and the ids to remember. A null [seen] means nothing has been
     * checked before: everything is remembered and nothing is announced.
     */
    fun select(quakes: List<Quake>, seen: Set<String>?, home: Home?, now: Double): Pair<List<Quake>, Set<String>> {
        if (seen == null) return emptyList<Quake>() to quakes.map { it.id }.toSet()
        val fresh = quakes.filter { it.id !in seen && matches(it, home, now) }.sortedByDescending { it.time }
        val current = quakes.map { it.id }.toSet()
        // a quake below the limit is not remembered, so a raised magnitude can still alert
        val remember = seen.filterTo(HashSet()) { it in current }
        fresh.forEach { remember.add(it.id) }
        return fresh to remember
    }
}

object Usgs {
    const val DAY_FEED = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"
    const val WEEK_FEED = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_week.geojson"

    /** Newest first. Records without an id, time or position are skipped. */
    fun parse(text: String): List<Quake> {
        val root = Json.parse(text) as? Map<*, *> ?: throw JsonError("response is not GeoJSON")
        val features = root["features"] as? List<*> ?: throw JsonError("response has no feature list")
        return features.mapNotNull { feature(it) }.associateBy { it.id }.values.sortedByDescending { it.time }
    }

    private fun feature(raw: Any?): Quake? {
        val f = raw as? Map<*, *> ?: return null
        val p = f["properties"] as? Map<*, *> ?: return null
        val c = (f["geometry"] as? Map<*, *>)?.get("coordinates") as? List<*> ?: return null
        val id = f["id"] as? String ?: return null
        val longitude = c.getOrNull(0) as? Double ?: return null
        val latitude = c.getOrNull(1) as? Double ?: return null
        val time = p["time"] as? Double ?: return null
        if (id.isEmpty() || latitude !in -90.0..90.0 || longitude !in -360.0..360.0) return null
        val status = p["status"] as? String ?: ""
        if (status.equals("deleted", ignoreCase = true)) return null
        return Quake(
            id, time / 1000, latitude, longitude, c.getOrNull(2) as? Double, p["mag"] as? Double,
            p["place"] as? String ?: "", p["url"] as? String ?: "", p["type"] as? String ?: "earthquake",
            (p["tsunami"] as? Double ?: 0.0) != 0.0, status,
        )
    }
}
