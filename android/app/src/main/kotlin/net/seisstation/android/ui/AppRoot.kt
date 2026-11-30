package net.seisstation.android.ui

import android.content.res.Configuration
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Scaffold
import androidx.compose.foundation.layout.width
import androidx.compose.material3.TextButton
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import net.seisstation.android.Engine
import net.seisstation.android.R
import net.seisstation.core.Estimate

private enum class Tab(val label: String, val icon: Int) {
    DASHBOARD("Dashboard", R.drawable.ic_live),
    LIVE("Live", R.drawable.ic_live),
    DRUM("Drum", R.drawable.ic_drum),
    QUAKES("Quakes", R.drawable.ic_quakes),
    STATIONS("Stations", R.drawable.ic_stations),
    SETTINGS("Settings", R.drawable.ic_settings),
}

/** Phones get one view per tab; tablets show everything on one dashboard. */
@Composable
fun AppRoot(engine: Engine) {
    SeisTheme {
        val tablet = LocalConfiguration.current.smallestScreenWidthDp >= 600
        val tabs = if (tablet) listOf(Tab.DASHBOARD, Tab.STATIONS, Tab.SETTINGS)
        else listOf(Tab.LIVE, Tab.DRUM, Tab.QUAKES, Tab.STATIONS, Tab.SETTINGS)
        var chosen by rememberSaveable { mutableStateOf(tabs.first()) }
        val tab = if (chosen in tabs) chosen else tabs.first()
        // each screen keeps its own scroll positions and typed text while you look at another
        val screens = rememberSaveableStateHolder()
        val settings by engine.settings.collectAsState()
        val home = tabs.first()
        val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE

        Scaffold(
            containerColor = Background,
            bottomBar = {
                if (!tablet) NavigationBar(containerColor = Panel) {
                    tabs.forEach { t ->
                        NavigationBarItem(
                            selected = tab == t, onClick = { chosen = t },
                            icon = { Icon(painterResource(t.icon), contentDescription = null) },
                            label = { Text(t.label, maxLines = 1) },
                        )
                    }
                }
            },
        ) { padding ->
            Box(Modifier.fillMaxSize().padding(padding)) {
                Row(Modifier.fillMaxSize()) {
                    // the side bar can be folded away to give the screen its width
                    if (tablet && settings.railCollapsed) Box(
                        Modifier.fillMaxHeight().width(28.dp).background(Panel)
                            .clickable { engine.change { it.copy(railCollapsed = false) } }
                            .semantics { contentDescription = "Show side bar" },
                        contentAlignment = Alignment.TopCenter,
                    ) { Text("»", fontSize = 22.sp, color = Accent, modifier = Modifier.padding(top = 12.dp)) }
                    if (tablet && !settings.railCollapsed) NavigationRail(containerColor = Panel) {
                        TextButton(
                            onClick = { engine.change { it.copy(railCollapsed = true) } },
                            modifier = Modifier.semantics { contentDescription = "Hide side bar" },
                        ) { Text("«", fontSize = 22.sp) }
                        tabs.forEach { t ->
                            NavigationRailItem(
                                selected = tab == t, onClick = { chosen = t },
                                icon = { Icon(painterResource(t.icon), contentDescription = null) },
                                label = { Text(t.label) },
                            )
                        }
                    }
                    val screen = Modifier.weight(1f).fillMaxHeight()
                    val choose = { chosen = Tab.STATIONS }
                    val shown = { chosen = home }
                    screens.SaveableStateProvider(tab.name) {
                        when (tab) {
                            Tab.DASHBOARD -> Dashboard(engine, choose, screen)
                            Tab.LIVE -> Column(screen) {
                                SourceBar(engine, choose)
                                if (landscape) Row(Modifier.weight(1f)) {
                                    if (settings.drumOnLive) DrumPanel(engine, Modifier.weight(1f).fillMaxHeight(),
                                        panel = true)
                                    WaveformPanel(engine, Modifier.weight(1f).fillMaxHeight())
                                    SpectrogramPanel(engine, Modifier.weight(1f).fillMaxHeight())
                                } else {
                                    if (settings.drumOnLive) DrumPanel(engine, Modifier.fillMaxWidth().weight(1.2f),
                                        panel = true)
                                    WaveformPanel(engine, Modifier.fillMaxWidth().weight(1f))
                                    SpectrogramPanel(engine, Modifier.fillMaxWidth().weight(1f))
                                }
                            }
                            Tab.DRUM -> Column(screen) {
                                SourceBar(engine, choose)
                                DrumPanel(engine, Modifier.fillMaxWidth().weight(1f))
                            }
                            Tab.QUAKES -> Column(screen) {
                                LatestQuake(engine)
                                if (landscape) Row(Modifier.weight(1f)) {
                                    MapPanel(engine, { chosen = Tab.LIVE }, Modifier.weight(1.2f).fillMaxHeight())
                                    QuakeList(engine, Modifier.weight(1f).fillMaxHeight())
                                } else {
                                    MapPanel(engine, { chosen = Tab.LIVE }, Modifier.fillMaxWidth().weight(1f))
                                    QuakeList(engine, Modifier.fillMaxWidth().weight(1f))
                                }
                            }
                            Tab.STATIONS -> StationsScreen(engine, shown, screen)
                            Tab.SETTINGS -> SettingsScreen(engine, screen)
                        }
                    }
                }
                Column(Modifier.align(Alignment.TopCenter)) {
                    AlertBanner(engine, Modifier)
                    // the map already says it, so the banner is for the other screens
                    if (tab != Tab.QUAKES && tab != Tab.DASHBOARD) PossibleBanner(engine) { e ->
                        // you asked to see it, so the map goes there even if you had moved it
                        engine.mapView.apply {
                            started = true
                            centerX = worldX(e.longitude); centerY = worldY(e.latitude); zoom = 4.8f
                        }
                        engine.selectedQuake.value = null
                        chosen = if (tablet) Tab.DASHBOARD else Tab.QUAKES
                    }
                }
            }
        }
    }
}

@Composable
private fun Dashboard(engine: Engine, onChooseStation: () -> Unit, modifier: Modifier) {
    val settings by engine.settings.collectAsState()
    BoxWithConstraints(modifier) {
        val signals: @Composable (Modifier) -> Unit = { m ->
            Column(m) {
                SourceBar(engine, onChooseStation)
                if (settings.drumOnDashboard) DrumPanel(engine, Modifier.fillMaxWidth().weight(1.3f))
                WaveformPanel(engine, Modifier.fillMaxWidth().weight(0.8f))
                SpectrogramPanel(engine, Modifier.fillMaxWidth().weight(0.8f))
            }
        }
        if (maxWidth > maxHeight) {
            Row(Modifier.fillMaxSize()) {
                signals(Modifier.weight(1.4f).fillMaxHeight())
                Column(Modifier.weight(1f).fillMaxHeight().padding(start = 4.dp)) {
                    LatestQuake(engine)
                    MapPanel(engine, {}, Modifier.fillMaxWidth().weight(1.2f))
                    QuakeList(engine, Modifier.fillMaxWidth().weight(1f))
                }
            }
        } else {
            Column(Modifier.fillMaxSize()) {
                signals(Modifier.weight(1.5f).fillMaxWidth())
                LatestQuake(engine)
                Row(Modifier.weight(1f).fillMaxWidth()) {
                    MapPanel(engine, {}, Modifier.weight(1.2f).fillMaxHeight())
                    QuakeList(engine, Modifier.weight(1f).fillMaxHeight())
                }
            }
        }
    }
}

/** A new earthquake found while the app is open; it goes away after 30 seconds. */
@Composable
private fun AlertBanner(engine: Engine, modifier: Modifier) {
    val quake by engine.alert.collectAsState()
    LaunchedEffect(quake?.id) {
        if (quake != null) {
            delay(30_000)
            engine.alert.value = null
        }
    }
    val q = quake ?: return
    Text(
        "New earthquake: M %.1f  %s  (tap to dismiss)".format(q.magnitude, q.place),
        color = Color.White, fontSize = 16.sp,
        modifier = modifier.fillMaxWidth().background(Color(0xFFB91C1C))
            .clickable { engine.alert.value = null }.padding(14.dp),
    )
}

/** A possible earthquake found by the watched stations; it goes away after 30 seconds. */
@Composable
private fun PossibleBanner(engine: Engine, onShow: (Estimate) -> Unit) {
    val estimate by engine.possible.collectAsState()
    LaunchedEffect(estimate?.id) {
        if (estimate != null) {
            delay(30_000)
            engine.possible.value = null
        }
    }
    val e = estimate ?: return
    Text(
        "Possible earthquake near %.2f, %.2f (automatic estimate, unconfirmed). Tap to see the waves."
            .format(e.latitude, e.longitude),
        color = Color.White, fontSize = 15.sp,
        modifier = Modifier.fillMaxWidth().background(Color(0xFF9F1239))
            .clickable { engine.possible.value = null; onShow(e) }.padding(14.dp),
    )
}
