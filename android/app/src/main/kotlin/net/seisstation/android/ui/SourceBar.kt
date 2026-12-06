package net.seisstation.android.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import net.seisstation.android.ChannelStore
import net.seisstation.android.Engine
import net.seisstation.android.Replay
import net.seisstation.core.LinkState

/** Which station is shown, how its connection is doing, and its channels. */
@Composable
fun SourceBar(engine: Engine, onChooseStation: () -> Unit, modifier: Modifier = Modifier) {
    // full screen is for the charts alone
    if (LocalFullScreen.current.on) return
    val settings by engine.settings.collectAsState()
    val store by engine.store.collectAsState()
    val channels by store.channels.collectAsState()
    val name by store.name.collectAsState()
    val selected by engine.channel.collectAsState()
    val shake by engine.shakeStatus.collectAsState()
    val remote by engine.stationStatus.collectAsState()
    val status = if (settings.station == null) shake else remote
    var open by remember { mutableStateOf(false) }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { now = System.currentTimeMillis(); delay(1000) } }

    Column(modifier.fillMaxWidth()) {
        Row(Modifier.padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Box {
                OutlinedButton(onClick = { open = true }) {
                    val station = settings.station
                    Text(station?.key ?: ((name.ifEmpty { "My Shake" }) + " (mine)"), maxLines = 1)
                    station?.let {
                        Text("  " + engine.townLabel(it.latitude, it.longitude), fontSize = 12.sp, color = Muted, maxLines = 1)
                    }
                    Text("  ▾")
                }
                DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                    DropdownMenuItem(text = { Text("My Shake") }, onClick = { open = false; engine.showStation(null) })
                    DropdownMenuItem(text = { Text("Choose another station…") },
                        onClick = { open = false; onChooseStation() })
                }
            }
            Spacer(Modifier.width(10.dp))
            val color = when (status.state) {
                LinkState.RECEIVING -> Color(0xFF4ADE80)
                LinkState.CONNECTING, LinkState.CONNECTED -> Color(0xFFF59E0B)
                LinkState.RETRYING -> Color(0xFFEF4444)
                LinkState.STOPPED -> Muted
            }
            Canvas(Modifier.size(10.dp)) { drawCircle(color) }
            Spacer(Modifier.width(6.dp))
            val newest = store.newest()
            val behind = if (newest > 0) (now / 1000.0 - newest).toInt() else 0
            val note = if (status.state == LinkState.RECEIVING && behind >= 3) " · $behind s behind" else ""
            Text(status.message + note, color = Muted, fontSize = 13.sp, maxLines = 2,
                overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            FullScreenButton()
        }
        if (channels.size > 1) {
            ChipRow {
                channels.forEach { c ->
                    Chip(c, c == selected.ifEmpty { channels.first() }) { engine.channel.value = c }
                }
            }
        }
    }
}

/** The selected channel, or the first one when the selection is not available. */
@Composable
fun activeChannel(engine: Engine): String {
    val store = shownStore(engine)
    val channels by store.channels.collectAsState()
    val selected by engine.channel.collectAsState()
    return if (selected in channels) selected else channels.firstOrNull().orEmpty()
}

/** The recording being replayed in the charts below, if any. */
val LocalReplay = compositionLocalOf<Replay?> { null }

/** The data the charts show: a replayed recording, or else the station on the main views. */
@Composable
fun shownStore(engine: Engine): ChannelStore {
    val live by engine.store.collectAsState()
    return LocalReplay.current?.store ?: live
}
