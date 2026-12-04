package net.seisstation.android.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import net.seisstation.android.Engine
import net.seisstation.android.drum.DrumView
import net.seisstation.core.Calibration
import net.seisstation.core.DrumConfig
import net.seisstation.core.InputUnits
import java.util.Locale
import kotlin.math.ln
import kotlin.math.pow

/** A number typed by the user: what it sets and the range the desktop program accepts. */
private class Entry<T>(
    val label: String, val low: Double, val high: Double, val read: (T) -> Double, val write: (T, Double) -> T,
)

private fun plain(value: Double): String =
    if (value == Math.rint(value) && kotlin.math.abs(value) < 1e12) "%.0f".format(Locale.ROOT, value)
    else value.toString()

private fun number(text: String) = text.trim().replace(',', '.').toDoubleOrNull()?.takeIf { it.isFinite() }

/** Several numbers with one button that saves them all, after checking every one. */
@Composable
private fun <T> Numbers(value: T, entries: List<Entry<T>>, button: String, save: (T) -> Unit) {
    // the fields start again when the saved values change, for example after restoring defaults
    val saved = entries.map { plain(it.read(value)) }
    var message by remember { mutableStateOf("") }
    key(saved) {
        var texts by rememberSaveable { mutableStateOf(ArrayList(saved)) }
        entries.forEachIndexed { i, entry ->
            Field(entry.label, texts[i], { typed -> texts = ArrayList(texts).also { it[i] = typed } },
                Modifier.fillMaxWidth(), number = entry.low >= 0)
        }
        Button(onClick = {
            var result = value
            message = ""
            for ((i, entry) in entries.withIndex()) {
                val typed = number(texts[i])
                if (typed == null || typed < entry.low || typed > entry.high) {
                    message = "${entry.label}: enter ${plain(entry.low)} to ${plain(entry.high)}"
                    break
                }
                result = entry.write(result, typed)
            }
            if (message.isEmpty()) {
                save(result)
                message = "Saved"
            }
        }) { Text(button) }
        if (message.isNotEmpty()) Note(message)
    }
}

private val speeds = listOf(30 to "30 s", 60 to "1 min", 300 to "5 min", 900 to "15 min", 3600 to "1 h")

private val inks = listOf(
    0 to "Usual", 0xFF000000.toInt() to "Black", 0xFF1D4ED8.toInt() to "Blue", 0xFFB91C1C.toInt() to "Red",
    0xFF15803D.toInt() to "Green", 0xFF6D28D9.toInt() to "Purple",
)

@Composable
fun DrumSettings(engine: Engine, modifier: Modifier = Modifier) {
    val s by engine.settings.collectAsState()
    val store by engine.store.collectAsState()
    val channels by store.channels.collectAsState()
    val tablet = (IS_TV || LocalConfiguration.current.smallestScreenWidthDp >= 600)
    val d = s.drum
    val paper = paperSize()

    fun drum(change: (DrumConfig) -> DrumConfig) = engine.change { it.copy(drum = change(it.drum).limited()) }

    Column(
        modifier.imePadding().tvVerticalScroll().padding(horizontal = 16.dp)
            .widthIn(max = 640.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Heading("Drum")
        ChipRow {
            Chip("Flat", !s.drum3d) { engine.change { it.copy(drum3d = false) } }
            Chip("3D", s.drum3d) { engine.change { it.copy(drum3d = true) } }
        }
        if (tablet) Toggle("Show the drum on the dashboard", s.drumOnDashboard) { on ->
            engine.change { it.copy(drumOnDashboard = on) }
        } else Toggle("Show a drum on the Live screen too", s.drumOnLive) { on ->
            engine.change { it.copy(drumOnLive = on) }
        }

        Toggle("Rotate the drum: lay it on its side", s.drumRotated) { on ->
            engine.change { it.copy(drumRotated = on) }
        }
        if (!tablet) Toggle("Rotate the drum on the Live screen too", s.panelRotated) { on ->
            engine.change { it.copy(panelRotated = on) }
        }

        Heading("Trace (both drums)")
        Text("Amplitude gain ×%.3g".format(s.drumGain), color = Muted, fontSize = 13.sp)
        // a slider over a logarithmic scale, from a tenth to a hundred times
        TvSlider(
            value = (ln(s.drumGain.toDouble().coerceIn(0.1, 100.0)) / ln(10.0)).toFloat(),
            onValueChange = { v -> engine.change { it.copy(drumGain = 10.0.pow(v.toDouble()).toFloat()) } },
            valueRange = -1f..2f,
        )
        Toggle("Band-pass filter %s–%s Hz (also the waveform)".format(plain(s.filterLow), plain(s.filterHigh)),
            s.filterOn) { on -> engine.change { it.copy(filterOn = on) } }
        Note("The filter's corners are under General.")
        Note("Channel on the drum")
        ChipRow {
            Chip("Same as screen", d.channel.isEmpty()) { drum { it.copy(channel = "") } }
            (channels + listOf(d.channel).filter { it.isNotEmpty() }).distinct().forEach { c ->
                Chip(c, d.channel == c) { drum { it.copy(channel = c) } }
            }
        }
        Note("Trace colour")
        ChipRow { inks.forEach { (color, name) -> Chip(name, d.traceColor == color) { drum { it.copy(traceColor = color) } } } }
        Numbers(d, listOf(
            Entry("Trace thickness (px)", 0.5, 8.0, { it.tracePx }, { c, v -> c.copy(tracePx = v) }),
        ), "Save thickness") { new -> drum { new } }

        Toggle("Full needle travel: only the paper's edges stop it", d.fullTravel) { on ->
            drum { it.copy(fullTravel = on) }
        }

        Heading("Grid (both drums)")
        var opacity by remember(d.gridOpacity) { mutableStateOf(d.gridOpacity.toFloat()) }
        Text("Grid opacity %.0f%%".format(opacity * 100), color = Muted, fontSize = 13.sp)
        // saved when you let go, so the chart is not ruled again at every step
        TvSlider(
            value = opacity,
            onValueChange = { opacity = it },
            onValueChangeFinished = { drum { it.copy(gridOpacity = opacity.toDouble()) } },
            valueRange = 0f..1f,
        )
        Note("Fades the ruled lines only; times and labels stay as they are.")

        Heading("Flat drum")
        Note("Length of each line")
        ChipRow {
            listOf(1, 5, 10, 15, 30, 60).forEach { m ->
                Chip("$m min", s.rowMinutes == m) { engine.change { it.copy(rowMinutes = m) } }
            }
        }
        Note("Hours shown")
        ChipRow {
            listOf(1, 2, 3, 4, 5, 6).forEach { h ->
                Chip("$h h", s.drumHours == h) { engine.change { it.copy(drumHours = h) } }
            }
        }

        Heading("3D drum: view")
        Note("Drag to turn · two fingers to move · pinch to zoom · double tap to reset. " +
            "The view stays as you leave it.")
        ChipRow {
            DrumView.entries.forEach { v ->
                Chip(v.label, s.drumView == v.name) {
                    engine.drumCamera.show(v)
                    engine.change { it.copy(drumView = v.name) }
                }
            }
        }
        Toggle("Keep the needle centred", s.drumFollow) { on -> engine.change { it.copy(drumFollow = on) } }
        OutlinedButton(onClick = { engine.drumCamera.show(engine.drumCamera.view) }) { Text("Reset the view") }
        if (!tablet && s.drumOnLive) {
            Note("View of the drum on the Live screen")
            ChipRow {
                DrumView.entries.forEach { v ->
                    Chip(v.label, s.panelView == v.name) {
                        engine.panelCamera.show(v)
                        engine.change { it.copy(panelView = v.name) }
                    }
                }
            }
            Toggle("Live screen: keep the needle centred", s.panelFollow) { on ->
                engine.change { it.copy(panelFollow = on) }
            }
        }

        Heading("3D drum: sheet and motion")
        var started by remember { mutableStateOf("") }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = {
                val sheet = engine.paper(d, paper)
                synchronized(sheet) { sheet.tape.restart() }
                started = "A new sheet starts at the left edge"
            }) { Text("New sheet") }
            OutlinedButton(onClick = {
                val sheet = engine.paper(d, paper)
                synchronized(sheet) { sheet.tape.restart(history = true) }
                started = "The sheet will show the data the app holds"
            }) { Text("Fill with earlier data") }
        }
        if (started.isNotEmpty()) Note(started)
        Note("Time for one turn")
        ChipRow {
            speeds.forEach { (seconds, label) ->
                Chip(label, d.secondsPerTurn == seconds.toDouble()) {
                    drum { it.copy(secondsPerTurn = seconds.toDouble()) }
                }
            }
        }
        Note("Chart mode")
        ChipRow {
            Chip("Helical", !d.stepped) { drum { it.copy(stepped = false) } }
            Chip("Stepped", d.stepped) { drum { it.copy(stepped = true) } }
        }
        Note("The front of the drum moves")
        ChipRow {
            Chip("Up", !d.frontDown) { drum { it.copy(frontDown = false) } }
            Chip("Down", d.frontDown) { drum { it.copy(frontDown = true) } }
        }
        Note("Where the needle starts")
        ChipRow {
            Chip("Left edge", d.leftEdge) { drum { it.copy(leftEdge = true) } }
            Chip("Time of day", !d.leftEdge) { drum { it.copy(leftEdge = false) } }
        }
        Numbers(d, listOf(
            Entry("Seconds per turn", 1.0, 60000.0, { it.secondsPerTurn }, { c, v -> c.copy(secondsPerTurn = v) }),
            Entry("Speed (turns per minute)", 0.001, 60.0, { 60.0 / it.secondsPerTurn },
                // only a changed speed counts, so that it does not undo the seconds above
                { c, v -> if (kotlin.math.abs(v - 60.0 / d.secondsPerTurn) > 1e-9) c.copy(secondsPerTurn = 60.0 / v) else c }),
            Entry("Drum circumference (mm)", 100.0, 3000.0, { it.circumferenceMm },
                { c, v -> c.copy(circumferenceMm = v) }),
            Entry("Paper width (mm)", 50.0, 1500.0, { it.widthMm }, { c, v -> c.copy(widthMm = v) }),
            Entry("Paper advance per turn (mm)", 0.5, 200.0, { it.advanceMm }, { c, v -> c.copy(advanceMm = v) }),
        ), "Save motion settings") { new -> drum { new } }

        Heading("3D drum: pen")
        Numbers(d, listOf(
            Entry("Needle zero adjustment (mm)", -50.0, 50.0, { it.zeroAdjustMm },
                { c, v -> c.copy(zeroAdjustMm = v) }),
            Entry("Maximum pen deflection (mm, if full travel is off)", 0.5, 200.0, { it.maxDeflectionMm },
                { c, v -> c.copy(maxDeflectionMm = v) }),
            Entry("Auto-zero window (s, 0 = off)", 0.0, 120.0, { it.autoZeroSeconds },
                { c, v -> c.copy(autoZeroSeconds = v) }),
            Entry("Pen damping ratio (0 = off)", 0.0, 2.0, { it.damping }, { c, v -> c.copy(damping = v) }),
            Entry("Pen natural frequency (Hz)", 0.5, 45.0, { it.penFrequency },
                { c, v -> c.copy(penFrequency = v) }),
        ), "Save pen settings") { new -> drum { new } }

        Heading("3D drum: paper")
        Numbers(d, listOf(
            Entry("Fine grid spacing (s)", 0.1, 3600.0, { it.gridMinorSeconds },
                { c, v -> c.copy(gridMinorSeconds = v) }),
            Entry("Major grid spacing (s)", 0.5, 3600.0, { it.gridMajorSeconds },
                { c, v -> c.copy(gridMajorSeconds = v) }),
            Entry("Grid spacing across the paper (mm)", 1.0, 100.0, { it.gridAxialMm },
                { c, v -> c.copy(gridAxialMm = v) }),
        ), "Save grid settings") { new -> drum { new } }

        Calibrations(engine)

        Heading("Defaults")
        OutlinedButton(onClick = {
            engine.drumCamera.show(DrumView.ANGLE)
            engine.panelCamera.show(DrumView.FRONT)
            engine.change {
                it.copy(drum = DrumConfig(), drumGain = 1f, rowMinutes = 15, drumHours = 3, drumView = "ANGLE",
                    drumFollow = false, drumRotated = false, panelView = "FRONT", panelFollow = false,
                    panelRotated = false,
                    calibrationName = Calibration.AUTOMATIC_NAME)
            }
        }) { Text("Restore drum defaults") }
        Text("")
    }
}

/** Calibration profiles of your own instrument; network stations are always sized automatically. */
@Composable
private fun Calibrations(engine: Engine) {
    val s by engine.settings.collectAsState()
    val current = s.calibration
    val builtIn = Calibration.BUILT_IN.any { it.name == current.name }
    var naming by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    var name by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("") }

    fun store(changed: Calibration) = engine.change { settings ->
        settings.copy(
            calibrations = if (settings.calibrations.any { it.name == changed.name })
                settings.calibrations.map { if (it.name == changed.name) changed else it }
            else settings.calibrations + changed,
            calibrationName = changed.name,
        )
    }

    Heading("3D drum: calibration profile")
    Note("Converts your Shake's samples to pen movement. \"Automatic\" sizes the trace from the data. " +
        "Stations from the network are always sized automatically; only the two display gains apply to them.")
    ChipRow {
        s.calibrations.forEach { c ->
            Chip(c.name, c.name == current.name) { engine.change { it.copy(calibrationName = c.name) } }
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = { name = ""; message = ""; naming = true }) { Text("New copy…") }
        OutlinedButton(onClick = { deleting = true }, enabled = !builtIn) { Text("Delete") }
        OutlinedButton(onClick = {
            store(Calibration.BUILT_IN.firstOrNull { it.name == current.name }
                ?: Calibration(current.name))
        }) { Text("Restore") }
    }
    Note("Input units")
    ChipRow {
        listOf(InputUnits.AUTOMATIC to "Automatic", InputUnits.COUNTS to "Raw counts",
            InputUnits.PHYSICAL to "Physical units").forEach { (units, label) ->
            Chip(label, current.units == units) { store(current.copy(units = units)) }
        }
    }
    if (current.units == InputUnits.PHYSICAL) {
        var unit by rememberSaveable(current.name, current.physicalName) { mutableStateOf(current.physicalName) }
        Field("Physical unit name", unit, { unit = it }, Modifier.fillMaxWidth())
        OutlinedButton(onClick = { store(current.copy(physicalName = unit.trim().ifEmpty { "units" })) }) {
            Text("Save unit name")
        }
        Note("Nominal sensitivity (±10 %) of a Shake model; not a measurement of your unit.")
        ChipRow {
            Calibration.MODELS.forEach { (model, _) ->
                Chip(model, s.shakeModel == model) { engine.change { it.copy(shakeModel = model) } }
            }
        }
        val nominal = Calibration.MODELS.firstOrNull { it.first == s.shakeModel }?.second
        ChipRow {
            listOf(Triple("Velocity", nominal?.first, "m/s"), Triple("Acceleration", nominal?.second, "m/s²"),
                Triple("Pressure", nominal?.third, "Pa")).forEach { (label, value, units) ->
                if (value != null) OutlinedButton(onClick = {
                    store(current.copy(sensitivity = value, physicalName = units))
                    message = "$label sensitivity set to ${plain(value)} counts per $units"
                }) { Text("Use $label") }
            }
        }
    }
    if (message.isNotEmpty()) Note(message)
    val entries = buildList<Entry<Calibration>> {
        if (current.units != InputUnits.AUTOMATIC) add(Entry("Zero offset (counts)", -1e9, 1e9,
            { it.zeroOffset }, { c, v -> c.copy(zeroOffset = v) }))
        if (current.units == InputUnits.COUNTS) add(Entry("Pen travel per count (mm)", 1e-9, 1e4,
            { it.mmPerCount }, { c, v -> c.copy(mmPerCount = v) }))
        if (current.units == InputUnits.PHYSICAL) {
            add(Entry("Sensitivity (counts per unit)", 1e-6, 1e14, { it.sensitivity },
                { c, v -> c.copy(sensitivity = v) }))
            add(Entry("Calibration factor", 1e-6, 1e6, { it.factor }, { c, v -> c.copy(factor = v) }))
            add(Entry("Pen travel per unit (mm)", 1e-6, 1e13, { it.mmPerUnit }, { c, v -> c.copy(mmPerUnit = v) }))
        }
        add(Entry("Stylus gain (display only)", 0.001, 1000.0, { it.stylusGain },
            { c, v -> c.copy(stylusGain = v) }))
        add(Entry("Needle sensitivity (display only)", 0.001, 1000.0, { it.needleSensitivity },
            { c, v -> c.copy(needleSensitivity = v) }))
    }
    key(current.name, current.units) { Numbers(current, entries, "Save profile") { store(it) } }

    if (naming) AlertDialog(
        onDismissRequest = { naming = false },
        title = { Text("New calibration profile") },
        text = {
            Column {
                Field("Profile name", name, { name = it }, Modifier.fillMaxWidth())
                if (message.isNotEmpty()) Note(message)
            }
        },
        confirmButton = {
            TextButton(onClick = {
                val wanted = name.trim()
                when {
                    wanted.isEmpty() -> message = "Enter a name"
                    s.calibrations.any { it.name == wanted } -> message = "A profile with this name already exists"
                    else -> {
                        store(current.copy(name = wanted))
                        message = ""
                        naming = false
                    }
                }
            }) { Text("Create") }
        },
        dismissButton = { TextButton(onClick = { naming = false }) { Text("Cancel") } },
    )
    if (deleting) AlertDialog(
        onDismissRequest = { deleting = false },
        title = { Text("Delete the profile \"${current.name}\"?") },
        confirmButton = {
            TextButton(onClick = {
                engine.change { settings ->
                    settings.copy(calibrations = settings.calibrations.filter { it.name != current.name },
                        calibrationName = Calibration.AUTOMATIC_NAME)
                }
                deleting = false
            }) { Text("Delete") }
        },
        dismissButton = { TextButton(onClick = { deleting = false }) { Text("Cancel") } },
    )
}
