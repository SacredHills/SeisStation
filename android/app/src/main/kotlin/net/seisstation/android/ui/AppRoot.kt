package net.seisstation.android.ui

import android.app.Activity
import android.content.res.Configuration
import android.os.Build
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.platform.LocalView
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Density
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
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
import net.seisstation.android.EventsPage
import net.seisstation.android.R
import net.seisstation.core.Estimate

private enum class Tab(val label: String, val icon: Int) {
    DASHBOARD("Dashboard", R.drawable.ic_live),
    LIVE("Live", R.drawable.ic_live),
    DRUM("Drum", R.drawable.ic_drum),
    QUAKES("Quakes", R.drawable.ic_quakes),
    MAP("Map", R.drawable.ic_quakes),
    WATCH("Watch", R.drawable.ic_live),
    EVENTS("Events", R.drawable.ic_alert),
    STATIONS("Stations", R.drawable.ic_stations),
    SETTINGS("Settings", R.drawable.ic_settings),
}

/** Phones get one view per tab; tablets show everything on one dashboard. */
@Composable
fun AppRoot(engine: Engine) {
    // a TV shows far more pixels from further away: its size is chosen in Settings
    val scale = if (IS_TV) engine.settings.collectAsState().value.tvScale else 1f
    val base = LocalDensity.current
    CompositionLocalProvider(
        LocalDensity provides Density(base.density * scale, base.fontScale),
        // buttons and chips need no touch-sized margin around them with a remote
        LocalMinimumInteractiveComponentSize provides (if (IS_TV) 30.dp else 48.dp),
    ) {
        AppContent(engine)
    }
}

@Composable
private fun AppContent(engine: Engine) {
    SeisTheme {
        val tablet = (IS_TV || LocalConfiguration.current.smallestScreenWidthDp >= 600)
        val tabs = if (tablet) listOf(Tab.DASHBOARD, Tab.DRUM, Tab.MAP, Tab.WATCH, Tab.EVENTS, Tab.STATIONS,
            Tab.SETTINGS)
        else listOf(Tab.LIVE, Tab.DRUM, Tab.QUAKES, Tab.EVENTS, Tab.STATIONS, Tab.SETTINGS)
        var chosen by rememberSaveable { mutableStateOf(tabs.first()) }
        val tab = if (chosen in tabs) chosen else tabs.first()
        // each screen keeps its own scroll positions and typed text while you look at another
        val screens = rememberSaveableStateHolder()
        val settings by engine.settings.collectAsState()
        val home = tabs.first()
        val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE

        var full by rememberSaveable { mutableStateOf(false) }
        SystemBars(hidden = full)
        BackHandler(enabled = full) { full = false }
        // on a TV, Back from another page goes to the first page before it leaves the app
        BackHandler(enabled = IS_TV && !full && tab != home) { chosen = home }

        CompositionLocalProvider(LocalFullScreen provides FullScreen(full) { full = it }) {
        Scaffold(
            containerColor = Background,
            bottomBar = {
                if (!tablet && !full) NavigationBar(containerColor = Panel) {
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
            // a television can cut off the edges of the picture
            Box(Modifier.fillMaxSize().padding(padding)
                .then(if (IS_TV) Modifier.padding(horizontal = 32.dp, vertical = 20.dp) else Modifier)) {
                Row(Modifier.fillMaxSize()) {
                    // the side bar can be folded away to give the screen its width
                    if (tablet && !full && settings.railCollapsed) Box(
                        Modifier.fillMaxHeight().width(28.dp).background(Panel)
                            .clickable { engine.change { it.copy(railCollapsed = false) } }
                            .semantics { contentDescription = "Show side bar" },
                        contentAlignment = Alignment.TopCenter,
                    ) { Text("»", fontSize = 22.sp, color = Accent, modifier = Modifier.padding(top = 12.dp)) }
                    if (tablet && !full && !settings.railCollapsed) NavigationRail(containerColor = Panel) {
                        TextButton(
                            onClick = { engine.change { it.copy(railCollapsed = true) } },
                            modifier = Modifier.semantics { contentDescription = "Hide side bar" },
                        ) { Text("«", fontSize = 22.sp) }
                        FullScreenButton()
                        // a short screen can scroll to the last tabs
                        Column(Modifier.verticalScroll(rememberScrollState()),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            tabs.forEach { t ->
                                NavigationRailItem(
                                    selected = tab == t, onClick = { chosen = t },
                                    icon = { Icon(painterResource(t.icon), contentDescription = null) },
                                    label = { Text(t.label) },
                                )
                            }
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
                                Split(engine, if (landscape) "quakesWide" else "quakes",
                                    if (landscape) 0.545f else 0.5f, stacked = !landscape,
                                    Modifier.fillMaxWidth().weight(1f),
                                    { MapPanel(engine, { chosen = Tab.LIVE }, it) },
                                    { QuakeList(engine, it) })
                            }
                            Tab.MAP -> Column(screen) {
                                LatestQuake(engine)
                                MapPanel(engine, { chosen = home }, Modifier.fillMaxWidth().weight(1f))
                            }
                            Tab.WATCH -> WatchScreen(engine, shown, screen)
                            Tab.EVENTS -> EventsScreen(engine, screen)
                            Tab.STATIONS -> StationsScreen(engine, shown, screen)
                            Tab.SETTINGS -> SettingsScreen(engine, screen)
                        }
                    }
                }
                Column(if (IS_TV) Modifier.align(Alignment.TopEnd).fillMaxWidth(0.42f) else Modifier.align(Alignment.TopCenter)) {
                    DetectionBanner(engine) {
                        engine.eventsPage.value = EventsPage.DETECTIONS
                        engine.openedEvent.value = it.id
                        chosen = Tab.EVENTS
                    }
                    // the map screens show a new earthquake over their latest-quake text
                    val onMap = !IS_TV && tab == Tab.QUAKES || tab == Tab.MAP || tab == Tab.DASHBOARD
                    if (!onMap) AlertBanner(engine, Modifier.fillMaxWidth())
                    // the map already says it, so the banner is for the other screens
                    if (!onMap) PossibleBanner(engine) { e ->
                        // you asked to see it, so the map goes there even if you had moved it
                        engine.mapView.apply {
                            started = true
                            centerX = worldX(e.longitude); centerY = worldY(e.latitude); zoom = 4.8f
                        }
                        engine.selectedQuake.value = null
                        chosen = if (tablet) Tab.DASHBOARD else Tab.QUAKES
                    }
                }
                if (full) FullScreenButton(Modifier.align(Alignment.TopEnd))
            }
        }
        }
    }
}

@Composable
private fun Dashboard(engine: Engine, onChooseStation: () -> Unit, modifier: Modifier) {
    val settings by engine.settings.collectAsState()
    BoxWithConstraints(modifier) {
        val traces: @Composable (Modifier) -> Unit = { m ->
            Split(engine, "traces", 0.5f, stacked = true, m,
                { WaveformPanel(engine, it) }, { SpectrogramPanel(engine, it) })
        }
        val signals: @Composable (Modifier) -> Unit = { m ->
            Column(m) {
                SourceBar(engine, onChooseStation)
                val rest = Modifier.fillMaxWidth().weight(1f)
                if (settings.drumOnDashboard) {
                    Split(engine, "drum", 0.45f, stacked = true, rest, { DrumPanel(engine, it) }, traces)
                } else traces(rest)
            }
        }
        val map: @Composable (Modifier) -> Unit = { MapPanel(engine, {}, it) }
        val list: @Composable (Modifier) -> Unit = { QuakeList(engine, it) }
        if (maxWidth > maxHeight) {
            Split(engine, "side", if (IS_TV) 0.5f else 0.58f, stacked = false, Modifier.fillMaxSize(), signals) { m ->
                Column(m) {
                    LatestQuake(engine)
                    Split(engine, "map", if (IS_TV) 0.75f else 0.545f, stacked = true, Modifier.fillMaxWidth().weight(1f), map, list)
                }
            }
        } else {
            Split(engine, "upright", 0.6f, stacked = true, Modifier.fillMaxSize(), signals) { m ->
                Column(m) {
                    LatestQuake(engine)
                    Split(engine, "mapUpright", 0.545f, stacked = false, Modifier.fillMaxWidth().weight(1f),
                        map, list)
                }
            }
        }
    }
}

/** Hides the status and navigation bars; a swipe from the edge shows them for a moment. */
@Composable
private fun SystemBars(hidden: Boolean) {
    val view = LocalView.current
    DisposableEffect(hidden) {
        val window = (view.context as? Activity)?.window
        var undo = {}
        if (hidden && window != null) {
            if (Build.VERSION.SDK_INT >= 30) {
                window.insetsController?.let { bars ->
                    bars.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                    bars.hide(WindowInsets.Type.systemBars())
                    undo = { bars.show(WindowInsets.Type.systemBars()) }
                }
            } else {
                @Suppress("DEPRECATION")
                run {
                    val before = window.decorView.systemUiVisibility
                    window.decorView.systemUiVisibility = before or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or
                        View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    undo = { window.decorView.systemUiVisibility = before }
                }
            }
        }
        onDispose { undo() }
    }
}

/** A new earthquake found while the app is open; it goes away after 30 seconds. */
@Composable
fun AlertBanner(engine: Engine, modifier: Modifier) {
    val quake by engine.alert.collectAsState()
    LaunchedEffect(quake?.id) {
        if (quake != null) {
            delay(30_000)
            engine.alert.value = null
        }
    }
    val q = quake ?: return
    Box(modifier.background(Color(0xFFB91C1C)).tvClickable { engine.alert.value = null }.padding(horizontal = 14.dp,
        vertical = 8.dp), contentAlignment = Alignment.CenterStart) {
        Text("New earthquake: M %s  %s  (tap to dismiss)".format(q.magnitude?.let { "%.1f".format(it) } ?: "?", q.place),
            color = Color.White, fontSize = 16.sp, maxLines = 2)
    }
}

/** Your own Shake detected something; it goes away after 30 seconds. */
@Composable
private fun DetectionBanner(engine: Engine, onShow: (net.seisstation.core.Detection) -> Unit) {
    val found by engine.detectionAlert.collectAsState()
    LaunchedEffect(found?.id) {
        if (found != null) {
            delay(30_000)
            engine.detectionAlert.value = null
        }
    }
    val d = found ?: return
    Text(
        "Detection on your Shake (%s, STA/LTA %.1f). Not a confirmed earthquake. Tap to see it."
            .format(d.nslc.substringAfterLast('.'), d.peakRatio),
        color = Color.White, fontSize = 15.sp,
        modifier = Modifier.fillMaxWidth().background(Color(0xFFB45309))
            .tvClickable { engine.detectionAlert.value = null; onShow(d) }.padding(14.dp),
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
            .tvClickable { engine.possible.value = null; onShow(e) }.padding(14.dp),
    )
}
