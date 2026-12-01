package net.seisstation.core

import java.util.Locale
import kotlin.math.abs
import kotlin.math.log10
import kotlin.math.roundToInt

/** How a local detection compares with one USGS catalogue event. Never a confirmation. */
data class Match(
    val quake: Quake,
    val category: String,
    val score: Double,
    val distanceKm: Double,
    val predictedP: Double,
    val predictedS: Double?,
    val explanation: String,
)

data class MatchOptions(
    val pTolerance: Double = 15.0,
    val extra: Double = 120.0,
    val maxDistanceKm: Double = 20000.0,
)

/**
 * The desktop program's rules (app/processing/event_matcher.py). A *Potential match* starts within the P
 * arrival tolerance and the magnitude is plausible at that distance; a *Possible match* merely falls in the
 * wider P to S window. A quake far too small to be felt that far away is not listed at all.
 */
object Matcher {
    const val POTENTIAL = "Potential match"
    const val POSSIBLE = "Possible match"
    const val NONE = "No match found"
    const val MAX_TRAVEL = 2000.0
    const val KM_PER_DEGREE = 111.19492664455873
    private const val TOO_SMALL_MARGIN = 1.0

    /** A rough screening rule for a small ground coupled sensor, not a detection threshold model. */
    private fun needed(distanceKm: Double) = 1.7 * log10(maxOf(distanceKm, 10.0)) - 0.5

    fun tooSmall(magnitude: Double?, distanceKm: Double) =
        magnitude != null && magnitude < needed(distanceKm) - TOO_SMALL_MARGIN

    /** The catalogue time span that can explain a detection starting at [start]. */
    fun window(start: Double, options: MatchOptions) = (start - MAX_TRAVEL - options.extra) to (start + options.pTolerance)

    fun match(start: Double, home: Home, candidates: List<Quake>, options: MatchOptions = MatchOptions(),
              limit: Int = 5): List<Match> {
        val matches = ArrayList<Match>()
        for (quake in candidates) {
            val lead = start - quake.time
            if (lead < -options.pTolerance || lead > MAX_TRAVEL + options.extra) continue
            val distance = Geo.distanceKm(home.latitude, home.longitude, quake.latitude, quake.longitude)
            if (distance > options.maxDistanceKm || lead > distance / 3.0 + options.extra + 60) continue
            if (tooSmall(quake.magnitude, distance)) continue
            val depth = (quake.depthKm?.takeIf { it != 0.0 } ?: 10.0).coerceIn(0.0, 700.0)
            val degrees = (distance / KM_PER_DEGREE * 100).roundToInt() / 100.0
            val rounded = Math.rint(depth)
            val p = Iasp91.time(degrees, rounded, false) ?: continue
            val s = Iasp91.time(degrees, rounded, true)
            val residual = start - (quake.time + p)
            val lateLimit = (if (s != null) s - p else 0.0) + options.extra
            if (residual < -2 * options.pTolerance || residual > lateLimit) continue
            val fits = quake.magnitude?.let { it >= needed(distance) }
            val timing = maxOf(0.0, 1.0 - abs(residual) / maxOf(lateLimit, 2 * options.pTolerance))
            val score = timing * when (fits) { true -> 1.0; null -> 0.6; false -> 0.3 }
            val category = if (abs(residual) <= options.pTolerance && fits == true) POTENTIAL else POSSIBLE
            val notes = mutableListOf(
                String.format(Locale.US, "detection %+.1f s from predicted P (IASP91)", residual),
                String.format(Locale.US, "%,.0f km from station", distance),
            )
            if (quake.depthKm == null) notes.add("depth unknown; 10 km assumed for travel time")
            if (fits == false) notes.add("magnitude is small for this distance")
            if (fits == null) notes.add("magnitude not available")
            matches.add(Match(quake, category, Math.rint(score * 1000) / 1000, distance, quake.time + p,
                s?.let { quake.time + it }, notes.joinToString("; ")))
        }
        return matches.sortedWith(compareBy<Match> { it.category != POTENTIAL }.thenByDescending { it.score })
            .take(limit)
    }

    /** The USGS catalogue request for the window of one detection. */
    fun queryUrl(start: Double, options: MatchOptions): String {
        val (from, to) = window(start, options)
        fun iso(t: Double) = java.time.Instant.ofEpochSecond(t.toLong()).toString().removeSuffix("Z")
        return "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&orderby=time" +
            "&starttime=${iso(from)}&endtime=${iso(to)}&minmagnitude=1.0&limit=2000"
    }
}
