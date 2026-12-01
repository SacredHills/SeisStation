package net.seisstation.core

import kotlin.math.abs

data class DetectorConfig(
    val enabled: Boolean = true,
    val channels: String = "EHZ,SHZ",
    val staSeconds: Double = 1.0,
    val ltaSeconds: Double = 30.0,
    val onThreshold: Double = 4.0,
    val offThreshold: Double = 1.5,
    val minTriggerSeconds: Double = 0.5,
    val minEventSeconds: Double = 2.0,
    val maxEventSeconds: Double = 300.0,
    val separationSeconds: Double = 20.0,
    val filterEnabled: Boolean = true,
    val filterLow: Double = 0.7,
    val filterHigh: Double = 9.0,
    val clipLevel: Double = 8388000.0,
    /** Per channel changes as JSON, for example {"ENZ": {"on_threshold": 6}}. */
    val overrides: String = "{}",
    val coincidenceEnabled: Boolean = false,
    val coincidenceChannels: Int = 2,
    val coincidenceSeconds: Double = 2.0,
) {
    /** These settings with the overrides for one channel applied. Names are the desktop program's. */
    fun forChannel(channel: String): DetectorConfig {
        val map = (parseOverrides(overrides)?.get(channel) as? Map<*, *>).orEmpty()
        fun number(key: String, usual: Double) = (map[key] as? Double) ?: usual
        val on = number("on_threshold", onThreshold)
        return copy(
            staSeconds = number("sta_seconds", staSeconds), ltaSeconds = number("lta_seconds", ltaSeconds),
            onThreshold = on, offThreshold = minOf(number("off_threshold", offThreshold), on),
            minTriggerSeconds = number("min_trigger_seconds", minTriggerSeconds),
            filterEnabled = (map["filter_enabled"] as? Boolean) ?: filterEnabled,
            filterLow = number("filter_low", filterLow), filterHigh = number("filter_high", filterHigh),
            clipLevel = number("clip_level", clipLevel),
        )
    }

    companion object {
        /** Null when the text is not a JSON object. */
        fun parseOverrides(text: String): Map<*, *>? =
            try { Json.parse(text.ifBlank { "{}" }) as? Map<*, *> } catch (_: Exception) { null }
    }
}

/** A *local* detection, kept strictly separate from USGS catalogue events. It has no magnitude. */
data class Detection(
    val id: Long,
    /** The channel with the largest amplitude. */
    val nslc: String,
    val start: Double,
    val end: Double? = null,
    /** Counts, after removing the mean before the trigger. */
    val peakAmplitude: Double = 0.0,
    val peakRatio: Double = 0.0,
    val channels: List<String> = emptyList(),
    val clipped: Boolean = false,
    val dataGap: Boolean = false,
    val recordingPath: String = "",
    val recordingStatus: String = "none",
    val review: String = "unreviewed",
    val notes: String = "",
) {
    val duration: Double? get() = end?.let { it - start }
}

enum class DetectionKind { START, END, CANCEL }

private class Trigger(val nslc: String, val on: Double) {
    var off: Double? = null
    var peakRatio = 0.0
    var peakAmplitude = 0.0
    var confirmed = false
    var clipped = false
    var gap = false
}

/**
 * Station event detection from STA/LTA triggers on each channel, as the desktop program does
 * (app/processing/event_detector.py). An event opens when enough channels have a trigger that lasted the
 * minimum duration and closes once all have been below the lower threshold for the separation time.
 * Not thread safe: use from one thread.
 */
class EventDetector(
    config: DetectorConfig,
    private val clock: () -> Double = { System.nanoTime() / 1e9 },
    private val newId: () -> Long,
    private val onEvent: (DetectionKind, Detection) -> Unit,
) {
    private class Channel(val nslc: String, val rate: Double, val config: DetectorConfig) {
        var ratio = StaLta(config.staSeconds, config.ltaSeconds, rate)
        var filter: Bandpass.Stream? = design()
        var mean: Double? = null
        var next: Double? = null
        var baseline = 0.0
        var trigger: Trigger? = null
        var updated = 0.0

        private fun design() = if (config.filterEnabled)
            Bandpass.design(config.filterLow, config.filterHigh, rate)?.stream() else null

        fun reset() {
            ratio = StaLta(config.staSeconds, config.ltaSeconds, rate)
            filter = design()
            mean = null
        }
    }

    var config = config
        private set

    /** The detection in progress. */
    var current: Detection? = null
        private set

    private val channels = LinkedHashMap<String, Channel>()
    private var triggers = ArrayList<Trigger>()
    private var lastOff = 0.0

    /** New settings take effect at once; the channels warm up again. */
    fun configure(new: DetectorConfig) {
        finish(gap = false)
        config = new
        channels.clear()
        triggers.clear()
    }

    fun process(segment: Segment) {
        val name = segment.channel
        val monitored = config.channels.split(',').map { it.trim().uppercase() }.filter { it.isNotEmpty() }
        if (!config.enabled || (monitored.isNotEmpty() && name !in monitored) || segment.size == 0) return
        var channel = channels[segment.nslc]
        if (channel == null || abs(channel.rate - segment.rate) > 1e-6) {
            channel = Channel(segment.nslc, segment.rate, config.forChannel(name))
            channels[segment.nslc] = channel
        }
        val expected = channel.next
        if (expected != null) {
            if (segment.start < expected - 0.5 / segment.rate) return     // late data
            if (segment.start > expected + 0.5 / segment.rate) interrupt(channel)
        }
        channel.updated = clock()
        if (segment.data.any { !it.isFinite() }) {
            interrupt(channel)
            return
        }
        val step = maxOf(1, segment.rate.toInt())       // look at the event state at least once a second
        var i = 0
        while (i < segment.size) {
            val piece = segment.slice(i, i + step)
            channel.next = piece.end
            run(channel, piece)
            update()
            i += step
        }
    }

    private fun run(channel: Channel, segment: Segment) {
        val c = channel.config
        val raw = segment.data
        val average = raw.average()
        var offset = channel.mean
        if (offset == null) {
            offset = average
            channel.baseline = average
        }
        // the slowly tracked offset is removed so that the energy ratio reflects motion
        channel.mean = offset + minOf(1.0, raw.size / (channel.rate * 60.0)) * (average - offset)
        val ratio = DoubleArray(raw.size) {
            val x = raw[it] - offset
            channel.ratio.next(channel.filter?.next(x) ?: x)
        }
        var i = 0
        while (i < ratio.size) {
            var trigger = channel.trigger
            if (trigger == null) {
                var hit = i
                while (hit < ratio.size && ratio[hit] < c.onThreshold) hit++
                if (hit == ratio.size) {
                    channel.baseline = mean(raw, i, raw.size)
                    break
                }
                i = hit
                trigger = Trigger(segment.nslc, segment.start + i / segment.rate)
                channel.trigger = trigger
            }
            var stop = i
            while (stop < ratio.size && ratio[stop] >= c.offThreshold) stop++
            val below = stop < ratio.size
            for (k in i until stop) {
                trigger.peakRatio = maxOf(trigger.peakRatio, ratio[k])
                trigger.peakAmplitude = maxOf(trigger.peakAmplitude, abs(raw[k] - channel.baseline))
                if (abs(raw[k]) >= c.clipLevel) trigger.clipped = true
            }
            val endTime = segment.start + stop / segment.rate
            if (!trigger.confirmed && endTime - trigger.on >= c.minTriggerSeconds) {
                trigger.confirmed = true
                triggers.add(trigger)
            }
            if (below) {
                trigger.off = endTime
                channel.trigger = null
                i = stop
            } else break
        }
    }

    private fun mean(data: DoubleArray, from: Int, to: Int): Double {
        var sum = 0.0
        for (i in from until to) sum += data[i]
        return sum / (to - from)
    }

    private fun interrupt(channel: Channel) {
        channel.trigger?.let {
            it.off = channel.next
            it.gap = true
            channel.trigger = null
        }
        channel.reset()
    }

    /** The time up to which every active channel has been looked at. */
    private fun watermark(): Double {
        val times = channels.values.mapNotNull { it.next }
        val newest = times.maxOrNull() ?: 0.0
        return times.filter { newest - it < 10 }.minOrNull() ?: newest
    }

    private fun update() {
        if (current == null) open()
        var event = current ?: return
        val window = triggers.filter { val off = it.off; off == null || off >= event.start }
        for (t in window) {
            val list = if (t.nslc in event.channels) event.channels else event.channels + t.nslc
            val larger = t.peakAmplitude > event.peakAmplitude
            event = event.copy(
                peakRatio = maxOf(event.peakRatio, t.peakRatio), channels = list,
                peakAmplitude = if (larger) t.peakAmplitude else event.peakAmplitude,
                nslc = if (larger) t.nslc else event.nslc,
                clipped = event.clipped || t.clipped, dataGap = event.dataGap || t.gap,
            )
        }
        current = event
        val now = watermark()
        if (window.any { it.off == null }) {
            if (now - event.start >= config.maxEventSeconds) close(now)
            return
        }
        lastOff = window.maxOfOrNull { it.off!! } ?: lastOff
        if (now - lastOff >= config.separationSeconds) close(lastOff)
    }

    private fun open() {
        val need = if (config.coincidenceEnabled) config.coincidenceChannels else 1
        val span = config.coincidenceSeconds
        if (triggers.isNotEmpty() && channels.isNotEmpty()) {
            val now = watermark()      // forget triggers too old to take part in a coincidence
            triggers = ArrayList(triggers.filter { val off = it.off; off == null || now - off <= span })
        }
        val ordered = triggers.sortedBy { it.on }
        for ((i, first) in ordered.withIndex()) {
            val group = ordered.drop(i).filter { it.on - first.on <= span }.map { it.nslc }.distinct()
            if (group.size >= need) {
                triggers = ArrayList(ordered.filter { it.on >= first.on })
                val event = Detection(newId(), first.nslc, first.on, channels = group.sorted())
                current = event
                onEvent(DetectionKind.START, event)
                return
            }
        }
    }

    private fun close(end: Double) {
        val open = current ?: return
        current = null
        val event = open.copy(end = maxOf(end, open.start))
        for (channel in channels.values) {          // a forced close must not trigger again at once
            if (channel.trigger != null) {
                channel.trigger = null
                channel.reset()
            }
        }
        triggers.clear()
        val short = event.end!! - event.start < config.minEventSeconds
        onEvent(if (short && !event.dataGap) DetectionKind.CANCEL else DetectionKind.END, event)
    }

    /** Counts every channel as just updated, after a pause in which no data could arrive. */
    fun touch() {
        for (channel in channels.values) channel.updated = clock()
    }

    /** Closes an event whose data stopped arriving. */
    fun tick(staleSeconds: Double = 15.0) {
        if (current != null && channels.isNotEmpty() && channels.values.all { clock() - it.updated > staleSeconds }) {
            finish(gap = true)
        }
    }

    fun finish(gap: Boolean = true) {
        val event = current ?: return
        current = event.copy(dataGap = event.dataGap || gap)
        for (channel in channels.values) channel.trigger?.off = channel.next
        update()
        val still = current ?: return
        val end = if (lastOff > still.start) lastOff
        else channels.values.mapNotNull { it.next }.maxOrNull() ?: still.start
        close(end)
    }
}
