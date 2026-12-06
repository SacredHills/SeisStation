package net.seisstation.android.ui

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import net.seisstation.android.Engine
import net.seisstation.core.Geo
import net.seisstation.core.Home
import net.seisstation.core.Quake

private fun magnitude(q: Quake) = q.magnitude?.let { "M %.1f".format(it) } ?: "M ?"

private fun distance(q: Quake, home: Home?): String =
    home?.let { " · %,.0f km".format(Geo.distanceKm(it.latitude, it.longitude, q.latitude, q.longitude)) } ?: ""

/** Redraws every half minute so "5 min ago" stays right. */
@Composable
private fun halfMinutes(): Int {
    var tick by remember { mutableIntStateOf(0) }
    LaunchedEffect(Unit) { while (true) { delay(30_000); tick++ } }
    return tick
}

/** The most recent earthquake that passes the filter, in large letters. */
@Composable
fun LatestQuake(engine: Engine, modifier: Modifier = Modifier) {
    val settings by engine.settings.collectAsState()
    val quake = shownQuakes(engine).firstOrNull()
    val tick = halfMinutes()
    Box(modifier.fillMaxWidth()) {
    Row(
        Modifier.fillMaxWidth().background(Panel).tvClickable { quake?.let { engine.selectedQuake.value = it.id } }
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (quake == null) {
            Text("No earthquakes to show", color = Muted)
        } else {
            Text(magnitude(quake), fontSize = 30.sp, fontWeight = FontWeight.Bold,
                color = magnitudeColor(quake.magnitude))
            Column(Modifier.padding(start = 12.dp)) {
                Text(quake.place.ifEmpty { "Location not named" }, fontSize = 16.sp, maxLines = 2,
                    overflow = TextOverflow.Ellipsis)
                val age = remember(tick, quake.time) { ago(quake.time) }
                Text("Latest · " + age + distance(quake, settings.home), color = Muted, fontSize = 13.sp)
            }
        }
    }
    // a new earthquake is announced right here, over the text it will replace
    if (!IS_TV) AlertBanner(engine, Modifier.matchParentSize())
    }
}

@Composable
fun QuakeList(engine: Engine, modifier: Modifier = Modifier) {
    val settings by engine.settings.collectAsState()
    val state by engine.quakes.collectAsState()
    val selected by engine.selectedQuake.collectAsState()
    val quakes = shownQuakes(engine)
    val tick = halfMinutes()
    val context = LocalContext.current

    Column(modifier) {
        ChipRow {
            listOf(0.0 to "All", 2.5 to "2.5+", 4.5 to "4.5+").forEach { (m, label) ->
                Chip(label, settings.minMagnitude == m) { engine.change { it.copy(minMagnitude = m) } }
            }
            Chip("Worldwide", !settings.localOnly || settings.home == null) {
                engine.change { it.copy(localOnly = false) }
            }
            if (settings.home != null) {
                Chip("Within %,.0f km".format(settings.radiusKm), settings.localOnly) {
                    engine.change { it.copy(localOnly = true) }
                }
            }
        }
        val note = state.error ?: when {
            state.updated > 0 -> "${quakes.size} in the last 24 h · USGS, updated " + timeOfDay(state.updated / 1000.0)
            else -> "Loading from USGS…"
        }
        Text(note, color = Muted, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 12.dp, vertical = 2.dp))
        // A list that is scrolled holds on to the rows being looked at, which would leave a newly arrived
        // earthquake out of sight above them.
        val list = rememberLazyListState()
        val newest = quakes.firstOrNull()?.id
        var seen by rememberSaveable { mutableStateOf(newest) }
        LaunchedEffect(newest) {
            if (newest != null && newest != seen) {
                list.scrollToItem(0)
                seen = newest
            }
        }
        LazyColumn(Modifier.fillMaxWidth().weight(1f), state = list) {
            items(quakes, key = { it.id }) { quake ->
                val chosen = quake.id == selected
                Column(
                    Modifier.fillMaxWidth().background(if (chosen) Panel else Background)
                        // a second tap clears the selection
                        .tvClickable { engine.selectedQuake.value = if (chosen) null else quake.id }
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(magnitude(quake), fontWeight = FontWeight.Bold, color = magnitudeColor(quake.magnitude),
                            modifier = Modifier.width(64.dp))
                        Column {
                            Text(quake.place.ifEmpty { "Location not named" }, fontSize = 15.sp)
                            val depth = quake.depthKm?.let { " · %.0f km deep".format(it) } ?: ""
                            val kind = if (quake.type == "earthquake") "" else " · ${quake.type}"
                            val age = remember(tick, quake.time) { ago(quake.time) }
                            Text(localTime(quake.time) + " (" + age + ")" + depth +
                                distance(quake, settings.home) + kind, color = Muted, fontSize = 12.sp)
                        }
                    }
                    if (chosen && quake.url.startsWith("https://")) {
                        TextButton(onClick = {
                            try {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(quake.url)))
                            } catch (_: ActivityNotFoundException) {
                            }
                        }) { Text("Open on the USGS website") }
                    }
                }
                HorizontalDivider(color = Grid)
            }
        }
    }
}
