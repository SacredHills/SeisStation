package net.seisstation.android

import net.seisstation.core.AudioSettings
import net.seisstation.core.DetectorConfig
import net.seisstation.core.Json
import net.seisstation.core.JsonWriter
import net.seisstation.core.MatchOptions
import net.seisstation.core.RecordingSettings

/** Saves the detection, matching, recording and audio settings as small JSON documents. */
object RecordSettings {
    private fun map(text: String?): Map<*, *> =
        runCatching { Json.parse(text ?: "{}") as? Map<*, *> }.getOrNull().orEmpty()

    private fun Map<*, *>.number(key: String, usual: Double) = (this[key] as? Double) ?: usual
    private fun Map<*, *>.whole(key: String, usual: Int) = (this[key] as? Double)?.toInt() ?: usual
    private fun Map<*, *>.flag(key: String, usual: Boolean) = (this[key] as? Boolean) ?: usual
    private fun Map<*, *>.text(key: String, usual: String) = (this[key] as? String) ?: usual

    fun write(d: DetectorConfig): String = JsonWriter.write(mapOf(
        "enabled" to d.enabled, "channels" to d.channels, "sta" to d.staSeconds, "lta" to d.ltaSeconds,
        "on" to d.onThreshold, "off" to d.offThreshold, "minTrigger" to d.minTriggerSeconds,
        "minEvent" to d.minEventSeconds, "maxEvent" to d.maxEventSeconds, "separation" to d.separationSeconds,
        "filter" to d.filterEnabled, "low" to d.filterLow, "high" to d.filterHigh, "clip" to d.clipLevel,
        "overrides" to d.overrides, "coincidence" to d.coincidenceEnabled,
        "coincidenceChannels" to d.coincidenceChannels, "coincidenceSeconds" to d.coincidenceSeconds))

    fun detector(text: String?): DetectorConfig {
        val m = map(text)
        val d = DetectorConfig()
        return DetectorConfig(
            m.flag("enabled", d.enabled), m.text("channels", d.channels), m.number("sta", d.staSeconds),
            m.number("lta", d.ltaSeconds), m.number("on", d.onThreshold), m.number("off", d.offThreshold),
            m.number("minTrigger", d.minTriggerSeconds), m.number("minEvent", d.minEventSeconds),
            m.number("maxEvent", d.maxEventSeconds), m.number("separation", d.separationSeconds),
            m.flag("filter", d.filterEnabled), m.number("low", d.filterLow), m.number("high", d.filterHigh),
            m.number("clip", d.clipLevel), m.text("overrides", d.overrides),
            m.flag("coincidence", d.coincidenceEnabled), m.whole("coincidenceChannels", d.coincidenceChannels),
            m.number("coincidenceSeconds", d.coincidenceSeconds))
    }

    fun write(o: MatchOptions): String = JsonWriter.write(mapOf(
        "tolerance" to o.pTolerance, "extra" to o.extra, "distance" to o.maxDistanceKm))

    fun match(text: String?): MatchOptions {
        val m = map(text)
        val d = MatchOptions()
        return MatchOptions(m.number("tolerance", d.pTolerance), m.number("extra", d.extra),
            m.number("distance", d.maxDistanceKm))
    }

    fun write(r: RecordingSettings): String = JsonWriter.write(mapOf(
        "continuous" to r.continuous, "events" to r.eventRecording, "pre" to r.preSeconds, "post" to r.postSeconds,
        "flush" to r.flushSeconds, "retention" to r.retentionDays, "minFree" to r.minFreeMb))

    fun recording(text: String?): RecordingSettings {
        val m = map(text)
        val d = RecordingSettings()
        return RecordingSettings(m.flag("continuous", d.continuous), m.flag("events", d.eventRecording),
            m.number("pre", d.preSeconds), m.number("post", d.postSeconds), m.number("flush", d.flushSeconds),
            m.whole("retention", d.retentionDays), m.whole("minFree", d.minFreeMb))
    }

    fun write(a: AudioSettings): String = JsonWriter.write(mapOf(
        "speed" to a.speed, "pitch" to a.pitch, "gain" to a.gain, "loop" to a.loop, "rate" to a.sampleRate,
        "playback" to a.playbackRate))

    fun audio(text: String?): AudioSettings {
        val m = map(text)
        val d = AudioSettings()
        return AudioSettings(m.number("speed", d.speed), m.number("pitch", d.pitch), m.number("gain", d.gain),
            m.flag("loop", d.loop), m.whole("rate", d.sampleRate), m.whole("playback", d.playbackRate))
    }
}
