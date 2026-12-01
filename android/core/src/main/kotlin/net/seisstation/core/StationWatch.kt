package net.seisstation.core

/**
 * The stations you picked to watch: their newest data, and whether each shows a sudden signal.
 * Feed it with [add].
 */
class StationWatch(
    val stations: List<RemoteStation>,
    private val triggerRatio: Double = 5.0,
    private val clock: () -> Double = { System.currentTimeMillis() / 1000.0 },
) {
    private class Watched(val channel: String, val picker: Picker) {
        val buffer = SampleBuffer(KEEP_SECONDS)
        @Volatile var motion = Double.NEGATIVE_INFINITY
    }

    private val watched = stations.associate { it.key to Watched(it.channel, Picker(triggerRatio)) }

    /** Data of a watched station; other channels than the listed one are ignored. */
    @Synchronized
    fun add(key: String, channel: String, start: Double, rate: Double, samples: IntArray) {
        val station = watched[key] ?: return
        if (channel != station.channel || rate <= 0 || samples.isEmpty()) return
        station.buffer.add(start, rate, samples)
        station.picker.process(start, rate, samples).lastOrNull()?.let { station.motion = it }
    }

    fun buffer(key: String): SampleBuffer? = watched[key]?.buffer

    /** True for a while after a sudden signal began. Older ones in the history do not count. */
    fun moving(key: String): Boolean =
        clock() - (watched[key]?.motion ?: Double.NEGATIVE_INFINITY) < WaveMonitor.TRIGGER_SHOWN

    companion object {
        const val MOST = 10
        const val KEEP_SECONDS = 600.0
    }
}
