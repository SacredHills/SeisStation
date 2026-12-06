package net.seisstation.android.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import net.seisstation.android.Engine

/** Professional stations near home, from EarthScope. Tap one to see it live. */
@Composable
fun StationsScreen(engine: Engine, onShown: () -> Unit, modifier: Modifier = Modifier) {
    val settings by engine.settings.collectAsState()
    val state by engine.stations.collectAsState()
    var search by remember { mutableStateOf("") }
    LaunchedEffect(settings.home, settings.radiusKm) {
        if (settings.home != null && state.stations.isEmpty() && state.error == null) engine.loadStations()
    }
    val shown = state.stations.filter { it.key.contains(search.trim(), ignoreCase = true) }

    Column(modifier) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            TvTextField(search, { search = it }, "Search station code", Modifier.weight(1f), singleLine = true)
            Button(onClick = { engine.loadStations() }, enabled = !state.loading,
                modifier = Modifier.padding(start = 8.dp)) { Text("Refresh") }
        }
        if (state.loading) LinearProgressIndicator(Modifier.fillMaxWidth())
        val note = when {
            settings.home == null -> "Set your home location first: Settings, or long-press the map."
            state.loading -> "Getting the station list…"
            state.error != null -> state.error.orEmpty()
            else -> "${state.stations.size} stations streaming within %,.0f km (change the radius in Settings)"
                .format(settings.radiusKm)
        }
        Text(note, color = Muted, fontSize = 13.sp, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
        LazyColumn(Modifier.fillMaxWidth().weight(1f)) {
            item {
                Text("My Shake", fontSize = 16.sp, modifier = Modifier.fillMaxWidth()
                    .background(if (settings.station == null) Panel else Background)
                    .tvClickable { engine.showStation(null); onShown() }.padding(12.dp))
                HorizontalDivider(color = Grid)
            }
            items(shown, key = { it.key }) { station ->
                Column(
                    Modifier.fillMaxWidth()
                        .background(if (station.key == settings.station?.key) Panel else Background)
                        .tvClickable { engine.showStation(station); onShown() }.padding(12.dp),
                ) {
                    Text(station.key, fontSize = 16.sp)
                    Text("%,.0f km · %s · %s".format(station.distanceKm, station.channel, engine.townLabel(station.latitude, station.longitude)),
                        color = Muted, fontSize = 12.sp)
                }
                HorizontalDivider(color = Grid)
            }
        }
    }
}
