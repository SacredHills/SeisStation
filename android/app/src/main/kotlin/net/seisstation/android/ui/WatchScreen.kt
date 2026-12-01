package net.seisstation.android.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import net.seisstation.android.Engine
import net.seisstation.core.RemoteStation
import net.seisstation.core.StationWatch

/** Up to ten stations of your choice, live side by side. */
@Composable
fun WatchScreen(engine: Engine, onShown: () -> Unit, modifier: Modifier = Modifier) {
    val settings by engine.settings.collectAsState()
    val data by engine.watch.collectAsState()
    val status by engine.watchStatus.collectAsState()
    var adding by rememberSaveable { mutableStateOf(false) }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { now = System.currentTimeMillis(); delay(1000) } }
    DisposableEffect(Unit) {
        engine.showWatch(true)
        onDispose { engine.showWatch(false) }
    }
    val watched = settings.watched

    Column(modifier) {
        ChipRow {
            Button(onClick = { adding = true }, enabled = watched.size < StationWatch.MOST) { Text("Add station") }
            if (watched.isNotEmpty()) {
                OutlinedButton(onClick = { engine.change { it.copy(watchSpectra = emptySet()) } }) {
                    Text("All waveforms")
                }
                OutlinedButton(onClick = {
                    engine.change { s -> s.copy(watchSpectra = s.watched.map { it.key }.toSet()) }
                }) { Text("All spectrograms") }
            }
        }
        val note = if (watched.isEmpty()) "Add up to ${StationWatch.MOST} stations to watch them side by side."
        else "${watched.size} of ${StationWatch.MOST} · last 2 minutes, each with its own scale · " +
            "orange: motion detected · ${status.message}"
        Text(note, color = Muted, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 12.dp, vertical = 2.dp))
        LazyVerticalGrid(
            columns = GridCells.Adaptive(340.dp), modifier = Modifier.fillMaxWidth().weight(1f),
            contentPadding = PaddingValues(8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(watched, key = { it.key }) { station ->
                val spectrogram = station.key in settings.watchSpectra
                val buffer = data?.buffer(station.key)
                val tick = now
                val moving = tick > 0 && data?.moving(station.key) == true
                val newest = buffer?.endTime() ?: 0.0
                val state = when {
                    moving -> "motion detected"
                    newest <= 0 -> "waiting for data"
                    else -> "${maxOf(0, (tick / 1000.0 - newest).toInt())} s behind"
                }
                Column(
                    Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(8.dp))
                        .border(if (moving) 3.dp else 1.dp, if (moving) Moving else Grid, RoundedCornerShape(8.dp))
                        .padding(8.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(station.key, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                            Text("%,.0f km · %s · %s".format(station.distanceKm, station.channel, state),
                                color = if (moving) Moving else Muted, fontSize = 12.sp)
                        }
                        TextButton(onClick = { engine.showStation(station); onShown() }) { Text("Open") }
                        TextButton(onClick = {
                            engine.change { s ->
                                s.copy(watched = s.watched.filter { it.key != station.key },
                                    watchSpectra = s.watchSpectra - station.key,
                                    watchSensitivity = s.watchSensitivity - station.key)
                            }
                        }) { Text("Remove") }
                    }
                    ChipRow {
                        Chip("Waveform", !spectrogram) {
                            engine.change { it.copy(watchSpectra = it.watchSpectra - station.key) }
                        }
                        Chip("Spectrogram", spectrogram) {
                            engine.change { it.copy(watchSpectra = it.watchSpectra + station.key) }
                        }
                    }
                    val sensitivity = settings.watchSensitivity[station.key] ?: 0f
                    StationTrace(engine, buffer, spectrogram, sensitivity, Modifier.fillMaxWidth().height(130.dp))
                    if (spectrogram) Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Sensitivity", color = Muted, fontSize = 12.sp)
                        Slider(
                            value = sensitivity,
                            onValueChange = { v ->
                                engine.change { it.copy(watchSensitivity = it.watchSensitivity + (station.key to v)) }
                            },
                            valueRange = -40f..40f, modifier = Modifier.weight(1f).padding(start = 12.dp),
                        )
                    }
                }
            }
        }
    }
    if (adding) AddStations(engine) { adding = false }
}

/** Picks stations from those streaming near home. */
@Composable
private fun AddStations(engine: Engine, onDone: () -> Unit) {
    val settings by engine.settings.collectAsState()
    val state by engine.stations.collectAsState()
    var search by remember { mutableStateOf("") }
    LaunchedEffect(settings.home, settings.radiusKm) {
        if (settings.home != null && state.stations.isEmpty() && state.error == null) engine.loadStations()
    }
    val taken = settings.watched.map { it.key }.toSet()
    val full = taken.size >= StationWatch.MOST
    val shown: List<RemoteStation> = state.stations
        .filter { it.key !in taken && it.key.contains(search.trim(), ignoreCase = true) }
    AlertDialog(
        onDismissRequest = onDone,
        title = { Text("Add stations (${taken.size} of ${StationWatch.MOST})") },
        text = {
            Column {
                OutlinedTextField(search, { search = it }, label = { Text("Search station code") },
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                val note = when {
                    full -> "The list is full. Remove a station to add another."
                    settings.home == null -> "Set your home location first: Settings, or long-press the map."
                    state.loading -> "Getting the station list…"
                    state.error != null -> state.error.orEmpty()
                    else -> "Streaming within %,.0f km, nearest first".format(settings.radiusKm)
                }
                Text(note, color = Muted, fontSize = 12.sp, modifier = Modifier.padding(vertical = 4.dp))
                LazyColumn(Modifier.fillMaxWidth().heightIn(max = 360.dp)) {
                    items(if (full) emptyList() else shown, key = { it.key }) { station ->
                        Column(
                            Modifier.fillMaxWidth().clickable {
                                engine.change { s ->
                                    if (s.watched.size >= StationWatch.MOST) s
                                    else s.copy(watched = s.watched + station)
                                }
                            }.padding(vertical = 10.dp),
                        ) {
                            Text(station.key, fontSize = 16.sp)
                            Text("%,.0f km · %s".format(station.distanceKm, station.channel), color = Muted,
                                fontSize = 12.sp)
                        }
                        HorizontalDivider(color = Grid)
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDone) { Text("Done") } },
    )
}
