package net.seisstation.android

import net.seisstation.core.Calibration
import net.seisstation.core.DrumConfig
import net.seisstation.core.InputUnits
import org.json.JSONArray
import org.json.JSONObject

/** The drum settings and calibration profiles as text, for saving. */
object DrumStorage {
    fun write(c: DrumConfig): String = JSONObject().apply {
        put("secondsPerTurn", c.secondsPerTurn)
        put("circumferenceMm", c.circumferenceMm)
        put("widthMm", c.widthMm)
        put("advanceMm", c.advanceMm)
        put("stepped", c.stepped)
        put("frontDown", c.frontDown)
        put("leftEdge", c.leftEdge)
        put("channel", c.channel)
        put("zeroAdjustMm", c.zeroAdjustMm)
        put("maxDeflectionMm", c.maxDeflectionMm)
        put("autoZeroSeconds", c.autoZeroSeconds)
        put("damping", c.damping)
        put("penFrequency", c.penFrequency)
        put("gridMinorSeconds", c.gridMinorSeconds)
        put("gridMajorSeconds", c.gridMajorSeconds)
        put("gridAxialMm", c.gridAxialMm)
        put("tracePx", c.tracePx)
        put("traceColor", c.traceColor)
        put("gridOpacity", c.gridOpacity)
        put("fullTravel", c.fullTravel)
    }.toString()

    fun readConfig(text: String?, otherwise: DrumConfig): DrumConfig {
        val j = try { JSONObject(text ?: return otherwise) } catch (_: Exception) { return otherwise }
        val d = otherwise
        return DrumConfig(
            j.optDouble("secondsPerTurn", d.secondsPerTurn),
            j.optDouble("circumferenceMm", d.circumferenceMm),
            j.optDouble("widthMm", d.widthMm),
            j.optDouble("advanceMm", d.advanceMm),
            j.optBoolean("stepped", d.stepped),
            j.optBoolean("frontDown", d.frontDown),
            j.optBoolean("leftEdge", d.leftEdge),
            j.optString("channel", d.channel),
            j.optDouble("zeroAdjustMm", d.zeroAdjustMm),
            j.optDouble("maxDeflectionMm", d.maxDeflectionMm),
            j.optDouble("autoZeroSeconds", d.autoZeroSeconds),
            j.optDouble("damping", d.damping),
            j.optDouble("penFrequency", d.penFrequency),
            j.optDouble("gridMinorSeconds", d.gridMinorSeconds),
            j.optDouble("gridMajorSeconds", d.gridMajorSeconds),
            j.optDouble("gridAxialMm", d.gridAxialMm),
            j.optDouble("tracePx", d.tracePx),
            j.optInt("traceColor", d.traceColor),
            j.optDouble("gridOpacity", d.gridOpacity),
            j.optBoolean("fullTravel", d.fullTravel),
        ).limited()
    }

    fun write(profiles: List<Calibration>): String = JSONArray().apply {
        for (c in profiles) put(JSONObject().apply {
            put("name", c.name)
            put("units", c.units.name)
            put("physicalName", c.physicalName)
            put("sensitivity", c.sensitivity)
            put("factor", c.factor)
            put("zeroOffset", c.zeroOffset)
            put("mmPerCount", c.mmPerCount)
            put("mmPerUnit", c.mmPerUnit)
            put("stylusGain", c.stylusGain)
            put("needleSensitivity", c.needleSensitivity)
        })
    }.toString()

    /** The saved profiles; the built in ones are always there. */
    fun readProfiles(text: String?): List<Calibration> {
        val saved = ArrayList<Calibration>()
        try {
            val list = JSONArray(text ?: "[]")
            for (i in 0 until list.length()) {
                val j = list.getJSONObject(i)
                val d = Calibration()
                saved.add(Calibration(
                    j.getString("name"),
                    InputUnits.entries.firstOrNull { it.name == j.optString("units") } ?: d.units,
                    j.optString("physicalName", d.physicalName),
                    j.optDouble("sensitivity", d.sensitivity),
                    j.optDouble("factor", d.factor),
                    j.optDouble("zeroOffset", d.zeroOffset),
                    j.optDouble("mmPerCount", d.mmPerCount),
                    j.optDouble("mmPerUnit", d.mmPerUnit),
                    j.optDouble("stylusGain", d.stylusGain),
                    j.optDouble("needleSensitivity", d.needleSensitivity),
                ))
            }
        } catch (_: Exception) {
            // an unreadable list leaves the built in profiles
        }
        val names = saved.map { it.name }.toSet()
        return Calibration.BUILT_IN.filter { it.name !in names } + saved
    }
}
