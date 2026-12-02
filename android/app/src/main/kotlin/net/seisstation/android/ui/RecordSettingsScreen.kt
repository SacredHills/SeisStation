package net.seisstation.android.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import net.seisstation.android.Engine
import net.seisstation.core.DetectorConfig
import net.seisstation.core.MatchOptions
import net.seisstation.core.RecordingSettings

/** A number to be typed, with the range it must lie in. */
private class NumberEntry(val label: String, val low: Double, val high: Double, initial: Double) {
    var text by mutableStateOf(
        if (initial == initial.toLong().toDouble()) initial.toLong().toString() else "$initial")
    val value: Double? get() = text.trim().replace(',', '.').toDoubleOrNull()?.takeIf { it in low..high }
}

@Composable
private fun entry(label: String, low: Double, high: Double, value: Double, version: Int) =
    remember(version) { NumberEntry(label, low, high, value) }

@Composable
private fun Entries(vararg entries: NumberEntry) {
    entries.forEach { e -> Field(e.label, e.text, { e.text = it }, Modifier.fillMaxWidth(), number = true) }
}

/** The first entry outside its range, said in words. */
private fun problem(vararg entries: NumberEntry): String? = entries.firstOrNull { it.value == null }?.let {
    "${it.label} must be ${plain(it.low)} to ${plain(it.high)}"
}

private fun plain(v: Double) = if (v == v.toLong().toDouble()) v.toLong().toString() else "$v"

@Composable
private fun SettingsColumn(modifier: Modifier, content: @Composable () -> Unit) {
    Column(modifier.imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)
        .widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) { content() }
}

@Composable
fun DetectionSettings(engine: Engine, modifier: Modifier) {
    val s by engine.settings.collectAsState()
    val d = s.detector
    var version by rememberSaveable { mutableStateOf(0) }
    var channels by remember(version) { mutableStateOf(d.channels) }
    var overrides by remember(version) { mutableStateOf(d.overrides) }
    val sta = entry("STA window (s)", 0.05, 60.0, d.staSeconds, version)
    val lta = entry("LTA window (s)", 1.0, 600.0, d.ltaSeconds, version)
    val on = entry("Trigger threshold", 1.05, 100.0, d.onThreshold, version)
    val off = entry("Deactivation threshold", 0.1, 100.0, d.offThreshold, version)
    val trigger = entry("Minimum trigger duration (s)", 0.0, 60.0, d.minTriggerSeconds, version)
    val shortest = entry("Minimum event duration (s)", 0.0, 600.0, d.minEventSeconds, version)
    val longest = entry("Maximum event duration (s)", 5.0, 7200.0, d.maxEventSeconds, version)
    val apart = entry("Event separation (s)", 0.0, 3600.0, d.separationSeconds, version)
    val low = entry("Low corner (Hz)", 0.01, 500.0, d.filterLow, version)
    val high = entry("High corner (Hz)", 0.02, 500.0, d.filterHigh, version)
    val clip = entry("Clip level (counts)", 1.0, 2147483647.0, d.clipLevel, version)
    val needed = entry("Channels required", 2.0, 8.0, d.coincidenceChannels.toDouble(), version)
    val span = entry("Coincidence window (s)", 0.1, 60.0, d.coincidenceSeconds, version)
    val tolerance = entry("P arrival tolerance (s)", 1.0, 300.0, s.matching.pTolerance, version)
    val extra = entry("Possible-match extra window (s)", 0.0, 3600.0, s.matching.extra, version)
    val distance = entry("Maximum match distance (km)", 10.0, 20040.0, s.matching.maxDistanceKm, version)
    val alertRatio = entry("Alert minimum STA/LTA", 1.0, 1000.0, s.localMinRatio, version)
    val alertCooldown = entry("Alert cooldown (s)", 0.0, 86400.0, s.localCooldown, version)
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    var message by remember { mutableStateOf("") }

    SettingsColumn(modifier) {
        Heading("Event detection on your Shake")
        Note("A detection means the signal rose suddenly above its recent level. STA/LTA cannot tell an " +
            "earthquake from traffic, doors or footsteps, and gives no magnitude.")
        Toggle("Enable STA/LTA detection", d.enabled) { v ->
            engine.change { it.copy(detector = it.detector.copy(enabled = v)) }
        }
        Field("Channels to monitor", channels, { channels = it }, Modifier.fillMaxWidth())
        Entries(sta, lta, on, off, trigger, shortest, longest, apart)
        Toggle("Band-pass before detection", d.filterEnabled) { v ->
            engine.change { it.copy(detector = it.detector.copy(filterEnabled = v)) }
        }
        Entries(low, high, clip)
        OutlinedTextField(overrides, { overrides = it }, label = { Text("Per-channel overrides (JSON)") },
            modifier = Modifier.fillMaxWidth())
        Note("Example: {\"ENZ\": {\"on_threshold\": 6, \"sta_seconds\": 0.5}}")
        Toggle("Tell me when my Shake detects something", s.localAlerts) { v ->
            if (v && Build.VERSION.SDK_INT >= 33) permission.launch(Manifest.permission.POST_NOTIFICATIONS)
            engine.change { it.copy(localAlerts = v) }
        }
        Note("A banner and a notification, only for detections with at least this STA/LTA ratio, and not more " +
            "often than the cooldown. Red lines on the waveform mark where detections started, gray lines " +
            "where they ended.")
        Entries(alertRatio, alertCooldown)
        Toggle("Require multi-channel coincidence", d.coincidenceEnabled) { v ->
            engine.change { it.copy(detector = it.detector.copy(coincidenceEnabled = v)) }
        }
        Entries(needed, span)

        Heading("Matching with the USGS catalogue")
        Toggle("Match detections against USGS", s.matchEvents) { v -> engine.change { it.copy(matchEvents = v) } }
        Note("Needs your home location (General). Matches are automatic and unconfirmed.")
        Entries(tolerance, extra, distance)

        Button(onClick = {
            val all = arrayOf(sta, lta, on, off, trigger, shortest, longest, apart, low, high, clip, needed, span,
                tolerance, extra, distance, alertRatio, alertCooldown)
            message = problem(*all) ?: when {
                low.value!! >= high.value!! -> "The low corner must be below the high corner"
                sta.value!! >= lta.value!! -> "The STA window must be shorter than the LTA window"
                DetectorConfig.parseOverrides(overrides) == null -> "The overrides are not a JSON object"
                else -> {
                    engine.change {
                        it.copy(
                            detector = it.detector.copy(
                                channels = channels.trim(), staSeconds = sta.value!!, ltaSeconds = lta.value!!,
                                onThreshold = on.value!!, offThreshold = off.value!!,
                                minTriggerSeconds = trigger.value!!, minEventSeconds = shortest.value!!,
                                maxEventSeconds = longest.value!!, separationSeconds = apart.value!!,
                                filterLow = low.value!!, filterHigh = high.value!!, clipLevel = clip.value!!,
                                overrides = overrides.trim().ifEmpty { "{}" },
                                coincidenceChannels = needed.value!!.toInt(), coincidenceSeconds = span.value!!,
                            ),
                            matching = MatchOptions(tolerance.value!!, extra.value!!, distance.value!!),
                            localMinRatio = alertRatio.value!!, localCooldown = alertCooldown.value!!,
                        )
                    }
                    "Saved"
                }
            }
        }) { Text("Save detection settings") }
        if (message.isNotEmpty()) Note(message)
        OutlinedButton(onClick = {
            engine.change {
                it.copy(detector = DetectorConfig(), matching = MatchOptions(), matchEvents = true,
                    localMinRatio = 5.0, localCooldown = 60.0)
            }
            version++
            message = "Back to the usual settings"
        }) { Text("Restore usual settings") }
    }
}

@Composable
fun RecordingSettingsPage(engine: Engine, modifier: Modifier) {
    val s by engine.settings.collectAsState()
    val r = s.recording
    val problemInBackground by engine.backgroundProblem.collectAsState()
    var version by rememberSaveable { mutableStateOf(0) }
    val pre = entry("Pre-trigger buffer (s)", 0.0, 600.0, r.preSeconds, version)
    val post = entry("Post-trigger recording (s)", 0.0, 3600.0, r.postSeconds, version)
    val flush = entry("Write to storage every (s)", 0.2, 60.0, r.flushSeconds, version)
    val keep = entry("Delete continuous data older than (days, 0 = keep)", 0.0, 36500.0,
        r.retentionDays.toDouble(), version)
    val free = entry("Stop continuous recording below free space (MB)", 0.0, 1000000.0, r.minFreeMb.toDouble(),
        version)
    var station by remember(version) { mutableStateOf(s.udpStation) }
    var message by remember { mutableStateOf("") }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}

    SettingsColumn(modifier) {
        Heading("In the background")
        Toggle("Keep detecting and recording when the app is not on screen", s.background) { v ->
            if (v && Build.VERSION.SDK_INT >= 33) permission.launch(Manifest.permission.POST_NOTIFICATIONS)
            engine.change { it.copy(background = v) }
        }
        Note("Android shows a notification while this runs, and it uses more battery; leave the device on power " +
            "for long recording. Some devices still stop background apps; allow SeisStation to run unrestricted " +
            "in the device's battery settings. It does not start by itself after a restart: open the app once.")
        problemInBackground?.let { Note(it) }

        Heading("Recording your Shake")
        Toggle("Continuous recording", r.continuous) { v ->
            engine.change { it.copy(recording = it.recording.copy(continuous = v)) }
        }
        Toggle("Record detected events", r.eventRecording) { v ->
            engine.change { it.copy(recording = it.recording.copy(eventRecording = v)) }
        }
        Note("Continuous recording of a one channel Shake at 100 samples a second takes roughly 15 MB a day.")
        Entries(pre, post, flush, keep, free)
        Field("Station code for a UDP datacast", station, { station = it }, Modifier.fillMaxWidth())
        Note("A UDP datacast does not name the station, so this is written into files. The Shake model used for " +
            "sensitivities is chosen under Drum.")
        Button(onClick = {
            val code = station.trim().uppercase()
            message = problem(pre, post, flush, keep, free)
                ?: if (!code.matches(Regex("[A-Z0-9]{1,5}"))) "The station code is 1 to 5 letters and digits"
                else {
                    engine.change {
                        it.copy(udpStation = code, recording = it.recording.copy(
                            preSeconds = pre.value!!, postSeconds = post.value!!, flushSeconds = flush.value!!,
                            retentionDays = keep.value!!.toInt(), minFreeMb = free.value!!.toInt()))
                    }
                    "Saved"
                }
        }) { Text("Save recording settings") }
        if (message.isNotEmpty()) Note(message)
        OutlinedButton(onClick = {
            engine.change { it.copy(recording = RecordingSettings()) }
            version++
            message = "Back to the usual settings"
        }) { Text("Restore usual settings") }
    }
}
