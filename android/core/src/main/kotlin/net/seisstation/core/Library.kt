package net.seisstation.core

import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** One recording: continuous, manual, event or imported. */
data class Recording(
    val id: Long,
    val kind: String,
    val path: String,
    val start: Double,
    val end: Double? = null,
    val channels: List<String> = emptyList(),
    /** recording, complete, interrupted or failed */
    val status: String = "recording",
    val eventId: Long? = null,
)

/** A local detection and how it compares with the USGS catalogue. */
data class LibraryEvent(val detection: Detection, val matches: List<Match> = emptyList(), val searched: Boolean = false)

/** Writes a file so that it is never left half written. */
fun writeAtomically(file: File, text: String) {
    file.parentFile?.mkdirs()
    val temporary = File(file.path + ".tmp")
    FileOutputStream(temporary).use {
        it.write(text.toByteArray(Charsets.UTF_8))
        it.fd.sync()
    }
    Files.move(temporary.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING,
        StandardCopyOption.ATOMIC_MOVE)
}

/** The list of detections and recordings, kept in two JSON files. Safe to use from any thread. */
class Library(private val folder: File) {
    private val eventsFile = File(folder, "detections.json")
    private val recordingsFile = File(folder, "recordings.json")
    private val events = LinkedHashMap<Long, LibraryEvent>()
    private val recordings = LinkedHashMap<Long, Recording>()
    private var lastId = 0L

    /** Called after every change, on the thread that made it. */
    @Volatile var onChange: () -> Unit = {}

    /** A file that could not be read is kept under another name; this says so. */
    var problem: String? = null
        private set

    init {
        load(eventsFile) { readEvent(it)?.let { e -> events[e.detection.id] = e } }
        load(recordingsFile) { readRecording(it)?.let { r -> recordings[r.id] = r } }
        lastId = maxOf(events.keys.maxOrNull() ?: 0, recordings.keys.maxOrNull() ?: 0)
    }

    private fun load(file: File, add: (Map<*, *>) -> Unit) {
        if (!file.exists()) return
        try {
            val list = Json.parse(file.readText()) as? List<*> ?: throw JsonError("not a list")
            list.forEach { (it as? Map<*, *>)?.let(add) }
        } catch (e: Exception) {
            val kept = File(file.path + ".unreadable")
            file.renameTo(kept)
            problem = "${file.name} could not be read and was set aside as ${kept.name}"
        }
    }

    @Synchronized fun newId(): Long = ++lastId

    /** Newest first. */
    @Synchronized fun events(): List<LibraryEvent> = events.values.sortedByDescending { it.detection.start }
    @Synchronized fun event(id: Long): LibraryEvent? = events[id]
    @Synchronized fun recordings(): List<Recording> = recordings.values.sortedByDescending { it.start }
    @Synchronized fun recording(id: Long): Recording? = recordings[id]
    @Synchronized fun recordingAt(path: String): Recording? = recordings.values.firstOrNull { it.path == path }

    fun save(detection: Detection) {
        synchronized(this) {
            val old = events[detection.id]
            events[detection.id] = old?.copy(detection = detection) ?: LibraryEvent(detection)
            writeEvents()
        }
        onChange()
    }

    fun update(id: Long, change: (Detection) -> Detection) {
        synchronized(this) {
            val old = events[id] ?: return
            events[id] = old.copy(detection = change(old.detection))
            writeEvents()
        }
        onChange()
    }

    fun setMatches(id: Long, matches: List<Match>) {
        synchronized(this) {
            val old = events[id] ?: return
            events[id] = old.copy(matches = matches, searched = true)
            writeEvents()
        }
        onChange()
    }

    fun removeEvent(id: Long) {
        synchronized(this) {
            if (events.remove(id) == null) return
            writeEvents()
        }
        onChange()
    }

    fun save(recording: Recording) {
        synchronized(this) {
            if (recordings[recording.id] == recording) return
            recordings[recording.id] = recording
            writeRecordings()
        }
        onChange()
    }

    fun removeRecording(id: Long) {
        synchronized(this) {
            if (recordings.remove(id) == null) return
            writeRecordings()
        }
        onChange()
    }

    private fun writeEvents() = writeAtomically(eventsFile, JsonWriter.write(events.values.map { write(it) }))

    private fun writeRecordings() =
        writeAtomically(recordingsFile, JsonWriter.write(recordings.values.map { write(it) }))

    private fun write(e: LibraryEvent): Map<String, Any?> {
        val d = e.detection
        return mapOf(
            "id" to d.id, "nslc" to d.nslc, "start" to d.start, "end" to d.end, "peak_amplitude" to d.peakAmplitude,
            "peak_ratio" to d.peakRatio, "channels" to d.channels, "clipped" to d.clipped, "data_gap" to d.dataGap,
            "recording_path" to d.recordingPath, "recording_status" to d.recordingStatus, "review" to d.review,
            "notes" to d.notes, "searched" to e.searched,
            "matches" to e.matches.map { m ->
                val q = m.quake
                mapOf(
                    "category" to m.category, "score" to m.score, "distance_km" to m.distanceKm,
                    "predicted_p" to m.predictedP, "predicted_s" to m.predictedS, "explanation" to m.explanation,
                    "quake" to mapOf("id" to q.id, "time" to q.time, "latitude" to q.latitude,
                        "longitude" to q.longitude, "depth_km" to q.depthKm, "magnitude" to q.magnitude,
                        "place" to q.place, "url" to q.url, "type" to q.type, "tsunami" to q.tsunami,
                        "status" to q.status),
                )
            },
        )
    }

    private fun write(r: Recording): Map<String, Any?> = mapOf(
        "id" to r.id, "kind" to r.kind, "path" to r.path, "start" to r.start, "end" to r.end,
        "channels" to r.channels, "status" to r.status, "event_id" to r.eventId)

    private fun Map<*, *>.number(key: String) = this[key] as? Double
    private fun Map<*, *>.text(key: String) = this[key] as? String ?: ""
    private fun Map<*, *>.flag(key: String) = this[key] as? Boolean ?: false
    private fun Map<*, *>.texts(key: String) = (this[key] as? List<*>).orEmpty().filterIsInstance<String>()

    private fun readEvent(m: Map<*, *>): LibraryEvent? {
        val id = m.number("id")?.toLong() ?: return null
        val start = m.number("start") ?: return null
        val detection = Detection(id, m.text("nslc"), start, m.number("end"), m.number("peak_amplitude") ?: 0.0,
            m.number("peak_ratio") ?: 0.0, m.texts("channels"), m.flag("clipped"), m.flag("data_gap"),
            m.text("recording_path"), m.text("recording_status").ifEmpty { "none" },
            m.text("review").ifEmpty { "unreviewed" }, m.text("notes"))
        val matches = (m["matches"] as? List<*>).orEmpty().mapNotNull { readMatch(it as? Map<*, *>) }
        return LibraryEvent(detection, matches, m.flag("searched"))
    }

    private fun readMatch(m: Map<*, *>?): Match? {
        val q = m?.get("quake") as? Map<*, *> ?: return null
        val quake = Quake(q.text("id"), q.number("time") ?: return null, q.number("latitude") ?: return null,
            q.number("longitude") ?: return null, q.number("depth_km"), q.number("magnitude"), q.text("place"),
            q.text("url"), q.text("type"), q.flag("tsunami"), q.text("status"))
        return Match(quake, m.text("category"), m.number("score") ?: 0.0, m.number("distance_km") ?: 0.0,
            m.number("predicted_p") ?: 0.0, m.number("predicted_s"), m.text("explanation"))
    }

    private fun readRecording(m: Map<*, *>): Recording? {
        val id = m.number("id")?.toLong() ?: return null
        return Recording(id, m.text("kind"), m.text("path"), m.number("start") ?: return null, m.number("end"),
            m.texts("channels"), m.text("status"), m.number("event_id")?.toLong())
    }
}
