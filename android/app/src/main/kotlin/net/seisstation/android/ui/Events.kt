package net.seisstation.android.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import net.seisstation.android.Engine
import net.seisstation.android.EventsPage
import net.seisstation.android.Replay
import net.seisstation.android.ReplayView
import net.seisstation.core.Http
import net.seisstation.core.LibraryEvent
import net.seisstation.core.Match
import net.seisstation.core.Matcher
import net.seisstation.core.OriginInfo
import net.seisstation.core.Segment
import net.seisstation.core.UsgsDetails
import net.seisstation.core.loadRecording
import java.io.File

/** Detections on your own Shake, recordings, and listening to them. */
@Composable
fun EventsScreen(engine: Engine, modifier: Modifier = Modifier) {
    val page by engine.eventsPage.collectAsState()
    val replay by engine.replay.collectAsState()
    val exporter = rememberExporter(engine)
    val pages = rememberSaveableStateHolder()
    Column(modifier.fillMaxSize()) {
        val current = replay
        if (current != null) {
            ReplayScreen(engine, current, Modifier.fillMaxWidth().weight(1f))
        } else {
            if (!LocalFullScreen.current.on) PrimaryTabRow(selectedTabIndex = page.ordinal, containerColor = Panel) {
                EventsPage.entries.forEach { p ->
                    Tab(selected = page == p, onClick = { engine.eventsPage.value = p }, text = { Text(p.label) })
                }
            }
            val rest = Modifier.fillMaxWidth().weight(1f)
            pages.SaveableStateProvider(page.name) {
                when (page) {
                    EventsPage.DETECTIONS -> DetectionsPage(engine, exporter, rest)
                    EventsPage.RECORDINGS -> RecordingsPage(engine, exporter, rest)
                    EventsPage.AUDIO -> AudioPage(engine, rest)
                }
            }
        }
    }
    exporter.Dialogs()
}

/** Loads a stored recording off the screen's thread, and opens it where it was asked for. */
class Opener(private val engine: Engine, private val scope: CoroutineScope) {
    var message by mutableStateOf("")

    fun open(path: String, then: (List<Segment>) -> Unit) {
        if (path.isEmpty()) {
            message = "No recording is stored for this item."
            return
        }
        scope.launch {
            message = "Loading the recording…"
            try {
                val segments = withContext(Dispatchers.IO) { loadRecording(File(path)) }
                message = ""
                then(segments)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                message = "The recording could not be loaded: ${e.message}"
            } catch (e: OutOfMemoryError) {
                message = "The recording is too large to open on this device."
            }
        }
    }

    fun replay(path: String, title: String, view: ReplayView) =
        open(path) { engine.replay.value = Replay(title, it, view) }

    fun audio(path: String, title: String) = open(path) {
        engine.sound.stop()
        engine.audio.load(it, title)
        engine.eventsPage.value = EventsPage.AUDIO
    }
}

@Composable
fun rememberOpener(engine: Engine): Opener {
    val scope = rememberCoroutineScope()
    return remember(engine) { Opener(engine, scope) }
}

/** Waveform, spectrogram, drum, audio and export of one stored recording. */
@Composable
fun RecordingButtons(engine: Engine, opener: Opener, exporter: Exporter, path: String, title: String,
                     origin: OriginInfo?) {
    ChipRow {
        ReplayView.entries.forEach { view ->
            OutlinedButton(onClick = { opener.replay(path, title, view) }) {
                Text(if (view == ReplayView.DRUM) "Drum replay" else view.label)
            }
        }
        OutlinedButton(onClick = { opener.audio(path, title) }) { Text("Audio") }
        OutlinedButton(onClick = { opener.open(path) { exporter.ask(it, origin) } }) { Text("Export…") }
    }
    if (opener.message.isNotEmpty()) Note(opener.message)
}

@Composable
fun Confirm(question: String, onYes: () -> Unit, onNo: () -> Unit) {
    AlertDialog(
        onDismissRequest = onNo, text = { Text(question) },
        confirmButton = { TextButton(onClick = onYes) { Text("Delete") } },
        dismissButton = { TextButton(onClick = onNo) { Text("Cancel") } },
    )
}

fun originOf(event: LibraryEvent?): OriginInfo? = event?.matches?.firstOrNull()?.quake?.let {
    OriginInfo(it.id, it.time, it.latitude, it.longitude, it.depthKm, it.magnitude)
}

private val periods = listOf("All" to 0, "24 h" to 1, "7 days" to 7, "30 days" to 30)

@Composable
private fun DetectionsPage(engine: Engine, exporter: Exporter, modifier: Modifier) {
    val settings by engine.settings.collectAsState()
    val version by engine.logbook.version.collectAsState()
    val opened by engine.openedEvent.collectAsState()
    val link by engine.shakeStatus.collectAsState()
    var days by rememberSaveable { mutableStateOf(0) }
    var channel by rememberSaveable { mutableStateOf("") }
    var minimum by rememberSaveable { mutableStateOf("") }
    var search by rememberSaveable { mutableStateOf("") }
    val all = remember(version) { engine.logbook.library.events() }

    val selected = all.firstOrNull { it.detection.id == opened }
    if (selected != null) {
        BackHandler { engine.openedEvent.value = null }
        DetectionDetail(engine, exporter, selected, modifier)
        return
    }

    val since = if (days == 0) 0.0 else System.currentTimeMillis() / 1000.0 - days * 86400.0
    val ratio = minimum.replace(',', '.').toDoubleOrNull()
    val shown = all.filter { e ->
        val d = e.detection
        d.start >= since && (channel.isEmpty() || d.channels.any { it.endsWith(".$channel") }) &&
            (ratio == null || d.peakRatio >= ratio) &&
            (search.isBlank() || (listOf(d.notes, d.nslc, d.review) + e.matches.map { it.quake.place })
                .any { it.contains(search.trim(), ignoreCase = true) })
    }
    val channels = remember(version) {
        all.flatMap { it.detection.channels }.map { it.substringAfterLast('.') }.distinct().sorted()
    }
    LazyColumn(modifier.imePadding().padding(horizontal = 12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item {
            Column {
                Note(when {
                    !settings.detector.enabled -> "Event detection is off (Settings, Detection)."
                    !settings.shakeConfigured -> "Set up your Shake in Settings to detect events."
                    else -> "Detecting on your Shake (${settings.detector.channels}): ${link.message}. " +
                        if (settings.background) "It continues in the background."
                        else "Only while the app is on screen (see Settings, Recording)."
                })
                engine.logbook.library.problem?.let { Note(it) }
                ChipRow { periods.forEach { (label, d) -> Chip(label, days == d) { days = d } } }
                if (channels.size > 1) ChipRow {
                    Chip("Every channel", channel.isEmpty()) { channel = "" }
                    channels.forEach { c -> Chip(c, channel == c) { channel = c } }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Field("Search notes and places", search, { search = it }, Modifier.weight(2f))
                    Field("Min STA/LTA", minimum, { minimum = it }, Modifier.weight(1f), number = true)
                }
                if (shown.isEmpty()) Note(if (all.isEmpty()) "No detections yet." else "None match these filters.")
            }
        }
        items(shown, key = { it.detection.id }) { e ->
            val d = e.detection
            Column(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(8.dp))
                .clickable { engine.openedEvent.value = d.id }.padding(10.dp)) {
                Text(localTime(d.start) + "   " + (d.duration?.let { "%.1f s".format(it) } ?: "in progress"),
                    fontWeight = FontWeight.Bold)
                Text("%s · %,.0f counts · STA/LTA %.1f".format(
                    d.channels.joinToString(", ") { it.substringAfterLast('.') }, d.peakAmplitude, d.peakRatio),
                    color = Muted, fontSize = 13.sp)
                val best = e.matches.firstOrNull()
                Text(when {
                    best != null -> "${best.category}: ${describe(best)}"
                    e.searched -> Matcher.NONE
                    else -> "Not compared with USGS"
                }, fontSize = 13.sp, color = if (best != null) Accent else Muted)
                Text("Review: ${d.review} · recording: ${d.recordingStatus}", color = Muted, fontSize = 12.sp)
            }
        }
    }
}

private fun describe(m: Match): String =
    (m.quake.magnitude?.let { "M %.1f".format(it) } ?: "M ?") + " " + m.quake.place

@Composable
private fun DetectionDetail(engine: Engine, exporter: Exporter, event: LibraryEvent, modifier: Modifier) {
    val d = event.detection
    val searching by engine.logbook.searching.collectAsState()
    val opener = rememberOpener(engine)
    val browser = rememberSafeUriHandler()
    var review by rememberSaveable(d.id) { mutableStateOf(d.review) }
    var notes by rememberSaveable(d.id) { mutableStateOf(d.notes) }
    var asking by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf("") }
    var info by remember { mutableStateOf<Match?>(null) }
    fun save() = engine.logbook.library.update(d.id) { it.copy(review = review, notes = notes) }

    Column(modifier.imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        TextButton(onClick = { save(); engine.openedEvent.value = null }) { Text("‹ All detections") }
        Note("Local detection. It is not a confirmed earthquake and has no magnitude.")
        for ((name, value) in listOf(
            "Start" to "${localTime(d.start)} (${net.seisstation.core.Times.display(d.start)})",
            "Duration" to (d.duration?.let { "%.1f s".format(it) } ?: "in progress"),
            "Trigger channel" to d.nslc,
            "Channels" to d.channels.joinToString(", ").ifEmpty { d.nslc },
            "Peak amplitude" to "%,.0f counts".format(d.peakAmplitude),
            "Peak STA/LTA" to "%.2f".format(d.peakRatio),
            "Quality" to listOfNotNull("clipped".takeIf { d.clipped }, "data gap".takeIf { d.dataGap })
                .joinToString(", ").ifEmpty { "no problems noted" },
            "Recording" to d.recordingStatus,
        )) Row {
            Text(name, color = Muted, modifier = Modifier.weight(1f))
            Text(value, modifier = Modifier.weight(2f))
        }
        RecordingButtons(engine, opener, exporter, d.recordingPath, "Detection ${localTime(d.start)}",
            originOf(event))

        Heading("Your review")
        ChipRow {
            listOf("unreviewed", "confirmed", "noise", "short trigger").forEach { r ->
                Chip(r, review == r) { review = r; save() }
            }
        }
        OutlinedTextField(notes, { notes = it }, label = { Text("Notes") }, modifier = Modifier.fillMaxWidth())
        Button(onClick = { save() }) { Text("Save review") }

        Heading("Comparison with the USGS catalogue")
        Note("Automatic and unconfirmed.")
        if (event.matches.isEmpty()) Text(
            if (event.searched) "${Matcher.NONE}. The local detection is kept regardless."
            else "Not compared yet.")
        event.matches.forEach { m ->
            Column(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(8.dp)).padding(10.dp)) {
                Text("${m.category} — ${describe(m)}", fontWeight = FontWeight.Bold)
                Text("${localTime(m.quake.time)}, %,.0f km away".format(m.distanceKm), color = Muted,
                    fontSize = 13.sp)
                Text(m.explanation, color = Muted, fontSize = 13.sp)
                ChipRow {
                    TextButton(onClick = { info = m }) { Text("USGS information") }
                    if (m.quake.url.startsWith("https://"))
                        TextButton(onClick = { browser.openUri(m.quake.url) }) { Text("USGS event page") }
                }
            }
        }
        searching[d.id]?.takeIf { it.isNotEmpty() }?.let { Note(it) }
        OutlinedButton(onClick = { engine.logbook.match(d.id, query = true) }, enabled = d.end != null) {
            Text("Search USGS again")
        }

        Heading("Delete")
        OutlinedButton(onClick = { asking = true }) { Text("Delete this detection") }
        if (problem.isNotEmpty()) Text(problem, color = Color(0xFFEF4444))
    }
    if (asking) Confirm("Delete this detection and its recording? This cannot be undone.", {
        asking = false
        engine.logbook.delete(event) { error ->
            if (error == null) engine.openedEvent.value = null else problem = error
        }
    }, { asking = false })
    info?.let { UsgsInformation(it) { info = null } }
}

/** What USGS says about one earthquake, with its products on request. */
@Composable
private fun UsgsInformation(match: Match, onClose: () -> Unit) {
    val q = match.quake
    val browser = rememberSafeUriHandler()
    val scope = rememberCoroutineScope()
    var details by remember { mutableStateOf<UsgsDetails?>(null) }
    var message by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onClose,
        confirmButton = { TextButton(onClick = onClose) { Text("Close") } },
        title = { Text("USGS earthquake") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                for ((name, value) in listOf(
                    "Location" to q.place.ifEmpty { "not provided" },
                    "Origin time" to net.seisstation.core.Times.display(q.time),
                    "Magnitude" to (q.magnitude?.let { "%.1f".format(it) } ?: "not provided"),
                    "Depth" to (q.depthKm?.let { "%.1f km".format(it) } ?: "not provided"),
                    "Coordinates" to "%.3f°, %.3f°".format(q.latitude, q.longitude),
                    "Distance from you" to "%,.0f km".format(match.distanceKm),
                    "Type" to q.type,
                    "Review status" to q.status.ifEmpty { "not provided" },
                    "Tsunami flag" to if (q.tsunami) "set (see official sources)" else "not set",
                    "USGS id" to q.id,
                )) Text("$name: $value", fontSize = 14.sp)
                details?.let { found ->
                    Text("Products: ${found.products.joinToString(", ").ifEmpty { "none" }}", fontSize = 14.sp)
                    found.maxIntensity?.let { Text("ShakeMap maximum intensity (MMI): $it", fontSize = 14.sp) }
                    found.felt?.let { Text("“Did You Feel It?” responses: $it", fontSize = 14.sp) }
                    found.shakeMapPage?.let { page ->
                        TextButton(onClick = { browser.openUri(page) }) { Text("ShakeMap page") }
                    }
                    found.shakeMapImage?.let { image ->
                        TextButton(onClick = { browser.openUri(image) }) { Text("ShakeMap intensity image") }
                    }
                    if (found.shakeMapPage == null) Text("No ShakeMap is available.", fontSize = 14.sp)
                }
                if (message.isNotEmpty()) Note(message)
                OutlinedButton(onClick = {
                    message = "Loading…"
                    scope.launch {
                        try {
                            details = withContext(Dispatchers.IO) {
                                UsgsDetails.parse(Http.get(UsgsDetails.url(q.id), 30_000))
                            }
                            message = ""
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            message = "Products are unavailable: ${e.message}"
                        }
                    }
                }) { Text("Load products") }
            }
        },
    )
}
