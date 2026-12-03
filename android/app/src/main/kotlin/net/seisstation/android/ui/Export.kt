package net.seisstation.android.ui

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import net.seisstation.android.Engine
import net.seisstation.core.Csv
import net.seisstation.core.MiniSeedWriter
import net.seisstation.core.OriginInfo
import net.seisstation.core.Sac
import net.seisstation.core.Segment
import net.seisstation.core.StationInfo
import net.seisstation.core.Times

private enum class Format(val label: String, val suffix: String) {
    SAC("SAC (one file per channel)", "sac"), MSEED("miniSEED", "mseed"), CSV("CSV", "csv")
}

private class Request(val segments: List<Segment>, val origin: OriginInfo?) {
    val start = segments.minOf { it.start }
    val end = segments.maxOf { it.end }
}

/** Writes chosen data to files or a folder that you pick. */
class Exporter(private val engine: Engine, private val context: Context, private val scope: CoroutineScope) {
    private var request by mutableStateOf<Request?>(null)
    private var message by mutableStateOf("")
    private var chosen: List<Segment> = emptyList()
    private var origin: OriginInfo? = null

    /** Set by [Dialogs]: open the system's file or folder picker. */
    private var pickFile: (String) -> Unit = {}
    private var pickFolder: () -> Unit = {}

    fun ask(segments: List<Segment>, quake: OriginInfo?) {
        if (segments.none { it.size > 0 }) message = "There is no data to export."
        else request = Request(segments.filter { it.size > 0 }, quake)
    }

    private fun write(action: () -> String) {
        scope.launch {
            message = "Writing…"
            message = try {
                withContext(Dispatchers.IO) { action() }
            } catch (e: Exception) {
                "Export failed: ${e.message}"
            } catch (e: OutOfMemoryError) {
                "Export failed: the selection is too large for this device."
            }
        }
    }

    private fun toFile(uri: Uri, format: Format) = write {
        val out = context.contentResolver.openOutputStream(uri, "wt") ?: error("the file cannot be written")
        out.use {
            if (format == Format.CSV) Csv.write(chosen, it) else it.write(MiniSeedWriter.encode(chosen))
        }
        "Export complete."
    }

    private fun toFolder(tree: Uri) = write {
        val settings = engine.settings.value
        val station = StationInfo(settings.home?.latitude, settings.home?.longitude)
        val folder = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
        val stamp = Times.format(chosen.minOf { it.start }, "yyyyMMdd_HHmmss")
        val written = ArrayList<String>()
        for ((name, segment) in Sac.names(Segment.merge(chosen))) {
            val file = DocumentsContract.createDocument(context.contentResolver, folder, "application/octet-stream",
                "${stamp}_$name.sac") ?: error("a file cannot be created in that folder")
            val bytes = Sac.encode(segment, station, origin, engine.logbook.sensitivity(segment.channel))
            context.contentResolver.openOutputStream(file, "wt")?.use { it.write(bytes) }
                ?: error("a file cannot be written")
            written.add("${stamp}_$name.sac")
        }
        "Written: " + written.joinToString(", ")
    }

    @Composable
    fun Dialogs() {
        var format by remember { mutableStateOf(Format.SAC) }
        val safe = rememberSafe()
        val file = rememberLauncherForActivityResult(
            ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
            if (uri != null) toFile(uri, format)
        }
        val folder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) toFolder(uri)
        }
        pickFile = { safe { file.launch(it) } }
        pickFolder = { safe { folder.launch(null) } }

        val current = request
        if (current != null) {
            val length = current.end - current.start
            var from by remember(current) { mutableStateOf("0") }
            var to by remember(current) { mutableStateOf("%.2f".format(java.util.Locale.ROOT, length)) }
            val names = remember(current) { current.segments.map { it.nslc }.distinct().sorted() }
            var left by remember(current) { mutableStateOf(emptySet<String>()) }
            var problem by remember(current) { mutableStateOf("") }
            AlertDialog(
                onDismissRequest = { request = null },
                title = { Text("Export waveform data") },
                text = {
                    Column(Modifier.verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Note("Available: ${Times.iso(current.start)} to ${Times.iso(current.end)}")
                        Format.entries.forEach { f -> Chip(f.label, format == f) { format = f } }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Field("From (s)", from, { from = it }, Modifier.weight(1f), number = true)
                            Field("To (s)", to, { to = it }, Modifier.weight(1f), number = true)
                        }
                        names.forEach { n ->
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Checkbox(n !in left, { on -> left = if (on) left - n else left + n })
                                Text(n)
                            }
                        }
                        if (problem.isNotEmpty()) Note(problem)
                    }
                },
                confirmButton = {
                    TextButton(onClick = {
                        val a = from.replace(',', '.').toDoubleOrNull()
                        val b = to.replace(',', '.').toDoubleOrNull()
                        if (a == null || b == null || b <= a) problem = "Enter a start and a later end, in seconds."
                        else {
                            // the end as shown means all of it
                            val until = if (kotlin.math.abs(b - length) < 0.006) current.end + 1
                            else current.start + b
                            chosen = Segment.merge(current.segments.filter { it.nslc !in left }
                                .map { it.between(current.start + a, until) }.filter { it.size > 0 })
                            origin = current.origin
                            if (chosen.isEmpty()) problem = "The selection contains no data."
                            else {
                                request = null
                                if (format == Format.SAC) pickFolder()
                                else pickFile("waveform_" + Times.format(chosen.minOf { it.start },
                                    "yyyyMMdd_HHmmss") + "." + format.suffix)
                            }
                        }
                    }) { Text(if (format == Format.SAC) "Choose folder" else "Choose file") }
                },
                dismissButton = { TextButton(onClick = { request = null }) { Text("Cancel") } },
            )
        }
        if (message.isNotEmpty() && message != "Writing…") AlertDialog(
            onDismissRequest = { message = "" },
            text = { Text(message) },
            confirmButton = { TextButton(onClick = { message = "" }) { Text("OK") } },
        )
    }
}

@Composable
fun rememberExporter(engine: Engine): Exporter {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    return remember(engine) { Exporter(engine, context, scope) }
}
