package net.seisstation.android

import android.content.Context
import android.content.SharedPreferences
import net.seisstation.core.Home
import net.seisstation.core.RemoteStation

enum class ShakeMode(val label: String) { OFF("Off"), SEEDLINK("SeedLink"), UDP("UDP datacast") }

data class Settings(
    val shakeMode: ShakeMode = ShakeMode.OFF,
    val shakeHost: String = "",
    val shakePort: Int = 18000,
    val udpPort: Int = 8888,
    val home: Home? = null,
    val radiusKm: Double = 300.0,
    val minMagnitude: Double = 0.0,
    val localOnly: Boolean = false,
    val alertsOn: Boolean = false,
    val alertNearby: Double = 3.0,
    val alertWorld: Double = 6.0,
    val showFaults: Boolean = false,
    val showStations: Boolean = true,
    val showRadius: Boolean = true,
    val keepScreenOn: Boolean = false,
    val filterOn: Boolean = false,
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
    /** Seconds per turn of the 3D drum. */
    val drumPeriod: Int = 60,
    val drumDown: Boolean = false,
    val drumFollow: Boolean = false,
    /** The station shown on the main views; null for your own Shake. */
    val station: RemoteStation? = null,
) {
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
            putString("minMagnitude", minMagnitude.toString())
            putBoolean("localOnly", localOnly)
            putBoolean("alertsOn", alertsOn)
            putString("alertNearby", alertNearby.toString())
            putString("alertWorld", alertWorld.toString())
            putBoolean("showFaults", showFaults)
            putBoolean("showStations", showStations)
            putBoolean("showRadius", showRadius)
            putBoolean("keepScreenOn", keepScreenOn)
            putBoolean("filterOn", filterOn)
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
            putInt("drumPeriod", drumPeriod)
            putBoolean("drumDown", drumDown)
            putBoolean("drumFollow", drumFollow)
            putString("station", station?.let {
                listOf(it.network, it.code, it.location, it.channel, it.latitude, it.longitude, it.distanceKm)
                    .joinToString("|")
            })
        }.apply()
    }

    companion object {
        private fun prefs(context: Context): SharedPreferences =
            context.getSharedPreferences("settings", Context.MODE_PRIVATE)

        fun load(context: Context): Settings {
            val p = prefs(context)
            val d = Settings()
            fun number(key: String, fallback: Double) = p.getString(key, null)?.toDoubleOrNull() ?: fallback
            val lat = p.getString("homeLat", null)?.toDoubleOrNull()
            val lon = p.getString("homeLon", null)?.toDoubleOrNull()
            val station = p.getString("station", null)?.split('|')?.takeIf { it.size == 7 }?.let {
                val a = it[4].toDoubleOrNull()
                val b = it[5].toDoubleOrNull()
                if (a == null || b == null) null
                else RemoteStation(it[0], it[1], it[2], it[3], a, b, it[6].toDoubleOrNull() ?: 0.0)
            }
            return Settings(
                shakeMode = ShakeMode.entries.firstOrNull { it.name == p.getString("shakeMode", null) } ?: d.shakeMode,
                shakeHost = p.getString("shakeHost", d.shakeHost) ?: d.shakeHost,
                shakePort = p.getInt("shakePort", d.shakePort),
                udpPort = p.getInt("udpPort", d.udpPort),
                home = if (lat != null && lon != null) Home(lat, lon) else null,
                radiusKm = number("radiusKm", d.radiusKm),
                minMagnitude = number("minMagnitude", d.minMagnitude),
                localOnly = p.getBoolean("localOnly", d.localOnly),
                alertsOn = p.getBoolean("alertsOn", d.alertsOn),
                alertNearby = number("alertNearby", d.alertNearby),
                alertWorld = number("alertWorld", d.alertWorld),
                showFaults = p.getBoolean("showFaults", d.showFaults),
                showStations = p.getBoolean("showStations", d.showStations),
                showRadius = p.getBoolean("showRadius", d.showRadius),
                keepScreenOn = p.getBoolean("keepScreenOn", d.keepScreenOn),
                filterOn = p.getBoolean("filterOn", d.filterOn),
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
                drumPeriod = p.getInt("drumPeriod", d.drumPeriod).coerceIn(10, 3600),
                drumDown = p.getBoolean("drumDown", d.drumDown),
                drumFollow = p.getBoolean("drumFollow", d.drumFollow),
                station = station,
            )
        }
    }
}
