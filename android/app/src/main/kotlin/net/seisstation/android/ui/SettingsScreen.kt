package net.seisstation.android.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import net.seisstation.android.Engine
import net.seisstation.android.ShakeMode
import net.seisstation.core.Home
import java.net.Inet4Address
import java.net.NetworkInterface

private fun ownAddresses(): String = try {
    NetworkInterface.getNetworkInterfaces().toList().filter { it.isUp && !it.isLoopback }
        .flatMap { it.inetAddresses.toList() }.filterIsInstance<Inet4Address>()
        .filter { it.isSiteLocalAddress }.joinToString(" or ") { it.hostAddress.orEmpty() }
} catch (_: Exception) {
    ""
}

@Composable
fun Heading(text: String) {
    HorizontalDivider(color = Grid, modifier = Modifier.padding(top = 8.dp))
    Text(text, fontWeight = FontWeight.Bold, fontSize = 17.sp)
}

@Composable
fun Note(text: String) = Text(text, color = Muted, fontSize = 13.sp)

@Composable
fun Field(label: String, value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier,
                  number: Boolean = false) {
    // latitude and longitude need a minus sign, which the number pad of some keyboards lacks
    TvTextField(value, onChange, label, modifier, singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = if (number) KeyboardType.Number else KeyboardType.Ascii))
}

@Composable
fun Toggle(label: String, on: Boolean, onChange: (Boolean) -> Unit) {
    // the whole row is the control, so a remote can reach it and press Select anywhere on it
    var focused by remember { mutableStateOf(false) }
    Row(
        Modifier.fillMaxWidth()
            .onFocusChanged { focused = it.hasFocus }
            .border(if (IS_TV && focused) 2.dp else 0.dp, Accent, RoundedCornerShape(6.dp))
            .toggleable(on, role = Role.Switch, onValueChange = onChange)
            .padding(vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, Modifier.weight(1f))
        Switch(on, null)
    }
}

private enum class Page(val label: String) {
    GENERAL("General"), DRUM("Drum"), DETECTION("Detection"), RECORDING("Recording")
}

@Composable
fun SettingsScreen(engine: Engine, modifier: Modifier = Modifier) {
    var page by rememberSaveable { mutableStateOf(Page.GENERAL) }
    val pages = rememberSaveableStateHolder()
    Column(modifier.fillMaxSize()) {
        PrimaryTabRow(selectedTabIndex = page.ordinal, containerColor = Panel) {
            Page.entries.forEach { p ->
                Tab(selected = page == p, onClick = { page = p }, text = { Text(p.label) })
            }
        }
        pages.SaveableStateProvider(page.name) {
            val rest = Modifier.fillMaxWidth().weight(1f)
            when (page) {
                Page.GENERAL -> GeneralSettings(engine, rest)
                Page.DRUM -> DrumSettings(engine, rest)
                Page.DETECTION -> DetectionSettings(engine, rest)
                Page.RECORDING -> RecordingSettingsPage(engine, rest)
            }
        }
    }
}

@Composable
private fun GeneralSettings(engine: Engine, modifier: Modifier) {
    val s by engine.settings.collectAsState()
    val status by engine.shakeStatus.collectAsState()
    val context = LocalContext.current

    var mode by rememberSaveable { mutableStateOf(s.shakeMode) }
    var host by rememberSaveable { mutableStateOf(s.shakeHost) }
    var port by rememberSaveable { mutableStateOf(s.shakePort.toString()) }
    var udp by rememberSaveable { mutableStateOf(s.udpPort.toString()) }
    var lat by rememberSaveable(s.home) { mutableStateOf(s.home?.latitude?.let { "%.4f".format(java.util.Locale.ROOT, it) } ?: "") }
    var lon by rememberSaveable(s.home) { mutableStateOf(s.home?.longitude?.let { "%.4f".format(java.util.Locale.ROOT, it) } ?: "") }
    var radius by rememberSaveable { mutableStateOf("%.0f".format(java.util.Locale.ROOT, s.radiusKm)) }
    var low by rememberSaveable { mutableStateOf(s.filterLow.toString()) }
    var high by rememberSaveable { mutableStateOf(s.filterHigh.toString()) }
    var near by rememberSaveable { mutableStateOf(s.alertNearby.toString()) }
    var world by rememberSaveable { mutableStateOf(s.alertWorld.toString()) }
    var message by remember { mutableStateOf("") }
    var denied by remember { mutableStateOf(false) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        denied = !granted
    }

    fun number(text: String) = text.trim().replace(',', '.').toDoubleOrNull()?.takeIf { it.isFinite() }

    Column(
        modifier.imePadding().tvVerticalScroll().padding(horizontal = 16.dp)
            .widthIn(max = 640.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Heading("My Raspberry Shake")
        Note("Works on the same Wi-Fi network as the Shake.")
        ChipRow { ShakeMode.entries.forEach { m -> Chip(m.label, mode == m) { mode = m } } }
        if (mode == ShakeMode.SEEDLINK) {
            Note("Enter the Shake's IP address, as shown in your router or the desktop program. " +
                "The name rs.local often does not work on Android.")
            Field("Shake IP address", host, { host = it }, Modifier.fillMaxWidth())
            Field("SeedLink port", port, { port = it }, number = true)
        }
        if (mode == ShakeMode.UDP) {
            val address = remember { ownAddresses() }
            Note("In the Shake's settings, add a UDP datacast to this device" +
                (if (address.isEmpty()) " (no Wi-Fi address found)" else " at $address") +
                ", port as below. The device's address can change; a SeedLink connection avoids that.")
            Field("UDP port", udp, { udp = it }, number = true)
        }
        Button(onClick = {
            val p = port.trim().toIntOrNull()
            val u = udp.trim().toIntOrNull()
            message = when {
                mode == ShakeMode.SEEDLINK && host.isBlank() -> "Enter the Shake's address"
                p == null || p !in 1..65535 -> "The SeedLink port must be 1 to 65535"
                u == null || u !in 1024..65535 -> "The UDP port must be 1024 to 65535"
                else -> {
                    engine.change { it.copy(shakeMode = mode, shakeHost = host.trim(), shakePort = p, udpPort = u) }
                    "Saved"
                }
            }
        }) { Text("Save and connect") }
        Note((if (message.isEmpty()) "" else "$message. ") + status.message)

        Heading("Home location and distance")
        Note("Used for distances, nearby stations and alerts. You can also long-press the map.")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Field("Latitude", lat, { lat = it }, Modifier.weight(1f))
            Field("Longitude", lon, { lon = it }, Modifier.weight(1f))
        }
        Field("Local radius (km)", radius, { radius = it }, number = true)
        var homeMessage by remember { mutableStateOf("") }
        Button(onClick = {
            val a = number(lat)
            val b = number(lon)
            val r = number(radius)
            homeMessage = when {
                a == null || b == null || a !in -90.0..90.0 || b !in -180.0..180.0 ->
                    "Enter a latitude (-90 to 90) and a longitude (-180 to 180); west is negative"
                r == null || r < 1 -> "The radius must be at least 1 km"
                else -> {
                    engine.change { it.copy(home = Home(a, b), radiusKm = minOf(r, 20040.0)) }
                    "Saved"
                }
            }
        }) { Text("Save location") }
        if (homeMessage.isNotEmpty()) Note(homeMessage)

        Heading("Stations")
        Note("Only stations that are streaming now are listed. Far from home, a station is listed only if it is " +
            "at least the spacing below from every nearer one; every station close to home is kept.")
        Toggle("Space stations out", s.spreadStations) { on ->
            engine.change { it.copy(spreadStations = on) }
            engine.loadStations()
        }
        var spread by rememberSaveable { mutableStateOf("%.1f".format(java.util.Locale.ROOT, s.spreadKm)) }
        var allWithin by rememberSaveable { mutableStateOf("%.0f".format(java.util.Locale.ROOT, s.allWithinKm)) }
        Field("Minimum spacing (km; 10 miles is 16.1)", spread, { spread = it }, number = true)
        Field("Keep every station within (km of home)", allWithin, { allWithin = it }, number = true)
        var spreadMessage by remember { mutableStateOf("") }
        Button(onClick = {
            val a = number(spread)
            val b = number(allWithin)
            spreadMessage = if (a == null || a < 0 || b == null || b < 0) "Enter numbers of 0 or more"
            else {
                engine.change { it.copy(spreadKm = a, allWithinKm = b) }
                engine.loadStations()
                "Saved; the station list is being refreshed"
            }
        }) { Text("Save station spacing") }
        if (spreadMessage.isNotEmpty()) Note(spreadMessage)

        Heading("Earthquake list")
        Note("Check USGS for new earthquakes every")
        ChipRow {
            listOf(15 to "15 s", 30 to "30 s", 60 to "1 min", 120 to "2 min", 300 to "5 min")
                .forEach { (seconds, label) ->
                    Chip(label, s.quakeSeconds == seconds) { engine.change { it.copy(quakeSeconds = seconds) } }
                }
        }
        Note("USGS renews this list about once a minute, so checking more often only shortens the wait after " +
            "it changes. It also uses more data and battery.")

        Heading("Earthquake alerts")
        Toggle("Notify me about new earthquakes", s.alertsOn) { on ->
            if (on && Build.VERSION.SDK_INT >= 33) permission.launch(Manifest.permission.POST_NOTIFICATIONS)
            engine.change { it.copy(alertsOn = on) }
        }
        if (denied && s.alertsOn) Note("Notifications are blocked. Allow them in the phone's settings for SeisStation.")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Field("Nearby: magnitude", near, { near = it }, Modifier.weight(1f), number = true)
            Field("Anywhere: magnitude", world, { world = it }, Modifier.weight(1f), number = true)
        }
        var alertMessage by remember { mutableStateOf("") }
        Button(onClick = {
            val n = number(near)
            val w = number(world)
            alertMessage = if (n == null || w == null) "Enter two magnitudes" else {
                engine.change { it.copy(alertNearby = n, alertWorld = w) }
                "Saved"
            }
        }) { Text("Save alert limits") }
        if (alertMessage.isNotEmpty()) Note(alertMessage)
        Note("\"Nearby\" means within the local radius of home. While the app is closed it checks about every " +
            "15 minutes, and Android may delay that further. Not an early warning system.")

        Heading("Incoming wave detection")
        Toggle("Watch nearby stations while the app is open", s.detect) { on -> engine.change { it.copy(detect = on) } }
        Note("Needs a home location. Stations within the local radius are watched, together with your own " +
            "Shake if it is connected. When enough of them move at the right times, the map shows where the " +
            "waves seem to come from. This is an automatic estimate: it can be wrong or miss events, has no " +
            "magnitude, and is not an early warning system. Watching uses mobile data or Wi-Fi all the time.")
        val detection by engine.detection.collectAsState()
        Note(detection.message)
        var count by rememberSaveable { mutableStateOf(s.detectStations.toString()) }
        var needed by rememberSaveable { mutableStateOf(s.detectNeeded.toString()) }
        var ratio by rememberSaveable { mutableStateOf(s.detectRatio.toString()) }
        var detectMessage by remember { mutableStateOf("") }
        Field("Stations to watch (0 = all in range)", count, { count = it }, Modifier.fillMaxWidth(), number = true)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Field("Stations needed", needed, { needed = it }, Modifier.weight(1f), number = true)
            Field("Trigger ratio", ratio, { ratio = it }, Modifier.weight(1f), number = true)
        }
        Button(onClick = {
            val c = count.trim().toIntOrNull()
            val n = needed.trim().toIntOrNull()
            val r = number(ratio)
            detectMessage = when {
                c == null || c < 0 -> "Enter how many stations to watch, or 0 for all"
                n == null || n !in 3..24 -> "Stations needed must be 3 to 24"
                r == null || r < 2 -> "The trigger ratio must be at least 2"
                else -> {
                    engine.change { it.copy(detectStations = c, detectNeeded = n, detectRatio = r) }
                    "Saved"
                }
            }
        }) { Text("Save detection settings") }
        if (detectMessage.isNotEmpty()) Note(detectMessage)
        Toggle("Show wave circles on the map", s.showWaves) { on -> engine.change { it.copy(showWaves = on) } }

        Heading("Display")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Field("Filter low (Hz)", low, { low = it }, Modifier.weight(1f), number = true)
            Field("Filter high (Hz)", high, { high = it }, Modifier.weight(1f), number = true)
        }
        var filterMessage by remember { mutableStateOf("") }
        Button(onClick = {
            val a = number(low)
            val b = number(high)
            filterMessage = if (a == null || b == null || a < 0.01 || b <= a) "The high corner must be above the low one"
            else {
                engine.change { it.copy(filterLow = a, filterHigh = b) }
                "Saved"
            }
        }) { Text("Save filter") }
        if (filterMessage.isNotEmpty()) Note(filterMessage)
        Toggle("Use the filter on the spectrogram", s.filterSpectrogram) { on ->
            engine.change { it.copy(filterSpectrogram = on) }
        }
        Note("The Filter button above the waveform turns the filter on and off. Switch this off to keep the " +
            "spectrograms unfiltered while the waveform is filtered.")
        Note("Spectrogram colours")
        ChipRow { spectrogramPalettes.forEach { p -> Chip(p, s.palette == p) { engine.change { it.copy(palette = p) } } } }
        Toggle("Map follows the newest earthquake", s.followNewest) { on ->
            engine.mapView.moved = false
            engine.change { it.copy(followNewest = on) }
        }
        if (IS_TV) {
            Heading("TV")
            Note("Interface size: smaller shows more, including a bigger map")
            ChipRow {
                listOf(0.5f, 0.6f, 0.7f, 0.85f, 1f).forEach { v ->
                    Chip("%.0f%%".format(v * 100), kotlin.math.abs(s.tvScale - v) < 0.01f) {
                        engine.change { it.copy(tvScale = v) }
                    }
                }
            }
        }
        Toggle("Keep the screen on", s.keepScreenOn) { on -> engine.change { it.copy(keepScreenOn = on) } }

        Heading("About")
        Note("Earthquakes: U.S. Geological Survey. Live stations: EarthScope (SeedLink and station service). " +
            "Maps: Natural Earth. Faults: GEM Global Active Faults (CC BY-SA 4.0). " +
            "Amplitudes are raw counts from the instrument. Data are collected only while the app is open, unless " +
            "background recording is on (Recording).")
        Text("")
    }
}
