package net.seisstation.android

import android.content.Context
import android.content.SharedPreferences
import net.seisstation.core.AudioSettings
import net.seisstation.core.Calibration
import net.seisstation.core.DetectorConfig
import net.seisstation.core.MatchOptions
import net.seisstation.core.RecordingSettings
import net.seisstation.core.DrumConfig
import net.seisstation.core.Home
import net.seisstation.core.RemoteStation
import net.seisstation.core.StationWatch

enum class ShakeMode(val label: String) { OFF("Off"), SEEDLINK("SeedLink"), UDP("UDP datacast") }

data class Settings(
    val shakeMode: ShakeMode = ShakeMode.OFF,
    val shakeHost: String = "",
    val shakePort: Int = 18000,
    val udpPort: Int = 8888,
    val home: Home? = null,
    val radiusKm: Double = 300.0,
    /** Far from home, list only stations at least [spreadKm] apart; [allWithinKm] around home keep every one. */
    val spreadStations: Boolean = true,
    val spreadKm: Double = 16.1,
    val allWithinKm: Double = 50.0,
    val minMagnitude: Double = 0.0,
    val localOnly: Boolean = false,
    /** How often the earthquake list is fetched from USGS while the app is in use. */
    val quakeSeconds: Int = 60,
    /** Size of the whole interface on a TV, which is seen from a distance and has far more pixels. */
    val tvScale: Float = 0.7f,
    val alertsOn: Boolean = false,
    /** A banner and a notification when your own Shake detects something strong enough. */
    val localAlerts: Boolean = true,
    val localMinRatio: Double = 5.0,
    val localCooldown: Double = 60.0,
    val alertNearby: Double = 3.0,
    val alertWorld: Double = 6.0,
    val showFaults: Boolean = false,
    val showStations: Boolean = true,
    val showRadius: Boolean = true,
    /** The map moves to new earthquakes. */
    val followNewest: Boolean = true,
    val keepScreenOn: Boolean = false,
    val filterOn: Boolean = false,
    /** Whether the spectrograms use that filter too, when it is on. */
    val filterSpectrogram: Boolean = true,
    val filterLow: Double = 0.7,
    val filterHigh: Double = 9.0,
    val waveSeconds: Int = 60,
    val rowMinutes: Int = 15,
    val drumHours: Int = 3,
    val drumGain: Float = 1f,
    val sensitivityDb: Float = 0f,
    /** Watch nearby stations for incoming waves (needs a home location). */
    val detect: Boolean = true,
    /** How many stations to watch; 0 for every one within the radius. */
    val detectStations: Int = 30,
    val detectNeeded: Int = 5,
    val detectRatio: Double = 5.0,
    val showWaves: Boolean = true,
    val drum3d: Boolean = false,
    val drumFollow: Boolean = false,
    /** The 3D drum shown on its side, so that the trace runs left to right. */
    val drumRotated: Boolean = false,
    /** Camera view of the 3D drum (the name of a DrumView). */
    val drumView: String = "ANGLE",
    /** A second drum on the phone's Live screen, with its own view. */
    val drumOnLive: Boolean = false,
    val drumOnDashboard: Boolean = true,
    val panelView: String = "FRONT",
    val panelFollow: Boolean = false,
    val panelRotated: Boolean = false,
    val drum: DrumConfig = DrumConfig(),
    val calibrations: List<Calibration> = Calibration.BUILT_IN,
    val calibrationName: String = Calibration.AUTOMATIC_NAME,
    /** Used to look up nominal sensitivities. */
    val shakeModel: String = "RS1D V7+",
    val palette: String = "Inferno",
    val railCollapsed: Boolean = false,
    /** Where the dividers were dragged to: the first part's share of the room. */
    val splits: Map<String, Float> = emptyMap(),
    /** Stations on the Watch tab, which of them show a spectrogram, and each one's sensitivity. */
    val watched: List<RemoteStation> = emptyList(),
    val watchSpectra: Set<String> = emptySet(),
    val watchSensitivity: Map<String, Float> = emptyMap(),
    /** The station shown on the main views; null for your own Shake. */
    val station: RemoteStation? = null,
    /** Event detection on your own Shake. */
    val detector: DetectorConfig = DetectorConfig(),
    /** Compare detections with the USGS catalogue. */
    val matchEvents: Boolean = true,
    val matching: MatchOptions = MatchOptions(),
    val recording: RecordingSettings = RecordingSettings(),
    val audio: AudioSettings = AudioSettings(),
    /** Keep receiving, detecting and recording when the app is not on screen. */
    val background: Boolean = false,
    /** The station code written into files when the Shake sends UDP, which does not name itself. */
    val udpStation: String = "R0000",
) {
    val calibration: Calibration
        get() = calibrations.firstOrNull { it.name == calibrationName } ?: Calibration()

    val shakeConfigured: Boolean
        get() = shakeMode == ShakeMode.UDP || (shakeMode == ShakeMode.SEEDLINK && shakeHost.isNotBlank())

    fun save(context: Context) {
        prefs(context).edit().apply {
            putString("shakeMode", shakeMode.name)
            putString("shakeHost", shakeHost)
            putInt("shakePort", shakePort)
            putInt("udpPort", udpPort)
            putString("homeLat", home?.latitude?.toString())
            putString("homeLon", home?.longitude?.toString())
            putString("radiusKm", radiusKm.toString())
            putBoolean("spreadStations", spreadStations)
            putString("spreadKm", spreadKm.toString())
            putString("allWithinKm", allWithinKm.toString())
            putString("minMagnitude", minMagnitude.toString())
            putBoolean("localOnly", localOnly)
            putInt("quakeSeconds", quakeSeconds)
            putFloat("tvScale", tvScale)
            putBoolean("alertsOn", alertsOn)
            putBoolean("localAlerts", localAlerts)
            putString("localMinRatio", localMinRatio.toString())
            putString("localCooldown", localCooldown.toString())
            putString("alertNearby", alertNearby.toString())
            putString("alertWorld", alertWorld.toString())
            putBoolean("showFaults", showFaults)
            putBoolean("showStations", showStations)
            putBoolean("showRadius", showRadius)
            putBoolean("followNewest", followNewest)
            putBoolean("keepScreenOn", keepScreenOn)
            putBoolean("filterOn", filterOn)
            putBoolean("filterSpectrogram", filterSpectrogram)
            putString("filterLow", filterLow.toString())
            putString("filterHigh", filterHigh.toString())
            putInt("waveSeconds", waveSeconds)
            putInt("rowMinutes", rowMinutes)
            putInt("drumHours", drumHours)
            putFloat("drumGain", drumGain)
            putFloat("sensitivityDb", sensitivityDb)
            putBoolean("detect", detect)
            putInt("detectStations", detectStations)
            putInt("detectNeeded", detectNeeded)
            putString("detectRatio", detectRatio.toString())
            putBoolean("showWaves", showWaves)
            putBoolean("drum3d", drum3d)
            putBoolean("drumFollow", drumFollow)
            putBoolean("drumRotated", drumRotated)
            putString("drumView", drumView)
            putBoolean("drumOnLive", drumOnLive)
            putBoolean("drumOnDashboard", drumOnDashboard)
            putString("panelView", panelView)
            putBoolean("panelFollow", panelFollow)
            putBoolean("panelRotated", panelRotated)
            putString("drumConfig", DrumStorage.write(drum))
            putString("calibrations", DrumStorage.write(calibrations))
            putString("calibrationName", calibrationName)
            putString("shakeModel", shakeModel)
            putString("palette", palette)
            putBoolean("railCollapsed", railCollapsed)
            putString("splits", splits.entries.joinToString(";") { "${it.key}=${it.value}" })
            putString("watched", watched.joinToString("\n") { write(it) })
            putString("watchSpectra", watchSpectra.joinToString(";"))
            putString("watchSensitivity", watchSensitivity.entries.joinToString(";") { "${it.key}=${it.value}" })
            putString("station", station?.let { write(it) })
            putString("detector", RecordSettings.write(detector))
            putBoolean("matchEvents", matchEvents)
            putString("matching", RecordSettings.write(matching))
            putString("recording", RecordSettings.write(recording))
            putString("audio", RecordSettings.write(audio))
            putBoolean("background", background)
            putString("udpStation", udpStation)
        }.apply()
    }

    companion object {
        private fun write(s: RemoteStation): String =
            listOf(s.network, s.code, s.location, s.channel, s.latitude, s.longitude, s.distanceKm)
                .joinToString("|")

        private fun readStation(text: String): RemoteStation? {
            val it = text.split('|').takeIf { parts -> parts.size == 7 } ?: return null
            val a = it[4].toDoubleOrNull()
            val b = it[5].toDoubleOrNull()
            return if (a == null || b == null) null
            else RemoteStation(it[0], it[1], it[2], it[3], a, b, it[6].toDoubleOrNull() ?: 0.0)
        }

        /** Numbers saved by name. */
        private fun readNumbers(text: String?): Map<String, Float> = text.orEmpty().split(";").mapNotNull { entry ->
            val value = entry.substringAfter("=", "").toFloatOrNull()
            if (value == null) null else entry.substringBefore("=") to value
        }.toMap()

        private fun prefs(context: Context): SharedPreferences =
            context.getSharedPreferences("settings", Context.MODE_PRIVATE)

        fun load(context: Context): Settings {
            val p = prefs(context)
            val d = Settings()
            fun number(key: String, fallback: Double) = p.getString(key, null)?.toDoubleOrNull() ?: fallback
            val lat = p.getString("homeLat", null)?.toDoubleOrNull()
            val lon = p.getString("homeLon", null)?.toDoubleOrNull()
            val station = p.getString("station", null)?.let { readStation(it) }
            return Settings(
                shakeMode = ShakeMode.entries.firstOrNull { it.name == p.getString("shakeMode", null) } ?: d.shakeMode,
                shakeHost = p.getString("shakeHost", d.shakeHost) ?: d.shakeHost,
                shakePort = p.getInt("shakePort", d.shakePort),
                udpPort = p.getInt("udpPort", d.udpPort),
                home = if (lat != null && lon != null) Home(lat, lon) else null,
                radiusKm = number("radiusKm", d.radiusKm),
                spreadStations = p.getBoolean("spreadStations", d.spreadStations),
                spreadKm = number("spreadKm", d.spreadKm),
                allWithinKm = number("allWithinKm", d.allWithinKm),
                minMagnitude = number("minMagnitude", d.minMagnitude),
                localOnly = p.getBoolean("localOnly", d.localOnly),
                quakeSeconds = p.getInt("quakeSeconds", d.quakeSeconds).coerceIn(15, 3600),
                tvScale = p.getFloat("tvScale", d.tvScale).coerceIn(0.4f, 1.2f),
                alertsOn = p.getBoolean("alertsOn", d.alertsOn),
                localAlerts = p.getBoolean("localAlerts", d.localAlerts),
                localMinRatio = number("localMinRatio", d.localMinRatio),
                localCooldown = number("localCooldown", d.localCooldown),
                alertNearby = number("alertNearby", d.alertNearby),
                alertWorld = number("alertWorld", d.alertWorld),
                showFaults = p.getBoolean("showFaults", d.showFaults),
                showStations = p.getBoolean("showStations", d.showStations),
                showRadius = p.getBoolean("showRadius", d.showRadius),
                followNewest = p.getBoolean("followNewest", d.followNewest),
                keepScreenOn = p.getBoolean("keepScreenOn", d.keepScreenOn),
                filterOn = p.getBoolean("filterOn", d.filterOn),
                filterSpectrogram = p.getBoolean("filterSpectrogram", d.filterSpectrogram),
                filterLow = number("filterLow", d.filterLow),
                filterHigh = number("filterHigh", d.filterHigh),
                waveSeconds = p.getInt("waveSeconds", d.waveSeconds),
                rowMinutes = p.getInt("rowMinutes", d.rowMinutes).coerceIn(1, 60),
                drumHours = p.getInt("drumHours", d.drumHours).coerceIn(1, 6),
                drumGain = p.getFloat("drumGain", d.drumGain),
                sensitivityDb = p.getFloat("sensitivityDb", d.sensitivityDb),
                detect = p.getBoolean("detect", d.detect),
                detectStations = p.getInt("detectStations", d.detectStations).coerceAtLeast(0),
                detectNeeded = p.getInt("detectNeeded", d.detectNeeded).coerceIn(3, 24),
                detectRatio = number("detectRatio", d.detectRatio),
                showWaves = p.getBoolean("showWaves", d.showWaves),
                drum3d = p.getBoolean("drum3d", d.drum3d),
                drumFollow = p.getBoolean("drumFollow", d.drumFollow),
                drumRotated = p.getBoolean("drumRotated", d.drumRotated),
                drumView = p.getString("drumView", d.drumView) ?: d.drumView,
                drumOnLive = p.getBoolean("drumOnLive", d.drumOnLive),
                drumOnDashboard = p.getBoolean("drumOnDashboard", d.drumOnDashboard),
                panelView = p.getString("panelView", d.panelView) ?: d.panelView,
                panelFollow = p.getBoolean("panelFollow", d.panelFollow),
                panelRotated = p.getBoolean("panelRotated", d.panelRotated),
                // speed and direction were saved separately by the earlier version
                drum = DrumStorage.readConfig(p.getString("drumConfig", null), d.drum.copy(
                    secondsPerTurn = p.getInt("drumPeriod", 60).toDouble(),
                    frontDown = p.getBoolean("drumDown", false),
                ).limited()),
                calibrations = DrumStorage.readProfiles(p.getString("calibrations", null)),
                calibrationName = p.getString("calibrationName", d.calibrationName) ?: d.calibrationName,
                shakeModel = p.getString("shakeModel", d.shakeModel) ?: d.shakeModel,
                palette = p.getString("palette", d.palette) ?: d.palette,
                railCollapsed = p.getBoolean("railCollapsed", d.railCollapsed),
                splits = readNumbers(p.getString("splits", "")),
                watched = p.getString("watched", "").orEmpty().split("\n").mapNotNull { readStation(it) }
                    .distinctBy { it.key }.take(StationWatch.MOST),
                watchSpectra = p.getString("watchSpectra", "").orEmpty().split(";").filter { it.isNotEmpty() }.toSet(),
                watchSensitivity = readNumbers(p.getString("watchSensitivity", "")),
                station = station,
                detector = RecordSettings.detector(p.getString("detector", null)),
                matchEvents = p.getBoolean("matchEvents", d.matchEvents),
                matching = RecordSettings.match(p.getString("matching", null)),
                recording = RecordSettings.recording(p.getString("recording", null)),
                audio = RecordSettings.audio(p.getString("audio", null)),
                background = p.getBoolean("background", d.background),
                udpStation = p.getString("udpStation", d.udpStation) ?: d.udpStation,
            )
        }
    }
}
