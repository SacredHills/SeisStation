package net.seisstation.android.ui

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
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
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import net.seisstation.android.Engine
import net.seisstation.core.Recording
import net.seisstation.core.Sac
import net.seisstation.core.segments
import java.io.File

private fun title(r: Recording) = "${r.kind.replaceFirstChar { it.uppercase() }} ${localTime(r.start)}"

@Composable
fun RecordingsPage(engine: Engine, exporter: Exporter, modifier: Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val settings by engine.settings.collectAsState()
    val version by engine.logbook.version.collectAsState()
    val status by engine.logbook.status.collectAsState()
    var opened by rememberSaveable { mutableStateOf<Long?>(null) }
    var minutes by rememberSaveable { mutableStateOf("10") }
    var message by remember { mutableStateOf("") }
    var headers by remember { mutableStateOf<Pair<String, String>?>(null) }
    val all = remember(version) { engine.logbook.library.recordings() }

    fun inspect(name: String, bytes: () -> ByteArray) {
        scope.launch {
            try {
                val text = withContext(Dispatchers.IO) {
                    Sac.headers(bytes()).joinToString("\n") { (k, v) -> "%-10s %s".format(k, v) }
                }
                headers = name to text
            } catch (e: Exception) {
                message = "Not a readable SAC file: ${e.message}"
            }
        }
    }
    val safe = rememberSafe()
    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) {
            message = "Importing…"
            engine.logbook.import(context.applicationContext, uris) { message = it ?: "Imported." }
        }
    }
    val sacPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) inspect("SAC file") {
            context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                ?: throw java.io.IOException("it cannot be opened")
        }
    }

    headers?.let { (name, text) ->
        AlertDialog(
            onDismissRequest = { headers = null },
            confirmButton = { TextButton(onClick = { headers = null }) { Text("Close") } },
            title = { Text(name) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    Text(text, fontFamily = FontFamily.Monospace, fontSize = 13.sp)
                }
            },
        )
    }

    val selected = all.firstOrNull { it.id == opened }
    if (selected != null) {
        BackHandler { opened = null }
        RecordingDetail(engine, exporter, selected, modifier, { opened = null }, ::inspect)
        return
    }

    LazyColumn(modifier.imePadding().padding(horizontal = 12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Note("Continuous recording ${if (settings.recording.continuous) "on" else "off"} · manual " +
                    "${if (status.manual) "RECORDING" else "idle"} · ${status.events} event recording(s) active. " +
                    if (settings.background) "Recording continues in the background."
                    else "Data are recorded only while the app is on screen (see Settings, Recording).")
                status.error?.let { Text("⚠ $it", color = Color(0xFFEF4444)) }
                Button(onClick = { if (status.manual) engine.logbook.stopManual() else engine.logbook.startManual() },
                    enabled = status.manual || settings.shakeConfigured) {
                    Text(if (status.manual) "Stop manual recording" else "Start manual recording")
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Field("Last minutes", minutes, { minutes = it }, Modifier.weight(1f), number = true)
                    OutlinedButton(onClick = {
                        val wanted = minutes.replace(',', '.').toDoubleOrNull()
                        val store = engine.shake
                        val end = store.newest()
                        if (wanted == null || wanted <= 0) message = "Enter a number of minutes."
                        else if (end <= 0) message = "No data from your Shake yet."
                        else {
                            val parts = store.channels.value.flatMap { c ->
                                store.buffer(c)?.segments(store.code(c), end - wanted * 60, end + 1).orEmpty()
                            }
                            exporter.ask(parts, null)
                        }
                    }, modifier = Modifier.weight(2f)) { Text("Export from live data…") }
                }
                ChipRow {
                    OutlinedButton(onClick = { safe { importer.launch(arrayOf("*/*")) } }) { Text("Import files…") }
                    OutlinedButton(onClick = { safe { sacPicker.launch(arrayOf("*/*")) } }) { Text("Inspect SAC headers…") }
                }
                if (message.isNotEmpty()) Note(message)
                Note("Recordings are kept in ${engine.logbook.recordings.path}. Uninstalling the app removes them.")
                if (all.isEmpty()) Note("No recordings yet.")
            }
        }
        items(all, key = { it.id }) { r ->
            Column(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(8.dp))
                .clickable { opened = r.id }.padding(10.dp)) {
                Text(title(r), fontWeight = FontWeight.Bold)
                Text("%s · %s · %s".format(
                    r.end?.let { "%.1f s".format(it - r.start) } ?: "…",
                    r.channels.joinToString(", ") { it.substringAfterLast('.') }, r.status),
                    color = Muted, fontSize = 13.sp)
            }
        }
    }
}

@Composable
private fun RecordingDetail(engine: Engine, exporter: Exporter, record: Recording, modifier: Modifier,
                            back: () -> Unit, inspect: (String, () -> ByteArray) -> Unit) {
    val opener = rememberOpener(engine)
    var asking by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf("") }
    val file = File(record.path)
    val event = record.eventId?.let { engine.logbook.library.event(it) }
    Column(modifier.verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        TextButton(onClick = back) { Text("‹ All recordings") }
        Text(title(record), fontWeight = FontWeight.Bold, fontSize = 17.sp)
        Text("From ${net.seisstation.core.Times.display(record.start)}" +
            (record.end?.let { " to ${net.seisstation.core.Times.display(it)}" } ?: ""))
        Text("Channels: ${record.channels.joinToString(", ")}")
        Text("Status: ${record.status}")
        Note(record.path)
        RecordingButtons(engine, opener, exporter, record.path, title(record), originOf(event))
        val sacFiles = if (file.isDirectory)
            file.listFiles { f -> f.name.endsWith(".sac") }.orEmpty().sorted()
        else listOf(file).filter { it.name.lowercase().endsWith(".sac") }
        if (sacFiles.isNotEmpty()) {
            Heading("SAC headers")
            ChipRow {
                sacFiles.forEach { f -> OutlinedButton(onClick = { inspect(f.name) { f.readBytes() } }) { Text(f.name) } }
            }
        }
        if (event != null) OutlinedButton(onClick = {
            engine.openedEvent.value = event.detection.id
            engine.eventsPage.value = net.seisstation.android.EventsPage.DETECTIONS
        }) { Text("Show its detection") }
        Heading("Delete")
        OutlinedButton(onClick = { asking = true }) { Text("Delete this recording") }
        if (problem.isNotEmpty()) Text(problem, color = Color(0xFFEF4444))
    }
    if (asking) Confirm(
        if (record.kind == "import") "Remove this imported recording? The file you imported it from is not touched."
        else "Delete this recording and its files? This cannot be undone.",
        {
            asking = false
            engine.logbook.delete(record) { error -> if (error == null) back() else problem = error }
        },
        { asking = false },
    )
}
