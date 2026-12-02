package net.seisstation.android

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import net.seisstation.core.Calibration
import net.seisstation.core.Detection
import net.seisstation.core.DetectionKind
import net.seisstation.core.Home
import net.seisstation.core.Http
import net.seisstation.core.Library
import net.seisstation.core.LibraryEvent
import net.seisstation.core.Matcher
import net.seisstation.core.Quake
import net.seisstation.core.Recording
import net.seisstation.core.Segment
import net.seisstation.core.StationLog
import net.seisstation.core.Usgs
import net.seisstation.core.WaveFiles
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

data class RecorderStatus(val manual: Boolean = false, val events: Int = 0, val error: String? = null)

/** How long after a detection new catalogue entries are still compared with it. */
private const val REMATCH_AGE = 6 * 3600.0

/**
 * Your own station's detections and recordings. All work on them happens on one thread of its own, so that
 * writing to storage never holds up the screen.
 */
class Logbook(context: Context, private val settings: () -> Settings) {
    private val thread = Executors.newSingleThreadExecutor { Thread(it, "station-log") }.asCoroutineDispatcher()
    private val scope = CoroutineScope(SupervisorJob() + thread)
    private val network = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val data = File(context.filesDir, "log")

    /** Where recordings are kept: the app's own folder, which is removed if the app is uninstalled. */
    val recordings = File(context.getExternalFilesDir(null) ?: context.filesDir, "recordings")
    private val imports = File(recordings.parentFile, "imports")

    val library by lazy { Library(data) }

    private val mutableVersion = MutableStateFlow(0)
    /** Counts changes to the lists of detections and recordings. */
    val version: StateFlow<Int> = mutableVersion.asStateFlow()
    val status = MutableStateFlow(RecorderStatus())

    /** What to say about the last comparison with USGS of each detection. */
    val searching = MutableStateFlow<Map<Long, String>>(emptyMap())

    /** Catalogue earthquakes seen so far, from the feed and from searches. */
    private val catalogue = ConcurrentHashMap<String, Quake>()

    private var opened: StationLog? = null
    private var ticking: Job? = null

    private fun log(): StationLog = opened ?: run {
        library.onChange = { mutableVersion.update { it + 1 } }
        val s = settings()
        StationLog(data, library, s.detector, s.recording, ::metadata, ::detected, recordings = recordings)
            .also { opened = it; mutableVersion.update { n -> n + 1 }; report(it) }
    }

    private fun work(action: (StationLog) -> Unit) {
        scope.launch {
            try {
                val log = log()
                action(log)
                report(log)
            } catch (e: Exception) {
                status.update { it.copy(error = e.message ?: e.javaClass.simpleName) }
            }
        }
    }

    private fun report(log: StationLog) {
        status.value = RecorderStatus(log.recorder.manualRunning, log.recorder.eventsRunning, log.recorder.error)
    }

    /** Reads the saved lists, and finishes recordings that an earlier run left open. */
    fun open() = work {}

    fun add(segment: Segment) = work { it.add(segment) }

    /** Data are expected from now on. */
    fun start() {
        if (ticking != null) return
        work { it.resume() }
        ticking = scope.launch {
            while (isActive) {
                delay(1000)
                work { it.tick() }
            }
        }
    }

    /** No more data for now: everything so far is written to storage. */
    fun pause() {
        ticking?.cancel()
        ticking = null
        work { it.flush() }
    }

    fun configure() = work { val s = settings(); it.configure(s.detector, s.recording) }

    /** Another station from here on. */
    fun stationChanged() = work { it.close() }

    fun startManual() = work { it.startManual() }
    fun stopManual() = work { it.stopManual() }

    /** The nominal counts per SI unit of a channel on your Shake model, or null when it is not known. */
    fun sensitivity(channel: String): Double? {
        val model = Calibration.MODELS.firstOrNull { it.first == settings().shakeModel }?.second ?: return null
        // the letters of a channel code say what it measures
        return when {
            channel.endsWith("DF") -> model.third
            channel.getOrNull(1) == 'N' -> model.second
            channel.getOrNull(1) == 'H' -> model.first
            else -> null
        }
    }

    private fun metadata(channels: Set<String>): Map<String, Any?> {
        val s = settings()
        return mapOf(
            "station" to mapOf("latitude" to s.home?.latitude, "longitude" to s.home?.longitude,
                "elevation_m" to null, "model" to s.shakeModel),
            "sensitivities" to channels.associateWith { sensitivity(it) },
            "sensitivity_note" to "nominal values in counts per SI unit; samples are raw counts",
        )
    }

    /** Called for each start and end of a detection, on the logbook's thread. */
    var onDetection: (DetectionKind, Detection) -> Unit = { _, _ -> }

    private fun detected(kind: DetectionKind, event: Detection) {
        onDetection(kind, event)
        if (kind == DetectionKind.END && settings().matchEvents) match(event.id, query = true)
    }

    /** Compares a detection with the USGS catalogue; [query] asks USGS for its time span first. */
    fun match(id: Long, query: Boolean) {
        network.launch {
            val event = library.event(id) ?: return@launch
            val s = settings()
            val home: Home? = s.home
            if (home == null) {
                say(id, "Set your home location in Settings to compare with the USGS catalogue.")
                return@launch
            }
            var problem = ""
            if (query) {
                say(id, "Searching USGS…")
                try {
                    Usgs.parse(Http.get(Matcher.queryUrl(event.detection.start, s.matching), 30_000))
                        .forEach { catalogue[it.id] = it }
                } catch (e: Exception) {
                    problem = "USGS could not be reached (${e.message}); compared with the earthquakes already seen."
                }
            }
            val known = HashMap<String, Quake>()
            library.event(id)?.matches?.forEach { known[it.quake.id] = it.quake }
            known.putAll(catalogue)
            val found = Matcher.match(event.detection.start, home, known.values.toList(), s.matching)
            // nothing is concluded from a search that could not be made
            if (problem.isEmpty() || found.isNotEmpty()) library.setMatches(id, found)
            say(id, problem)
        }
    }

    private fun say(id: Long, text: String) = searching.update { it + (id to text) }

    /** The feed has new entries. Catalogue entries usually appear minutes after a detection. */
    fun catalogueUpdated(quakes: List<Quake>) {
        var changed = false
        for (q in quakes) if (catalogue.put(q.id, q) != q) changed = true
        if (!changed || !settings().matchEvents) return
        work {
            val since = System.currentTimeMillis() / 1000.0 - REMATCH_AGE
            library.events().filter { e -> e.detection.start >= since && e.detection.end != null }.take(50)
                .forEach { e -> match(e.detection.id, query = false) }
        }
    }

    /** [done] receives null, or why it could not be done; it is called on the main thread. */
    private fun answer(done: (String?) -> Unit, action: (StationLog) -> Unit) {
        scope.launch {
            val problem = try {
                val log = log()
                action(log)
                report(log)
                null
            } catch (e: Exception) {
                e.message ?: e.javaClass.simpleName
            }
            withContext(Dispatchers.Main) { done(problem) }
        }
    }

    fun delete(event: LibraryEvent, done: (String?) -> Unit) = answer(done) { it.delete(event) }

    fun delete(record: Recording, done: (String?) -> Unit) = answer(done) { log ->
        if (record.kind == "import") {
            // only the copy this app made; the file you chose is left alone
            val file = File(record.path)
            if (file.parentFile?.canonicalFile == imports.canonicalFile) file.delete()
            library.removeRecording(record.id)
        } else log.recorder.delete(record)
    }

    /** Copies chosen files into the app and lists them. Calls [done] with a line about each failure. */
    fun import(context: Context, uris: List<Uri>, done: (String?) -> Unit) {
        scope.launch {
            val problems = ArrayList<String>()
            log()
            for (uri in uris) {
                val name = displayName(context, uri)
                try {
                    val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                        ?: throw java.io.IOException("it cannot be opened")
                    val segments = WaveFiles.read(bytes)
                    imports.mkdirs()
                    var file = File(imports, name)
                    var n = 2
                    while (file.exists()) file = File(imports, "${n++}_$name")
                    file.writeBytes(bytes)
                    library.save(Recording(library.newId(), "import", file.path, segments.minOf { it.start },
                        segments.maxOf { it.end }, segments.map { it.nslc }.distinct().sorted(), "complete"))
                } catch (e: Exception) {
                    problems.add("$name: ${e.message}")
                } catch (e: OutOfMemoryError) {
                    problems.add("$name: too large to open")
                }
            }
            withContext(Dispatchers.Main) {
                done(if (problems.isEmpty()) null
                else "Some files could not be imported:\n" + problems.joinToString("\n"))
            }
        }
    }
}

/** The name a chosen document goes by, made safe to use as a file name. */
fun displayName(context: Context, uri: Uri): String {
    val name = runCatching {
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        }
    }.getOrNull() ?: uri.lastPathSegment ?: "waveform"
    return name.replace(Regex("[^A-Za-z0-9._-]"), "_").takeLast(80).trimStart('.').ifEmpty { "waveform" }
}
