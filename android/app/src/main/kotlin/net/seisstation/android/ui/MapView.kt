package net.seisstation.android.ui

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.foundation.layout.padding
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import kotlinx.coroutines.delay
import net.seisstation.core.Estimate
import net.seisstation.core.StationActivity
import net.seisstation.core.TravelTimes
import net.seisstation.core.WaveMonitor
import kotlin.math.abs
import androidx.compose.runtime.Composable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import net.seisstation.android.Engine
import net.seisstation.core.Geo
import net.seisstation.core.Home
import net.seisstation.core.Quake
import net.seisstation.core.QuakeFilter
import kotlin.math.log2
import kotlin.math.pow

/** Earthquake list: green below 2.5, orange from 2.5 to 5, red above 5. */
fun magnitudeColor(magnitude: Double?): Color = when {
    magnitude == null -> Color(0xFF9CA3AF)
    magnitude < 2.5 -> Color(0xFF22C55E)
    magnitude <= 5.0 -> Color(0xFFF59E0B)
    else -> Color(0xFFEF4444)
}

fun depthColor(depth: Double?): Color = when {
    depth == null -> Color(0xFF9CA3AF)
    depth < 35 -> Color(0xFFEF4444)
    depth < 70 -> Color(0xFFF59E0B)
    depth < 150 -> Color(0xFFEAB308)
    depth < 300 -> Color(0xFF22C55E)
    else -> Color(0xFF3B82F6)
}

/** The earthquakes that pass the list filter; the same ones appear on the map. */
@Composable
fun shownQuakes(engine: Engine): List<Quake> {
    val settings by engine.settings.collectAsState()
    val state by engine.quakes.collectAsState()
    return remember(state.quakes, settings.minMagnitude, settings.localOnly, settings.radiusKm, settings.home) {
        val filter = QuakeFilter(settings.minMagnitude, if (settings.localOnly) settings.radiusKm else null)
        state.quakes.filter { filter.accepts(it, settings.home) }
    }
}

private const val MIN_ZOOM = 0f
private const val MAX_ZOOM = 10f

@Composable
fun MapPanel(engine: Engine, onStation: () -> Unit, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val density = LocalDensity.current.density
    val settings by engine.settings.collectAsState()
    val stations by engine.stations.collectAsState()
    val selected by engine.selectedQuake.collectAsState()
    val quakes = shownQuakes(engine)
    val data by produceState<MapData?>(null) {
        value = withContext(Dispatchers.Default) { MapData.load(context.applicationContext) }
    }

    // the view: centre in world units and zoom level (the world is 512·2^zoom dp wide)
    val memory = engine.mapView
    if (!memory.started) {
        memory.started = true
        memory.centerX = settings.home?.let { worldX(it.longitude) } ?: (WORLD / 2)
        memory.centerY = settings.home?.let { worldY(it.latitude) } ?: (WORLD * 0.42f)
        memory.zoom = if (settings.home == null) 0.3f else 4.5f
    }
    var mapSize by remember { mutableStateOf(IntSize.Zero) }
    var newHome by remember { mutableStateOf<Home?>(null) }

    fun pxPerUnit(z: Float) = 512f * 2f.pow(z) * density / WORLD

    fun show(latitude: Double, longitude: Double, minimum: Float) {
        memory.centerX = worldX(longitude); memory.centerY = worldY(latitude)
        memory.zoom = maxOf(memory.zoom, minimum)
    }

    // go to a newly arrived quake, or to the one picked in the list
    val newest = quakes.firstOrNull()
    LaunchedEffect(newest?.id) {
        if (newest != null && newest.id != memory.followed) {
            memory.followed = newest.id
            memory.holdUntil = 0.0      // a listed earthquake arrived: the view stays on it
            if (selected == null && settings.followNewest && !memory.moved) show(newest.latitude, newest.longitude, 4f)
        }
    }
    LaunchedEffect(selected) {
        val quake = quakes.firstOrNull { it.id == selected }
        if (quake != null && quake.id != memory.lastSelected) show(quake.latitude, quake.longitude, 5f)
        memory.lastSelected = selected.orEmpty()
    }

    // a new possible earthquake takes the view, unless you are looking at a listed one
    val detection by engine.detection.collectAsState()
    val latest = detection.estimates.maxByOrNull { it.updated }
    LaunchedEffect(latest?.updated) {
        val stamp = latest?.updated?.toInt() ?: return@LaunchedEffect
        if (stamp != memory.followedEstimate &&
            System.currentTimeMillis() / 1000.0 - latest.updated < NOTICE_SECONDS) {
            memory.followedEstimate = stamp
            if (selected == null && settings.followNewest && !memory.moved) {
                // remember where the view was, once, to go back after a minute
                if (memory.holdUntil == 0.0) {
                    memory.beforeX = memory.centerX; memory.beforeY = memory.centerY; memory.beforeZoom = memory.zoom
                }
                memory.holdUntil = System.currentTimeMillis() / 1000.0 + HOLD_SECONDS
                memory.centerX = worldX(latest.longitude); memory.centerY = worldY(latest.latitude); memory.zoom = 4.8f
            }
        }
    }

    // a minute after the last estimate, and if no listed earthquake has arrived meanwhile, go back
    val following by rememberUpdatedState(settings.followNewest && !memory.moved && selected == null)
    LaunchedEffect(Unit) {
        while (true) {
            delay(1000)
            val until = memory.holdUntil
            if (until > 0 && System.currentTimeMillis() / 1000.0 >= until) {
                memory.holdUntil = 0.0
                if (following) {
                    memory.centerX = memory.beforeX; memory.centerY = memory.beforeY; memory.zoom = memory.beforeZoom
                }
            }
        }
    }

    // wave fronts move all the time; the clock only runs while there is something to move
    val reported by engine.quakes.collectAsState()
    val sources = if (settings.showWaves)
        waveSources(detection.estimates, reported.quakes, settings.home, settings.radiusKm) else emptyList()
    val currentSources by rememberUpdatedState(sources)
    // read it only while drawing; the text needs no more than whole seconds
    val clock = produceState(System.currentTimeMillis() / 1000.0) {
        while (true) {
            value = System.currentTimeMillis() / 1000.0
            delay(if (currentSources.any { it.visibleAt(value) }) 50 else 1000)
        }
    }

    val second by remember { derivedStateOf { clock.value.toLong().toDouble() } }

    val blink by rememberInfiniteTransition(label = "newest").animateFloat(
        initialValue = 0f, targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(900), RepeatMode.Restart), label = "ring",
    )
    val measurer = rememberTextMeasurer(cacheSize = 256)
    val currentQuakes by rememberUpdatedState(quakes)
    val currentStations by rememberUpdatedState(if (settings.showStations) stations.stations else emptyList())

    fun screen(x: Float, y: Float): Offset {
        val s = pxPerUnit(memory.zoom)
        return Offset((x - memory.centerX) * s + mapSize.width / 2f, (y - memory.centerY) * s + mapSize.height / 2f)
    }

    Column(modifier) {
        ChipRow {
            AssistChip(onClick = {
                memory.moved = true
                memory.centerX = WORLD / 2; memory.centerY = WORLD * 0.42f; memory.zoom = 0.3f
            }, label = { Text("World") })
            settings.home?.let { home ->
                AssistChip(onClick = { memory.moved = true; show(home.latitude, home.longitude, 6f) },
                    label = { Text("Home") })
            }
            // lit while the map will move to new earthquakes
            val following = settings.followNewest && !memory.moved
            Chip("Follow", following) {
                memory.moved = false
                engine.change { it.copy(followNewest = !following) }
                if (!following) newest?.let {
                    engine.selectedQuake.value = null
                    show(it.latitude, it.longitude, 4f)
                }
            }
            Chip("Faults", settings.showFaults) { engine.change { it.copy(showFaults = !it.showFaults) } }
            Chip("Stations", settings.showStations) { engine.change { it.copy(showStations = !it.showStations) } }
            Chip("Radius", settings.showRadius) { engine.change { it.copy(showRadius = !it.showRadius) } }
            Chip("Waves", settings.showWaves) { engine.change { it.copy(showWaves = !it.showWaves) } }
        }
        RemoteArea(
            Modifier.fillMaxWidth().weight(1f).background(Color(0xFF0E1B2C)),
            hint = "Select: move and zoom the map with the arrows",
            onStep = { right, down, zoomIn ->
                memory.moved = true
                val s = pxPerUnit(memory.zoom)
                val step = mapSize.width * 0.12f / s
                memory.centerX = (memory.centerX + right * step).coerceIn(0f, WORLD)
                memory.centerY = (memory.centerY + down * step).coerceIn(0f, WORLD)
                memory.zoom = (memory.zoom + zoomIn * 0.5f).coerceIn(MIN_ZOOM, MAX_ZOOM)
            },
        ) {
            Canvas(
                Modifier.fillMaxSize().graphicsLayer().clipToBounds()
                    .semantics { contentDescription = "Earthquake map" }
                    .onSizeChanged { mapSize = it }
                    .pointerInput(density) {
                        detectTransformGestures { centroid, pan, gestureZoom, _ ->
                            memory.moved = true
                            val old = pxPerUnit(memory.zoom)
                            val next = (memory.zoom + log2(gestureZoom)).coerceIn(MIN_ZOOM, MAX_ZOOM)
                            val s = pxPerUnit(next)
                            // keep the point under the fingers where it is
                            val dx = centroid.x - mapSize.width / 2f
                            val dy = centroid.y - mapSize.height / 2f
                            memory.centerX = (memory.centerX + dx / old - dx / s - pan.x / s).coerceIn(0f, WORLD)
                            memory.centerY = (memory.centerY + dy / old - dy / s - pan.y / s).coerceIn(0f, WORLD)
                            memory.zoom = next
                        }
                    }
                    .pointerInput(density) {
                        detectTapGestures(
                            onLongPress = { at ->
                                val s = pxPerUnit(memory.zoom)
                                val x = memory.centerX + (at.x - mapSize.width / 2f) / s
                                val y = memory.centerY + (at.y - mapSize.height / 2f) / s
                                if (x in 0f..WORLD && y in 0f..WORLD) {
                                    newHome = Home(Geo.latitude((y / WORLD).toDouble()),
                                        Geo.longitude((x / WORLD).toDouble()))
                                }
                            },
                            onTap = { at ->
                                val reach = 24.dp.toPx()
                                val quake = currentQuakes
                                    .map { it to (screen(worldX(it.longitude), worldY(it.latitude)) - at).getDistance() }
                                    .filter { it.second < reach }.minByOrNull { it.second }
                                val station = currentStations
                                    .map { it to (screen(worldX(it.longitude), worldY(it.latitude)) - at).getDistance() }
                                    .filter { it.second < reach }.minByOrNull { it.second }
                                if (quake != null && (station == null || quake.second <= station.second)) {
                                    val id = quake.first.id
                                    memory.lastSelected = id   // already in view: do not jump
                                    engine.selectedQuake.value = if (engine.selectedQuake.value == id) null else id
                                } else if (station != null) {
                                    engine.showStation(station.first)
                                    onStation()
                                } else {
                                    engine.selectedQuake.value = null
                                }
                            },
                        )
                    },
            ) {
                if (this.size.width < 60 || this.size.height < 40) return@Canvas
                val map = data
                if (map == null) {
                    drawText(measurer, "Loading map…", Offset(16f, 16f), TextStyle(color = Muted, fontSize = 13.sp))
                    return@Canvas
                }
                val centerX = memory.centerX
                val centerY = memory.centerY
                val zoom = memory.zoom
                val s = pxPerUnit(zoom)
                val view = Rect(
                    centerX - this.size.width / 2 / s, centerY - this.size.height / 2 / s,
                    centerX + this.size.width / 2 / s, centerY + this.size.height / 2 / s,
                )
                withTransform({
                    translate(this@Canvas.size.width / 2 - centerX * s, this@Canvas.size.height / 2 - centerY * s)
                    scale(s, s, Offset.Zero)
                }) {
                    fun layer(shapes: List<net.seisstation.android.ui.Shape>, color: Color, width: Float, fill: Boolean) {
                        val style = Stroke(width = width.dp.toPx() / s)
                        for (shape in shapes) {
                            if (zoom < shape.minZoom - 1.5f || !shape.bounds.overlaps(view)) continue
                            if (fill) drawPath(shape.path, color) else drawPath(shape.path, color, style = style)
                        }
                    }
                    layer(map.land, Color(0xFF1D2430), 0f, true)
                    layer(map.lakes, Color(0xFF0E1B2C), 0f, true)
                    layer(map.rivers, Color(0xFF24405F), 0.8f, false)
                    layer(map.counties, Color(0xFF303949), 0.6f, false)
                    layer(map.states, Color(0xFF48546B), 0.8f, false)
                    layer(map.land, Color(0xFF6B7A94), 0.9f, false)
                    if (settings.showFaults) layer(map.faults, Color(0xFFE0703A), 1f, false)
                }
                drawPlaces(map, view, zoom, measurer, ::screen)

                val home = settings.home
                if (home != null) {
                    if (settings.showRadius) {
                        val ring = Path()
                        Geo.circle(home.latitude, home.longitude, settings.radiusKm).forEachIndexed { i, (lat, lon) ->
                            val p = screen(worldX(lon), worldY(lat))
                            if (i == 0) ring.moveTo(p.x, p.y) else ring.lineTo(p.x, p.y)
                        }
                        drawPath(ring, Accent.copy(alpha = 0.7f), style = Stroke(1.2.dp.toPx()))
                    }
                    val p = screen(worldX(home.longitude), worldY(home.latitude))
                    drawCircle(Color.White, 6.dp.toPx(), p)
                    drawCircle(Accent, 4.dp.toPx(), p)
                }
                for (station in currentStations) {
                    val p = screen(worldX(station.longitude), worldY(station.latitude))
                    val r = 6.dp.toPx()
                    val triangle = Path().apply {
                        moveTo(p.x, p.y - r); lineTo(p.x + r, p.y + r * 0.8f); lineTo(p.x - r, p.y + r * 0.8f); close()
                    }
                    val state = detection.activity[station.key]
                    val fill = when {
                        state == StationActivity.TRIGGERED -> Moving
                        station.key == settings.station?.key -> Color(0xFF4ADE80)
                        state == StationActivity.SILENT -> Color(0xFF6B7280)
                        else -> Color(0xFF5BC0BE)
                    }
                    drawPath(triangle, fill)
                    drawPath(triangle, if (state == StationActivity.TRIGGERED) Color.White else Color.Black,
                        style = Stroke(1.dp.toPx()))
                }
                // oldest first, so the newest quakes lie on top
                for (quake in quakes.asReversed()) {
                    val p = screen(worldX(quake.longitude), worldY(quake.latitude))
                    if (p.x < -50 || p.y < -50 || p.x > this.size.width + 50 || p.y > this.size.height + 50) continue
                    val r = quakeRadius(quake)
                    drawCircle(depthColor(quake.depthKm).copy(alpha = 0.75f), r, p)
                    drawCircle(Color.Black, r, p, style = Stroke(1.dp.toPx()))
                    if (quake.id == selected) drawCircle(Color.White, r + 4.dp.toPx(), p, style = Stroke(2.5.dp.toPx()))
                    // a steady ring on the newest, for phones with animations turned off
                    if (quake.id == newest?.id) drawCircle(Color.White, r + 2.dp.toPx(), p, style = Stroke(1.dp.toPx()))
                }
                val credit = measurer.measure("USGS · Natural Earth · GEM faults",
                    TextStyle(color = Muted, fontSize = 9.sp))
                drawText(credit, topLeft = Offset(this.size.width - credit.size.width - 6f,
                    this.size.height - credit.size.height - 2f))
            }
            // what moves is drawn on its own layer, so the map underneath is not redrawn
            Canvas(Modifier.fillMaxSize().graphicsLayer().clipToBounds()) {
                if (this.size.width < 60 || this.size.height < 40 || data == null) return@Canvas
                if (newest != null) {
                    val p = screen(worldX(newest.longitude), worldY(newest.latitude))
                    val r = quakeRadius(newest)
                    drawCircle(Color.White.copy(alpha = 1f - blink), r + blink * 18.dp.toPx(), p,
                        style = Stroke(2.5.dp.toPx()))
                }
                for (source in currentSources) drawWaves(source, clock.value, ::screen)
            }
            if (!LocalFullScreen.current.on) FullScreenButton(Modifier.align(Alignment.TopEnd))
            val recent = detection.estimates.filter { second - it.updated < NOTICE_SECONDS }.takeLast(2)
            Column(Modifier.align(Alignment.TopStart).padding(start = 6.dp, top = 6.dp, end = 52.dp)) {
                for (e in recent) {
                    Text(
                        "Possible earthquake near %.2f, %.2f at %s · automatic estimate from %d stations, unconfirmed"
                            .format(e.latitude, e.longitude, timeOfDay(e.origin), e.stations),
                        color = Color.White, fontSize = 12.sp,
                        modifier = Modifier.background(Color(0xE69F1239))
                            .tvClickable { show(e.latitude, e.longitude, 5f) }
                            .padding(horizontal = 8.dp, vertical = 5.dp),
                    )
                }
            }
            Column(Modifier.align(Alignment.BottomStart).padding(start = 6.dp, end = 6.dp, bottom = 14.dp)) {
                if (sources.any { it.visibleAt(second) }) {
                    Text(
                        buildAnnotatedString {
                            withStyle(SpanStyle(color = PWave)) { append("● P wave   ") }
                            withStyle(SpanStyle(color = SWave)) { append("● S wave\n") }
                            append("dashed: estimate · solid: USGS report · predicted positions")
                        },
                        color = Color.White, fontSize = 10.sp,
                        modifier = Modifier.background(Color(0xB30B1220)).padding(horizontal = 6.dp, vertical = 3.dp),
                    )
                }
                if (detection.message.isNotEmpty()) {
                    Text(detection.message, color = Muted, fontSize = 10.sp,
                        modifier = Modifier.background(Color(0xB30B1220)).padding(horizontal = 6.dp, vertical = 2.dp))
                }
            }
        }
    }

    newHome?.let { home ->
        AlertDialog(
            onDismissRequest = { newHome = null },
            title = { Text("Set home here?") },
            text = { Text("%.3f°, %.3f°\nUsed for distances, nearby stations and alerts."
                .format(home.latitude, home.longitude)) },
            confirmButton = {
                TextButton(onClick = { engine.change { it.copy(home = home) }; newHome = null }) { Text("Set home") }
            },
            dismissButton = { TextButton(onClick = { newHome = null }) { Text("Cancel") } },
        )
    }
}

private fun DrawScope.quakeRadius(quake: Quake): Float =
    (3f + 2f * maxOf(0.0, quake.magnitude ?: 0.0).toFloat()).dp.toPx() * 0.8f

/** Where waves started: an automatic estimate, or an earthquake reported by USGS. */
private data class WaveSource(val latitude: Double, val longitude: Double, val origin: Double,
                              val estimate: Boolean) {
    fun visibleAt(now: Double): Boolean {
        val elapsed = now - origin
        return elapsed >= 0 && (elapsed < 60 || TravelTimes.radiusKm(elapsed, true) != null)
    }
}

private const val NOTICE_SECONDS = 120.0

/** How long the map stays on a possible earthquake in follow mode. */
private const val HOLD_SECONDS = 60.0
private const val CIRCLE_MAGNITUDE = 2.5
private const val NEAR_KM = 1500.0
private val PWave = Color(0xFF38BDF8)
private val SWave = Color(0xFFFB923C)
private val Triggered = Color(0xFFF43F5E)
/** A station on which motion is detected. */
val Moving = Color(0xFFFF8C00)

private fun waveSources(estimates: List<Estimate>, quakes: List<Quake>, home: Home?, radiusKm: Double):
    List<WaveSource> {
    val now = System.currentTimeMillis() / 1000.0
    val near = minOf(radiusKm, NEAR_KM)
    // small distant events would fill the map with circles nobody can record
    val reports = quakes.filter { q ->
        val time = q.time / 1000.0
        now - time < WaveMonitor.ESTIMATE_LIFETIME && ((q.magnitude ?: 0.0) >= CIRCLE_MAGNITUDE ||
            (home != null && Geo.distanceKm(home.latitude, home.longitude, q.latitude, q.longitude) <= near))
    }
    return estimates.map { WaveSource(it.latitude, it.longitude, it.origin, true) } +
        reports.map { WaveSource(it.latitude, it.longitude, it.time / 1000.0, false) }
}

private fun DrawScope.drawWaves(source: WaveSource, now: Double, screen: (Float, Float) -> Offset) {
    val elapsed = now - source.origin
    if (elapsed < 0) return
    var drawn = false
    for (shear in listOf(false, true)) {
        val radius = TravelTimes.radiusKm(elapsed, shear) ?: continue
        if (radius <= 0) continue
        val ring = Path()
        var last = 0f
        Geo.circle(source.latitude, source.longitude, radius, 180).forEachIndexed { i, (lat, lon) ->
            val x = worldX(lon)
            val p = screen(x, worldY(lat))
            // do not join the two edges of the map
            if (i == 0 || abs(x - last) > WORLD / 2) ring.moveTo(p.x, p.y) else ring.lineTo(p.x, p.y)
            last = x
        }
        val dashes = if (source.estimate) PathEffect.dashPathEffect(floatArrayOf(9.dp.toPx(), 6.dp.toPx())) else null
        drawPath(ring, if (shear) SWave else PWave, style = Stroke(2.5.dp.toPx(), pathEffect = dashes))
        drawn = true
    }
    if (drawn || elapsed < 60) {
        val c = screen(worldX(source.longitude), worldY(source.latitude))
        val r = 7.dp.toPx()
        val color = if (source.estimate) Triggered else Color.White
        drawLine(color, Offset(c.x - r, c.y - r), Offset(c.x + r, c.y + r), 3.dp.toPx())
        drawLine(color, Offset(c.x - r, c.y + r), Offset(c.x + r, c.y - r), 3.dp.toPx())
    }
}

private fun DrawScope.drawPlaces(
    map: MapData, view: Rect, zoom: Float, measurer: TextMeasurer, screen: (Float, Float) -> Offset,
) {
    val taken = ArrayList<Rect>()
    for (place in map.places) {                       // sorted: the most important first
        if (place.minZoom > zoom + 0.5f) break
        if (taken.size >= 60) break
        if (!view.contains(Offset(place.x, place.y))) continue
        if (place.kind == "country" && zoom > 5.5f) continue
        val style = when (place.kind) {
            "country" -> TextStyle(color = Color(0xFFB6C2D9), fontSize = 12.sp)
            "city" -> TextStyle(color = Color(0xFFD5DCEA), fontSize = 11.sp)
            else -> TextStyle(color = Muted, fontSize = 10.sp)
        }
        val layout = measurer.measure(place.name, style)
        val p = screen(place.x, place.y)
        val topLeft = Offset(p.x - layout.size.width / 2f, p.y - layout.size.height / 2f)
        val box = Rect(topLeft, Size(layout.size.width.toFloat(), layout.size.height.toFloat()))
        if (taken.any { it.overlaps(box) }) continue
        // a label that starts outside the canvas cannot be drawn safely
        if (topLeft.x < 0 || topLeft.y < 0 || box.right > size.width || box.bottom > size.height) continue
        taken.add(box)
        drawText(layout, topLeft = topLeft)
    }
}
