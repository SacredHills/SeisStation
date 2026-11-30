package net.seisstation.core

import java.net.URLEncoder
import java.time.Instant
import java.util.Locale

data class RemoteStation(
    val network: String,
    val code: String,
    val location: String,
    val channel: String,
    val latitude: Double,
    val longitude: Double,
    val distanceKm: Double = 0.0,
) {
    val key: String get() = "$network.$code"
    val request: StreamRequest get() = StreamRequest(network, code, "$location$channel.D")
}

object Stations {
    const val SERVICE = "https://service.earthscope.org/fdsnws/station/1/query"
    const val SERVER = "rtserve.earthscope.org"
    const val PORT = 18000

    /** Vertical channels, most useful first: broadband, then short period. */
    val CHANNELS = listOf("HHZ", "BHZ", "EHZ", "SHZ")

    fun url(latitude: Double, longitude: Double, radiusKm: Double, now: Double): String {
        val degrees = minOf(180.0, radiusKm / 111.195)
        val after = Instant.ofEpochSecond(now.toLong()).toString().removeSuffix("Z")
        return String.format(
            Locale.ROOT,
            "%s?latitude=%.4f&longitude=%.4f&maxradius=%.3f&level=channel&format=text&channel=%s&endafter=%s" +
                "&includerestricted=false&nodata=204",
            SERVICE, latitude, longitude, degrees, URLEncoder.encode(CHANNELS.joinToString(","), "UTF-8"),
            URLEncoder.encode(after, "UTF-8"),
        )
    }

    /** One vertical channel per station from the pipe separated "text" format, nearest first. */
    fun parse(text: String, latitude: Double, longitude: Double): List<RemoteStation> {
        var columns = emptyMap<String, Int>()
        val best = HashMap<String, Pair<Int, RemoteStation>>()
        for (line in text.lineSequence()) {
            if (line.startsWith("#")) {
                columns = line.trimStart('#').split('|').mapIndexed { i, n -> n.trim().lowercase() to i }.toMap()
                continue
            }
            if (line.isBlank() || columns.isEmpty()) continue
            val cells = line.split('|').map { it.trim() }
            fun get(name: String) = columns[name]?.let { cells.getOrNull(it) }
            val channel = get("channel") ?: continue
            if (channel !in CHANNELS) continue
            val lat = get("latitude")?.toDoubleOrNull() ?: continue
            val lon = get("longitude")?.toDoubleOrNull() ?: continue
            if (lat !in -90.0..90.0 || lon !in -180.0..180.0) continue
            val network = get("network") ?: continue
            val code = get("station") ?: continue
            val location = (get("location") ?: "").replace("-", "")
            val station = RemoteStation(network, code, location, channel, lat, lon,
                Geo.distanceKm(latitude, longitude, lat, lon))
            val preference = when (location) { "00" -> 0; "" -> 1; else -> 2 }
            val rank = CHANNELS.indexOf(channel) * 10 + preference
            val current = best[station.key]
            if (current == null || rank < current.first) best[station.key] = rank to station
        }
        if (text.isNotBlank() && columns.isEmpty()) throw JsonError("the station service did not return a station table")
        return best.values.map { it.second }.sortedBy { it.distanceKm }
    }
}
