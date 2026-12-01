package net.seisstation.core

import java.io.File

/**
 * Everything done with your own station's data besides showing them: event detection and recording.
 * The order of work is the desktop program's. Use from one thread.
 */
class StationLog(
    private val folder: File,
    val library: Library,
    detector: DetectorConfig,
    recording: RecordingSettings,
    /** What is written next to a recording: where the station is and its sensitivities. */
    private val metadata: (Set<String>) -> Map<String, Any?> = { emptyMap() },
    private val onDetection: (DetectionKind, Detection) -> Unit = { _, _ -> },
    private val wall: () -> Double = { System.currentTimeMillis() / 1000.0 },
    clock: () -> Double = { System.nanoTime() / 1e9 },
    recordings: File = File(folder, "recordings"),
) {
    private var recording = recording
    val recorder = Recorder(recordings, library, recording, wall)
    private val detector = EventDetector(detector, clock, library::newId, ::detected)

    /** The newest data, for the part of an event recording from before the trigger. */
    private val recent = HashMap<String, ArrayDeque<Segment>>()

    /** How far detection had got in an earlier run: data sent again are not examined twice. */
    private val doneFile = File(folder, "processed.json")
    private val before: Map<String, Double>
    private val done = HashMap<String, Double>()

    val current: Detection? get() = detector.current

    init {
        before = runCatching {
            (Json.parse(doneFile.readText()) as Map<*, *>).entries.associate { it.key.toString() to it.value as Double }
        }.getOrDefault(emptyMap())
        done.putAll(before)
        recorder.recover()
        // a detection that was still open when the program stopped has an unknown end
        for (event in library.events()) {
            if (event.detection.end == null) {
                val end = library.recordingAt(event.detection.recordingPath)?.end
                library.update(event.detection.id) {
                    it.copy(end = maxOf(it.start, end ?: it.start), dataGap = true)
                }
            }
        }
    }

    fun add(segment: Segment) {
        if (segment.size == 0) return
        val queue = recent.getOrPut(segment.nslc) { ArrayDeque() }
        queue.addLast(segment)
        val keep = segment.end - recording.preSeconds - 120
        while (queue.size > 1 && queue.first().end < keep) queue.removeFirst()
        recorder.add(segment)
        val from = before[segment.nslc]
        val fresh = if (from == null) segment else segment.between(from - 0.5 / segment.rate, Double.POSITIVE_INFINITY)
        if (fresh.size > 0) {
            detector.process(fresh)
            done[segment.nslc] = maxOf(done[segment.nslc] ?: 0.0, fresh.end)
        }
    }

    private fun detected(kind: DetectionKind, found: Detection) {
        if (kind == DetectionKind.START) {
            library.save(found)
            val from = found.start - recording.preSeconds
            val snapshot = Segment.merge(recent.values.flatten().map { it.between(from, Double.POSITIVE_INFINITY) })
            val folder = recorder.startEvent(found, snapshot,
                metadata(snapshot.map { it.channel }.toSet()))
            if (folder != null) library.update(found.id) {
                it.copy(recordingPath = folder.path, recordingStatus = "recording")
            }
            onDetection(kind, library.event(found.id)!!.detection)
            return
        }
        // keep what you wrote about it and the state of its recording
        val stored = library.event(found.id)?.detection
        var event = if (stored == null) found else found.copy(review = stored.review, notes = stored.notes,
            recordingPath = stored.recordingPath, recordingStatus = stored.recordingStatus)
        // too short to count as an event: the data stay recorded but are marked
        if (kind == DetectionKind.CANCEL) event = event.copy(review = "short trigger")
        library.save(event)
        recorder.endEvent(event, mapOf("detection" to mapOf(
            "start_epoch" to event.start, "end_epoch" to event.end, "peak_amplitude_counts" to event.peakAmplitude,
            "peak_sta_lta" to event.peakRatio, "channels" to event.channels, "clipped" to event.clipped,
            "data_gap" to event.dataGap, "below_minimum_duration" to (kind == DetectionKind.CANCEL))))
        onDetection(kind, event)
    }

    fun configure(detectorConfig: DetectorConfig, recordingSettings: RecordingSettings) {
        if (detectorConfig != detector.config) detector.configure(detectorConfig)
        recording = recordingSettings
        recorder.configure(recordingSettings)
    }

    fun startManual() {
        val newest = recent.values.mapNotNull { it.lastOrNull()?.end }.maxOrNull()
        val now = wall()
        val start = if (newest != null && now - newest < 60) newest else now
        recorder.startManual(start, metadata(recent.values.mapNotNull { it.lastOrNull()?.channel }.toSet()))
    }

    fun stopManual() {
        val newest = recent.values.mapNotNull { it.lastOrNull()?.end }.maxOrNull()
        recorder.stopManual(newest ?: wall())
    }

    /** Call about once a second while connected. */
    fun tick() {
        detector.tick()
        recorder.tick()
    }

    /** Writes everything to storage, as before the program leaves the screen. */
    fun flush() {
        recorder.flush()
        writeAtomically(doneFile, JsonWriter.write(done))
    }

    /** Data are expected again after a pause. */
    fun resume() {
        detector.touch()
        recorder.resume()
    }

    /** The station changed: nothing of the old one continues. */
    fun close() {
        detector.finish()
        recorder.close()
        recent.clear()
        writeAtomically(doneFile, JsonWriter.write(done))
    }

    fun delete(event: LibraryEvent) {
        val d = event.detection
        require(detector.current?.id != d.id) { "This event is still in progress" }
        val record = library.recordingAt(d.recordingPath)
        if (record != null) recorder.delete(record)
        library.removeEvent(d.id)
    }
}
