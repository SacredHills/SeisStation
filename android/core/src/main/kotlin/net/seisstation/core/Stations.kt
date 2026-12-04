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

/**
 * Every station within [keepAllKm] of home is kept. Further out a station is kept only if it is at least
 * [minKm] from every station kept before it, nearest first, so a crowded area gives one station per
 * neighbourhood instead of dozens that see the same ground. A [minKm] of 0 keeps everything.
 */
fun List<RemoteStation>.spreadOut(minKm: Double, keepAllKm: Double = 0.0): List<RemoteStation> {
    if (minKm <= 0.0) return this
    val kept = ArrayList<RemoteStation>()
    for (s in sortedBy { it.distanceKm }) {
        if (s.distanceKm <= keepAllKm ||
            kept.none { Geo.distanceKm(it.latitude, it.longitude, s.latitude, s.longitude) < minKm }) kept += s
    }
    return kept
}

object Stations {
    const val SERVICE = "https://service.earthscope.org/fdsnws/station/1/query"
    const val SERVER = "rtserve.earthscope.org"
    const val PORT = 18000

    /** Vertical channels, most useful first: broadband, then short period. */
    val CHANNELS = listOf("HHZ", "BHZ", "EHZ", "SHZ")

    /** What the live server holds right now, limited to those vertical channels (`_[HBES]_H_Z/`). */
    const val LIVE_STREAMS = "https://$SERVER/streams?match=_%5BHBES%5D_H_Z%2F"

    private const val STALE_SECONDS = 900.0

    /**
     * Names (NET.STA.LOC.CHA) of the streams with recent data, from lines such as
     * `FDSN:CI_PASC_00_H_H_Z/MSEED <first sample time> <last sample time>`. The station service also
     * lists stations that the live server does not carry.
     */
    fun parseLive(text: String, now: Double): Set<String> {
        val live = HashSet<String>()
        for (line in text.lineSequence()) {
            val parts = line.trim().split(' ')
            if (parts.size < 3 || !parts[0].startsWith("FDSN:")) continue
            val id = parts[0].removePrefix("FDSN:").substringBefore('/').split('_')
            if (id.size != 6) continue
            val last = try { Instant.parse(parts.last()).epochSecond.toDouble() } catch (_: Exception) { continue }
            if (now - last > STALE_SECONDS) continue
            live.add("${id[0]}.${id[1]}.${id[2]}.${id[3]}${id[4]}${id[5]}")
        }
        return live
    }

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

    /**
     * One vertical channel per station from the pipe separated "text" format, nearest first.
     * [live] limits the choice to those NET.STA.LOC.CHA stream names.
     */
    fun parse(text: String, latitude: Double, longitude: Double, live: Set<String>? = null): List<RemoteStation> {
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
            if (live != null && "$network.$code.$location.$channel" !in live) continue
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
