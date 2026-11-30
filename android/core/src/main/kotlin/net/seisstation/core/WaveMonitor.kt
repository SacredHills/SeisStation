package net.seisstation.core

enum class StationActivity { TRIGGERED, LIVE, SILENT }

/**
 * Watches the vertical channels of several stations for sudden signals and estimates where they came
 * from. Feed it data with [add] and call [tick] about once a second.
 */
class WaveMonitor(
    val stations: List<RemoteStation>,
    private val triggerRatio: Double = 5.0,
    private val minStations: Int = 5,
    private val clock: () -> Double = { System.currentTimeMillis() / 1000.0 },
) {
    private val index = stations.associateBy { it.key }
    private val pickers = HashMap<String, Picker>()
    private val picks = ArrayList<Pick>()
    private var estimates = ArrayList<Estimate>()
    private val lastData = HashMap<String, Double>()
    private val lastPick = HashMap<String, Double>()
    private val tried = HashSet<String>()
    private var home: StationPoint? = null
    private var counter = 0

    /** Data of a listed station; other channels than the listed one are ignored. */
    @Synchronized
    fun add(key: String, channel: String, start: Double, rate: Double, samples: IntArray) {
        val station = index[key] ?: return
        if (channel != station.channel) return
        feed(StationPoint(key, station.latitude, station.longitude), start, rate, samples)
    }

    /** The user's own vertical channel takes part in the estimate. */
    @Synchronized
    fun addHome(key: String, at: Home, start: Double, rate: Double, samples: IntArray) {
        if (key in index) return
        val point = StationPoint(key, at.latitude, at.longitude)
        home = point
        feed(point, start, rate, samples)
    }

    private fun feed(point: StationPoint, start: Double, rate: Double, samples: IntArray) {
        if (rate <= 0 || samples.isEmpty()) return
        lastData[point.station] = maxOf(lastData[point.station] ?: 0.0, start + samples.size / rate)
        val picker = pickers.getOrPut(point.station) { Picker(triggerRatio) }
        for (time in picker.process(start, rate, samples)) {
            addPick(Pick(point.station, point.latitude, point.longitude, time))
        }
    }

    @Synchronized
    fun addPick(pick: Pick) {
        picks.add(pick)
        lastPick[pick.station] = pick.time
    }

    private fun active(now: Double): List<StationPoint> {
        val list = stations.filter { now - (lastData[it.key] ?: 0.0) < LIVE_SECONDS }
            .map { StationPoint(it.key, it.latitude, it.longitude) }
        val own = home
        return if (own != null && now - (lastData[own.station] ?: 0.0) < LIVE_SECONDS) list + own else list
    }

    /** True if a pick belongs to the waves of an existing estimate. */
    private fun explains(e: Estimate, p: Pick): Boolean {
        val distance = Geo.distanceKm(e.latitude, e.longitude, p.latitude, p.longitude)
        val lag = p.time - e.origin
        return lag - TravelTimes.time(distance) >= -3.0 && lag <= TravelTimes.time(distance, true) + 30
    }

    /** Looks for new sources; returns the ones found now. */
    @Synchronized
    fun tick(): List<Estimate> {
        val now = clock()
        estimates.removeAll { now - it.origin >= ESTIMATE_LIFETIME }
        picks.removeAll { now - it.time > ESTIMATE_LIFETIME }
        val free = ArrayList<Pick>()
        for (pick in picks.sortedBy { it.time }) {
            val owner = estimates.indexOfFirst { explains(it, pick) }
            if (owner < 0) {
                if (now - pick.time <= Associator.WINDOW + 60) free.add(pick)
                continue
            }
            // later stations join the event they belong to
            val e = estimates[owner]
            if (e.picks.none { it.station == pick.station }) {
                val distance = Geo.distanceKm(e.latitude, e.longitude, pick.latitude, pick.longitude)
                if (kotlin.math.abs(pick.time - e.origin - TravelTimes.time(distance)) <= Associator.TOLERANCE) {
                    estimates[owner] = e.with(picks = e.picks + pick)
                }
            }
        }
        val found = locateOne(free, active(now)) ?: return emptyList()
        val numbered = found.with(id = ++counter, updated = now)
        estimates.add(numbered)
        return listOf(numbered)
    }

    /** The first source that explains picks close in both time and place, or null. */
    private fun locateOne(free: List<Pick>, active: List<StationPoint>): Estimate? {
        if (free.size < minStations) return null
        if (tried.size > 50_000) tried.clear()
        val deadline = System.nanoTime() + 500_000_000L
        for ((i, first) in free.withIndex()) {
            val group = ArrayList<Pick>()
            var j = i
            while (j < free.size && free[j].time <= first.time + Associator.WINDOW) {
                val p = free[j++]
                if (Geo.distanceKm(first.latitude, first.longitude, p.latitude, p.longitude) <=
                    TravelTimes.maxDistanceKm) group.add(p)
            }
            if (group.size < minStations) continue
            val key = "${first.station} ${first.time} ${group.size}"
            if (key in tried || group.distinctBy { it.station }.size < minStations) continue
            Associator.locate(group, active, minStations)?.let { return it }
            tried.add(key)
            if (System.nanoTime() > deadline) break        // the rest are searched on the next pass
        }
        return null
    }

    @Synchronized
    fun estimates(): List<Estimate> = estimates.toList()

    @Synchronized
    fun activity(): Map<String, StationActivity> {
        val now = clock()
        return stations.associate {
            it.key to when {
                now - (lastPick[it.key] ?: -1e18) < TRIGGER_SHOWN -> StationActivity.TRIGGERED
                now - (lastData[it.key] ?: -1e18) < LIVE_SECONDS -> StationActivity.LIVE
                else -> StationActivity.SILENT
            }
        }
    }

    companion object {
        const val LIVE_SECONDS = 90.0          // a station is "live" if data newer than this arrived
        const val ESTIMATE_LIFETIME = 600.0
        const val TRIGGER_SHOWN = 30.0

        /**
         * Nearby stations that are spread out: locating a source needs different directions.
         * A [count] of 0, or one covering every station, takes them all.
         */
        fun choose(stations: List<RemoteStation>, count: Int, radiusKm: Double): List<RemoteStation> {
            val sorted = stations.sortedBy { it.distanceKm }
            if (count <= 0 || count >= sorted.size) return sorted
            var spacing = radiusKm / kotlin.math.sqrt(count.toDouble()) * 0.7
            val nearest = DoubleArray(sorted.size) { Double.POSITIVE_INFINITY }
            val taken = BooleanArray(sorted.size)
            var picked = 0
            while (picked < count) {
                for ((i, s) in sorted.withIndex()) {
                    if (picked >= count) break
                    if (!taken[i] && nearest[i] >= spacing) {
                        taken[i] = true
                        picked++
                        for ((k, other) in sorted.withIndex()) {
                            nearest[k] = minOf(nearest[k],
                                Geo.distanceKm(s.latitude, s.longitude, other.latitude, other.longitude))
                        }
                    }
                }
                if (spacing == 0.0) break
                spacing = if (spacing > 2) spacing / 2 else 0.0
            }
            return sorted.filterIndexed { i, _ -> taken[i] }
        }
    }
}
