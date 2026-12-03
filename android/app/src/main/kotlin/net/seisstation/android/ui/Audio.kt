package net.seisstation.android.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import net.seisstation.android.Engine
import net.seisstation.android.PlayState
import net.seisstation.android.displayName
import net.seisstation.core.AudioSettings
import net.seisstation.core.Envelope
import net.seisstation.core.Sonifier
import net.seisstation.core.Times
import net.seisstation.core.WaveFiles
import net.seisstation.core.Wav

const val DISCLAIMER = "Sonification: recorded ground-motion data played faster so that it becomes audible. " +
    "This is not a microphone recording of an earthquake."

private val outputRates = listOf(22050, 44100, 48000)
private val playbackRates = listOf(0, 32000, 22050, 16000, 11025, 8000, 5512, 4000)

private fun plain(value: Double) = if (value == value.toLong().toDouble()) value.toLong().toString() else "$value"

@Composable
fun AudioPage(engine: Engine, modifier: Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val settings by engine.settings.collectAsState()
    val audio = settings.audio
    val data = engine.audio
    val player = engine.sound
    val state by player.state.collectAsState()
    var position by remember { mutableFloatStateOf(player.position()) }
    var note by remember { mutableStateOf("") }

    val safe = rememberSafe()
    val loader = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) scope.launch {
            try {
                val (segments, names) = withContext(Dispatchers.IO) {
                    val parts = uris.flatMap { uri ->
                        WaveFiles.read(context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                            ?: throw java.io.IOException("a file cannot be opened"))
                    }
                    net.seisstation.core.Segment.merge(parts) to uris.joinToString(", ") { displayName(context, it) }
                }
                player.stop()
                data.load(segments, names)
                note = ""
            } catch (e: Exception) {
                note = "Could not load: ${e.message}"
            } catch (e: OutOfMemoryError) {
                note = "Could not load: too large for this device."
            }
        }
    }
    val saver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("audio/wav")) { uri ->
        val samples = data.samples
        if (uri != null && samples != null) scope.launch {
            note = try {
                withContext(Dispatchers.IO) {
                    context.contentResolver.openOutputStream(uri, "wt")?.use { Wav.write(samples, audio.sampleRate, it) }
                        ?: throw java.io.IOException("the file cannot be written")
                }
                "WAV file written."
            } catch (e: Exception) {
                "Could not write the file: ${e.message}"
            }
        }
    }

    // the sound is made again only when the data or a setting that shapes it changes
    val wanted: Any = listOf(System.identityHashCode(data.segments), data.channel, audio.copy(loop = false))
    LaunchedEffect(wanted) {
        if (data.segments.isEmpty() || data.made == wanted) return@LaunchedEffect
        player.stop()
        data.samples = null
        data.message = "Generating audio…"
        val chosen = data.segments.filter { it.nslc == data.channel }
        try {
            val samples = withContext(Dispatchers.Default) { Sonifier.sonify(chosen, audio) }
            player.load(samples, audio.sampleRate)
            data.samples = samples
            data.made = wanted
            var text = "%.2f s of audio at %s× time compression".format(player.duration, plain(audio.speed))
            if (audio.slow > 1) text += ", then %.3g× slower and lower (%d samples/s)".format(audio.slow,
                audio.playbackRate)
            data.message = text
        } catch (e: IllegalArgumentException) {
            data.message = "Cannot create audio: ${e.message}"
        } catch (e: OutOfMemoryError) {
            data.message = "Cannot create audio: too long for this device. Increase the time compression."
        }
    }
    LaunchedEffect(audio.loop) { player.loop = audio.loop }
    LaunchedEffect(state, data.samples) {
        do {
            player.check()
            position = player.position()
            delay(50)
        } while (player.state.value == PlayState.PLAYING)
        position = player.position()
    }

    Column(modifier.imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(DISCLAIMER)
        OutlinedButton(onClick = { safe { loader.launch(arrayOf("*/*")) } }) { Text("Load SAC / miniSEED file…") }
        if (data.segments.isEmpty()) Note("No data loaded. Load a file, or choose “Audio” on a detection or recording.")
        else {
            val start = data.segments.minOf { it.start }
            val end = data.segments.maxOf { it.end }
            Note("${data.label}: ${Times.iso(start)} to ${Times.iso(end)} (%.1f s of ground motion)".format(end - start))
            ChipRow {
                data.segments.map { it.nslc }.distinct().sorted().forEach { n ->
                    Chip(n, data.channel == n) { data.channel = n }
                }
            }
        }
        val samples = data.samples
        val envelope = remember(samples) { samples?.let { Envelope.of(it, 0, it.size, 600) } }
        Canvas(Modifier.fillMaxWidth().height(140.dp).background(Panel).clipToBounds()
            .semantics { contentDescription = "Audio waveform" }) {
            if (envelope == null) return@Canvas
            val middle = size.height / 2
            for (c in envelope.low.indices) {
                if (envelope.low[c].isNaN()) continue
                val x = (c + 0.5f) * size.width / envelope.low.size
                drawLine(Accent, Offset(x, middle - envelope.high[c] * middle),
                    Offset(x, middle - envelope.low[c] * middle + 1f), size.width / envelope.low.size)
            }
            drawLine(Color.White, Offset(position * size.width, 0f), Offset(position * size.width, size.height), 3f)
        }
        Slider(position.coerceIn(0f, 1f), { position = it; player.seek(it) }, enabled = samples != null,
            modifier = Modifier.semantics { contentDescription = "Audio position" })
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                if (state == PlayState.PLAYING) player.pause()
                else if (!player.play()) note = player.problem ?: "Playback failed."
            }, enabled = samples != null) { Text(if (state == PlayState.PLAYING) "Pause" else "Play") }
            OutlinedButton(onClick = { player.stop() }, enabled = samples != null) { Text("Stop") }
            OutlinedButton(onClick = {
                safe { saver.launch("sonification_" + Times.format(data.segments.minOf { it.start }, "yyyyMMdd_HHmmss") +
                    ".wav") }
            }, enabled = samples != null) { Text("Export WAV…") }
        }
        if (data.message.isNotEmpty()) Note(data.message)
        if (note.isNotEmpty()) Note(note)

        Heading("Sound")
        AudioNumbers(engine, audio)
        Toggle("Loop playback", audio.loop) { on -> engine.change { it.copy(audio = it.audio.copy(loop = on)) } }
        Note("Output sample rate (Hz)")
        ChipRow {
            outputRates.forEach { r ->
                Chip("$r", audio.sampleRate == r) { engine.change { it.copy(audio = it.audio.copy(sampleRate = r)) } }
            }
        }
        Note("Playback sample rate (lower is slower)")
        ChipRow {
            playbackRates.forEach { r ->
                Chip(if (r == 0) "normal" else "$r", audio.playbackRate == r) {
                    engine.change { it.copy(audio = it.audio.copy(playbackRate = r)) }
                }
            }
        }
    }
}

@Composable
private fun AudioNumbers(engine: Engine, audio: AudioSettings) {
    var speed by rememberSaveable { mutableStateOf(plain(audio.speed)) }
    var pitch by rememberSaveable { mutableStateOf(plain(audio.pitch)) }
    var gain by rememberSaveable { mutableStateOf(plain(audio.gain)) }
    var problem by remember { mutableStateOf("") }
    fun number(text: String) = text.trim().replace(',', '.').toDoubleOrNull()
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Field("Time compression", speed, { speed = it }, Modifier.weight(1f), number = true)
        Field("Pitch factor", pitch, { pitch = it }, Modifier.weight(1f), number = true)
        Field("Gain", gain, { gain = it }, Modifier.weight(1f), number = true)
    }
    OutlinedButton(onClick = {
        val s = number(speed)
        val p = number(pitch)
        val g = number(gain)
        problem = if (s == null || s !in 1.0..2000.0) "Time compression must be 1 to 2000"
        else if (p == null || p !in 0.25..4.0) "The pitch factor must be 0.25 to 4"
        else if (g == null || g !in 0.0..20.0) "The gain must be 0 to 20"
        else {
            engine.change { it.copy(audio = it.audio.copy(speed = s, pitch = p, gain = g)) }
            ""
        }
    }) { Text("Apply") }
    if (problem.isNotEmpty()) Note(problem)
}
