package net.seisstation.android.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import net.seisstation.android.Engine
import net.seisstation.android.Replay
import net.seisstation.android.ReplayView
import net.seisstation.core.Times

private val speeds = listOf(0.5, 1.0, 2.0, 5.0, 10.0, 50.0, 100.0)

@Composable
fun ReplayScreen(engine: Engine, replay: Replay, modifier: Modifier) {
    BackHandler(enabled = !LocalFullScreen.current.on) { engine.replay.value = null }
    LaunchedEffect(replay, replay.playing) {
        var last = System.nanoTime()
        while (replay.playing) {
            delay(100)
            val now = System.nanoTime()
            replay.advance((now - last) / 1e9)
            last = now
        }
    }
    val channels by replay.store.channels.collectAsState()
    val selected by engine.channel.collectAsState()
    Column(modifier) {
        Row(Modifier.padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("REPLAY  ${replay.title}", Modifier.weight(1f), maxLines = 1)
            FullScreenButton()
            TextButton(onClick = { engine.replay.value = null }) { Text("Close") }
        }
        ChipRow {
            ReplayView.entries.forEach { v -> Chip(v.label, replay.view == v) { replay.show(v) } }
            if (channels.size > 1) channels.forEach { c ->
                Chip(c, c == selected || (selected !in channels && c == channels.first())) { engine.channel.value = c }
            }
        }
        CompositionLocalProvider(LocalReplay provides replay) {
            val rest = Modifier.fillMaxWidth().weight(1f)
            when (replay.view) {
                ReplayView.WAVEFORM -> WaveformPanel(engine, rest)
                ReplayView.SPECTROGRAM -> SpectrogramPanel(engine, rest)
                ReplayView.DRUM -> DrumPanel(engine, rest)
            }
        }
        Row(Modifier.padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Button(onClick = { replay.toggle() }) { Text(if (replay.playing) "Pause" else "Play") }
            TvSlider(
                value = ((replay.position - replay.start) / replay.length).toFloat().coerceIn(0f, 1f),
                onValueChange = { replay.seek(replay.start + it * replay.length) },
                modifier = Modifier.weight(1f).padding(horizontal = 8.dp)
                    .semantics { contentDescription = "Replay position" },
            )
        }
        ChipRow {
            Text(Times.display(replay.position), color = Muted, fontSize = 13.sp)
            speeds.forEach { s ->
                Chip(if (s < 1) "0.5×" else "${s.toInt()}×", replay.speed == s) { replay.speed = s }
            }
        }
    }
}
