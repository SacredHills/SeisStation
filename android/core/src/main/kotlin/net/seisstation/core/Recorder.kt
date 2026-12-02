package net.seisstation.core

import java.io.File
import java.io.IOException

data class RecordingSettings(
    val continuous: Boolean = false,
    val eventRecording: Boolean = true,
    val preSeconds: Double = 30.0,
    val postSeconds: Double = 60.0,
    val flushSeconds: Double = 5.0,
    /** Delete continuous data older than this many days; 0 keeps everything. */
    val retentionDays: Int = 0,
    /** Stop continuous recording when less room than this is free. */
    val minFreeMb: Int = 500,
)

private const val PART = "waveform.mseed.part"
private const val META = "recording.json"
const val INFO = "event_info.json"

/** The folder for a new event or manual recording: root/2026/03/Event_2026-03-04_050607. */
fun recordingFolder(root: File, start: Double, kind: String): File {
    val base = File(root, Times.format(start, "yyyy/MM"))
    val name = kind.replaceFirstChar { it.uppercase() } + "_" + Times.format(start, "yyyy-MM-dd_HHmmss")
    var folder = File(base, name)
    var n = 2
    while (folder.exists()) folder = File(base, "${name}_${n++}")
    return folder
}

/** An event or manual recording that is still being written. */
private class Active(val id: Long, val folder: File, val meta: MutableMap<String, Any?>) {
    val windowStart = meta["window_start"] as Double
    var deadline: Double? = null
    var deadlineWall = 0.0
    val pending = ArrayList<Segment>()
    val watermarks = HashMap<String, Double>()

    fun add(segments: List<Segment>) {
        for (segment in segments) {
            val part = segment.between(windowStart, deadline ?: Double.POSITIVE_INFINITY)
            if (part.size > 0) pending.add(part)
            watermarks[segment.nslc] = maxOf(watermarks[segment.nslc] ?: 0.0, segment.end)
        }
    }

    fun flush() {
        if (pending.isEmpty()) return
        MiniSeedWriter.append(File(folder, PART), pending)
        pending.clear()
    }

    fun writeMeta() = writeAtomically(File(folder, META), JsonWriter.write(meta))

    fun due(wall: Double): Boolean {
        val end = deadline ?: return false
        return (watermarks.isNotEmpty() && watermarks.values.min() >= end) || wall >= deadlineWall
    }
}

/**
 * Turns a recording folder into its final files: waveform.mseed, one SAC file per channel and
 * event_info.json. Returns the final status, the channels and the times covered.
 */
private fun finalize(folder: File, wanted: String): Triple<String, List<Segment>, Map<String, Any?>> {
    val meta = LinkedHashMap<String, Any?>()
    val metaFile = File(folder, META)
    (Json.parse(metaFile.readText()) as Map<*, *>).forEach { meta[it.key.toString()] = it.value }
    val part = File(folder, PART)
    var segments: List<Segment> = emptyList()
    if (part.exists()) {
        MiniSeedWriter.repair(part)
        if (part.length() > 0) segments = MiniSeed.read(part.readBytes())
    }
    val windowStart = meta["window_start"] as Double
    val windowEnd = meta["window_end"] as? Double
    if (windowEnd != null) segments = segments.map { it.between(windowStart, windowEnd) }
    segments = Segment.merge(segments)
    val files = ArrayList<String>()
    var status = wanted
    if (segments.isNotEmpty()) {
        MiniSeedWriter.write(File(folder, "waveform.mseed"), segments)
        files.add("waveform.mseed")
        val station = (meta["station"] as? Map<*, *>)?.let {
            StationInfo(it["latitude"] as? Double, it["longitude"] as? Double, it["elevation_m"] as? Double)
        }
        val sensitivities = (meta["sensitivities"] as? Map<*, *>)?.mapNotNull { (k, v) ->
            if (v is Double) k.toString() to v else null
        }?.toMap()
        files += Sac.export(segments, folder, station, sensitivities = sensitivities, overwrite = true).map { it.name }
    } else status = "failed"
    val info = LinkedHashMap(meta)
    info["status"] = status
    info["files"] = files
    info["channels"] = segments.map { it.nslc }.distinct().sorted()
    info["data_start"] = segments.minOfOrNull { it.start }?.let { Times.iso(it) }
    info["data_end"] = segments.maxOfOrNull { it.end }?.let { Times.iso(it) }
    info["segments"] = segments.map {
        mapOf("nslc" to it.nslc, "start" to Times.iso(it.start), "samples" to it.size, "sample_rate" to it.rate)
    }
    info["start_epoch"] = segments.minOfOrNull { it.start } ?: windowStart
    info["end_epoch"] = segments.maxOfOrNull { it.end } ?: windowStart
    writeAtomically(File(folder, INFO), JsonWriter.write(info))
    part.delete()
    metaFile.delete()
    return Triple(status, segments, info)
}

/** Continuous recording into one miniSEED file per channel and hour. */
private class Rolling(private val root: File, private val library: Library) {
    private var pending = ArrayList<Segment>()
    /** What each file already holds, so that data sent again are not recorded twice. */
    private val covered = HashMap<String, MutableList<DoubleArray>>()
    private val open = HashMap<String, Recording>()

    private fun file(segment: Segment) = File(root, "continuous/" +
        Times.format(segment.start, "yyyy/MM/dd") + "/${segment.nslc}." +
        Times.format(segment.start, "yyyyMMdd'T'HH") + ".mseed")

    fun add(segment: Segment) {
        var rest = segment
        while (rest.size > 0) {              // split at the hour so that each file covers one
            val boundary = (Math.floor(rest.start / 3600) + 1) * 3600
            var head = rest.between(rest.start, boundary)
            if (head.size == 0) head = rest.slice(0, 1)
            addNew(head)
            rest = rest.slice(head.size, rest.size)
        }
    }

    /** Queues the parts of a piece that are not recorded yet. */
    private fun addNew(segment: Segment) {
        val file = file(segment)
        val known = covered.getOrPut(file.path) {
            val list = ArrayList<DoubleArray>()
            if (file.exists()) {
                MiniSeedWriter.repair(file)
                runCatching { MiniSeed.read(file.readBytes()) }.getOrNull()
                    ?.forEach { list.add(doubleArrayOf(it.start, it.end)) }
            }
            list
        }
        val half = 0.5 / segment.rate
        var parts = listOf(segment)
        for ((from, to) in known) {
            parts = parts.flatMap {
                if (it.end <= from + half || it.start >= to - half) listOf(it)
                else listOf(it.between(it.start, from - half), it.between(to - half, it.end))
                    .filter { p -> p.size > 0 }
            }
        }
        for (part in parts) {
            pending.add(part)
            val last = known.lastOrNull()
            if (last != null && Math.abs(last[1] - part.start) <= half) last[1] = part.end
            else known.add(doubleArrayOf(part.start, part.end))
        }
    }

    fun flush(minFreeMb: Int) {
        if (pending.isEmpty()) return
        try {
            root.mkdirs()
            if (minFreeMb > 0 && root.usableSpace < minFreeMb * 1024L * 1024L)
                throw IOException("less than $minFreeMb MB free")
            for ((file, parts) in Segment.merge(pending).groupBy { file(it) }) {
                MiniSeedWriter.append(file, parts)
                pending.removeAll { file(it) == file }
                index(file, parts)
            }
        } catch (e: IOException) {
            // keep up to ten minutes of data to write once the storage can be used again
            val newest = pending.maxOfOrNull { it.end } ?: 0.0
            pending = ArrayList(pending.filter { newest - it.end < 600 })
            throw IOException("Continuous recording failed: ${e.message}")
        }
    }

    private fun index(file: File, parts: List<Segment>) {
        val start = parts.minOf { it.start }
        val end = parts.maxOf { it.end }
        val nslc = parts[0].nslc
        val old = open[file.path] ?: library.recordingAt(file.path)
        val record = old?.copy(start = minOf(old.start, start), end = maxOf(old.end ?: end, end), status = "recording")
            ?: Recording(library.newId(), "continuous", file.path, start, end, listOf(nslc))
        open[file.path] = record
        library.save(record)
        // files of earlier hours are finished
        for ((path, other) in open.toMap()) {
            if (path != file.path && other.channels == record.channels && (other.end ?: 0.0) <= record.start) finish(path)
        }
    }

    private fun finish(path: String) {
        val record = open.remove(path) ?: return
        library.save(record.copy(status = "complete"))
    }

    fun close(minFreeMb: Int) {
        flush(minFreeMb)
        open.keys.toList().forEach { finish(it) }
    }

    fun forget(path: String) {
        covered.remove(path)
        open.remove(path)
        pending.removeAll { file(it).path == path }
    }

    fun isOpen(path: String) = path in open
}

/**
 * Continuous, event and manual recordings, as the desktop program keeps them. Use from one thread.
 * Data are appended as they arrive, so a crash loses at most the last few seconds.
 */
class Recorder(
    val root: File,
    private val library: Library,
    private var settings: RecordingSettings,
    private val wall: () -> Double = { System.currentTimeMillis() / 1000.0 },
) {
    private val rolling = Rolling(root, library)
    private val events = LinkedHashMap<Long, Active>()
    private var manual: Active? = null
    private var flushed = wall()

    var error: String? = null
        private set

    val manualRunning: Boolean get() = manual != null
    val eventsRunning: Int get() = events.size

    private fun guard(action: () -> Unit) {
        try {
            action()
        } catch (e: Exception) {
            error = e.message ?: e.javaClass.simpleName
        }
    }

    fun configure(new: RecordingSettings) {
        val stopped = settings.continuous && !new.continuous
        settings = new
        if (stopped) guard { rolling.close(settings.minFreeMb) }
    }

    fun add(segment: Segment) {
        if (settings.continuous) guard { rolling.add(segment) }
        for (active in all()) guard { active.add(listOf(segment)) }
    }

    private fun all() = events.values.toList() + listOfNotNull(manual)

    private fun start(kind: String, start: Double, eventId: Long?, snapshot: List<Segment>,
                      meta: Map<String, Any?>): Active {
        val folder = recordingFolder(root, start, kind)
        val map = LinkedHashMap<String, Any?>()
        map["kind"] = kind
        map["event_id"] = eventId
        map.putAll(meta)
        val active = Active(library.newId(), folder, map)
        folder.mkdirs()
        active.writeMeta()
        active.add(snapshot)
        active.flush()
        library.save(Recording(active.id, kind, folder.path, active.windowStart,
            channels = snapshot.map { it.nslc }.distinct().sorted(), eventId = eventId))
        return active
    }

    /** Returns the folder, or null when events are not being recorded. */
    fun startEvent(event: Detection, snapshot: List<Segment>, meta: Map<String, Any?>): File? {
        if (!settings.eventRecording || event.id in events) return null
        var folder: File? = null
        guard {
            val from = event.start - settings.preSeconds
            val active = start("event", event.start, event.id, snapshot, mapOf(
                "trigger_time" to Times.iso(event.start), "trigger_epoch" to event.start, "window_start" to from,
                "pre_trigger_seconds" to settings.preSeconds, "post_trigger_seconds" to settings.postSeconds) + meta)
            events[event.id] = active
            folder = active.folder
        }
        return folder
    }

    fun endEvent(event: Detection, details: Map<String, Any?>) {
        val active = events[event.id] ?: return
        guard { stopAt(active, (event.end ?: event.start) + settings.postSeconds, 20.0, details) }
    }

    private fun stopAt(active: Active, end: Double, grace: Double, details: Map<String, Any?>) {
        active.meta.putAll(details)
        active.meta["window_end"] = end
        active.writeMeta()
        active.deadline = end
        active.deadlineWall = wall() + maxOf(0.0, end - wall()) + grace
    }

    fun startManual(start: Double, meta: Map<String, Any?>) {
        if (manual != null) return
        guard { manual = start("manual", start, null, emptyList(), meta + ("window_start" to start)) }
    }

    fun stopManual(end: Double) {
        val active = manual ?: return
        guard {
            stopAt(active, end, 0.0, emptyMap())
            finish(active, "complete")
            manual = null
        }
    }

    private fun finish(active: Active, wanted: String) {
        active.flush()
        active.writeMeta()
        val (status, _, info) = finalize(active.folder, wanted)
        record(active.id, active.folder, status, info)
    }

    @Suppress("UNCHECKED_CAST")
    private fun record(id: Long, folder: File, status: String, info: Map<String, Any?>) {
        val eventId = (info["event_id"] as? Number)?.toLong()?.takeIf { library.event(it) != null }
        library.save(Recording(id, info["kind"] as? String ?: "event", folder.path, info["start_epoch"] as Double,
            info["end_epoch"] as Double, info["channels"] as List<String>, status, eventId))
        if (eventId != null) library.update(eventId) {
            it.copy(recordingStatus = status, recordingPath = folder.path)
        }
    }

    /** Call about once a second while data are expected. */
    fun tick() {
        val now = wall()
        for ((key, active) in events.toMap()) {
            if (active.due(now)) {
                events.remove(key)
                guard { finish(active, "complete") }
            }
        }
        if (now - flushed >= settings.flushSeconds) flush()
    }

    fun flush() {
        flushed = wall()
        guard {
            rolling.flush(settings.minFreeMb)
            error = null
        }
        for (active in all()) guard { active.flush() }
    }

    /** After a pause, recordings that are waiting for their last data get time to receive them. */
    fun resume() {
        for (active in events.values) if (active.deadline != null) active.deadlineWall = maxOf(active.deadlineWall, wall() + 20)
    }

    /** Finishes what an earlier run left open, and removes continuous data that are too old. */
    fun recover() {
        for (record in library.recordings()) {
            if (record.status != "recording" || rolling.isOpen(record.path) ||
                all().any { it.id == record.id }) continue
            val file = File(record.path)
            try {
                if (record.kind == "continuous") {
                    MiniSeedWriter.repair(file)
                    val segments = MiniSeed.read(file.readBytes())
                    library.save(record.copy(start = segments.minOf { it.start }, end = segments.maxOf { it.end },
                        status = "interrupted"))
                } else if (File(file, META).exists()) {
                    val (status, _, info) = finalize(file, "interrupted")
                    record(record.id, file, status, info)
                } else library.save(record.copy(status = "failed"))
            } catch (e: Exception) {
                library.save(record.copy(status = "failed"))
            }
        }
        applyRetention()
    }

    fun applyRetention() {
        if (settings.retentionDays <= 0) return
        val cutoff = wall() - settings.retentionDays * 86400.0
        for (record in library.recordings()) {
            if (record.kind == "continuous" && record.status != "recording" && (record.end ?: cutoff) < cutoff) {
                File(record.path).delete()
                rolling.forget(record.path)
                library.removeRecording(record.id)
            }
        }
    }

    /** Stops cleanly, keeping everything captured so far. */
    fun close() {
        guard { rolling.close(settings.minFreeMb) }
        for (active in events.values.toList()) {
            guard { finish(active, if (active.due(wall())) "complete" else "interrupted") }
        }
        events.clear()
        manual?.let { guard { stopAt(it, Double.MAX_VALUE, 0.0, emptyMap()); finish(it, "complete") } }
        manual = null
    }

    /** Deletes a recording, refusing anything outside the recordings folder or still being written. */
    fun delete(record: Recording) {
        val target = File(record.path).canonicalFile
        require(target.path.startsWith(root.canonicalPath + File.separator)) {
            "Refusing to delete files outside the recordings folder"
        }
        require(all().none { it.folder.canonicalFile == target }) { "This recording is still being written" }
        if (target.isDirectory) {
            require(File(target, INFO).exists() || File(target, META).exists()) { "Not a SeisStation recording folder" }
            if (!target.deleteRecursively()) throw IOException("some files could not be deleted")
        } else if (target.exists() && !target.delete()) throw IOException("the file could not be deleted")
        rolling.forget(record.path)
        library.removeRecording(record.id)
        record.eventId?.let { id -> library.update(id) { it.copy(recordingPath = "", recordingStatus = "none") } }
    }
}

/** The waveform data of a recording folder or file. */
fun loadRecording(path: File): List<Segment> {
    if (path.isDirectory) {
        for (name in listOf("waveform.mseed", PART)) {
            val file = File(path, name)
            if (file.exists() && file.length() >= MiniSeedWriter.RECORD_LENGTH) {
                val bytes = file.readBytes()
                return MiniSeed.read(bytes.copyOf(bytes.size - bytes.size % MiniSeedWriter.RECORD_LENGTH))
            }
        }
        val files = path.listFiles { f -> f.name.lowercase().endsWith(".sac") }.orEmpty().sorted()
        if (files.isNotEmpty()) return WaveFiles.read(files)
        throw IOException("this folder contains no waveform data")
    }
    if (!path.exists()) throw IOException("${path.name} no longer exists")
    return WaveFiles.read(path.readBytes())
}
