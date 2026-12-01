package net.seisstation.core

import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset
import kotlin.math.roundToLong

/** Where the station is. Values that are not known are left out of files. */
data class StationInfo(val latitude: Double? = null, val longitude: Double? = null, val elevationM: Double? = null)

/** An earthquake written into file headers. It stays marked as unconfirmed. */
data class OriginInfo(
    val id: String,
    val time: Double,
    val latitude: Double,
    val longitude: Double,
    val depthKm: Double?,
    val magnitude: Double?,
)

class SacError(message: String) : Exception(message)

/**
 * SAC binary files, one per channel and continuous stretch (gaps are never filled). SAC stores 32 bit
 * decimals, which hold the Shake's 24 bit counts exactly. Only headers with known values are written.
 */
object Sac {
    private const val HEADER = 632
    private const val UNSET = -12345

    private val floatNames = listOf("delta", "depmin", "depmax", "scale", "odelta", "b", "e", "o", "a", "internal1") +
        (0..9).map { "t$it" } + "f" + (0..9).map { "resp$it" } +
        listOf("stla", "stlo", "stel", "stdp", "evla", "evlo", "evel", "evdp", "mag") + (0..9).map { "user$it" } +
        listOf("dist", "az", "baz", "gcarc", "sb", "sdelta", "depmen", "cmpaz", "cmpinc", "xminimum", "xmaximum",
            "yminimum", "ymaximum") + (1..7).map { "unused$it" }
    private val intNames = listOf("nzyear", "nzjday", "nzhour", "nzmin", "nzsec", "nzmsec", "nvhdr", "norid", "nevid",
        "npts", "nsnpts", "nwfid", "nxsize", "nysize", "unused8", "iftype", "idep", "iztype", "unused9", "iinst",
        "istreg", "ievreg", "ievtyp", "iqual", "isynth", "imagtyp", "imagsrc") + (10..17).map { "unused$it" } +
        listOf("leven", "lpspol", "lovrok", "lcalda", "unused18")
    private val textNames = listOf("kstnm", "kevnm", "khole", "ko", "ka") + (0..9).map { "kt$it" } +
        listOf("kf", "kuser0", "kuser1", "kuser2", "kcmpnm", "knetwk", "kdatrd", "kinst")

    private fun textAt(name: String): Pair<Int, Int> {
        var at = 440
        for (n in textNames) {
            val width = if (n == "kevnm") 16 else 8
            if (n == name) return at to width
            at += width
        }
        error("unknown header $name")
    }

    fun encode(segment: Segment, station: StationInfo? = null, origin: OriginInfo? = null,
               sensitivity: Double? = null, countsNote: Boolean = true): ByteArray {
        val n = segment.size
        val bytes = ByteArray(HEADER + n * 4)
        val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        for (i in 0 until 70) b.putFloat(i * 4, UNSET.toFloat())
        for (i in 0 until 40) b.putInt(280 + i * 4, if (i >= 35) 0 else UNSET)
        fun number(name: String, value: Double) = b.putFloat(floatNames.indexOf(name) * 4, value.toFloat())
        fun whole(name: String, value: Int) = b.putInt(280 + intNames.indexOf(name) * 4, value)
        fun text(name: String, value: String) {
            val (at, width) = textAt(name)
            val padded = value.take(width).padEnd(width)
            for (i in 0 until width) bytes[at + i] = padded[i].code.toByte()
        }
        for (name in textNames) text(name, "-12345")

        // the reference time keeps whole milliseconds; b carries what is left
        val micros = (segment.start * 1e6).roundToLong()
        val millis = Math.floorDiv(micros, 1000L)
        val begin = Math.floorMod(micros, 1000L) / 1e6
        val time = Instant.ofEpochMilli(millis).atOffset(ZoneOffset.UTC)
        whole("nzyear", time.year); whole("nzjday", time.dayOfYear); whole("nzhour", time.hour)
        whole("nzmin", time.minute); whole("nzsec", time.second); whole("nzmsec", time.nano / 1_000_000)
        whole("nvhdr", 6); whole("npts", n); whole("iftype", 1); whole("leven", 1); whole("lpspol", 1)
        whole("lcalda", 1)
        number("delta", 1 / segment.rate)
        number("b", begin)
        number("e", begin + maxOf(0, n - 1) / segment.rate)
        var low = Float.POSITIVE_INFINITY
        var high = Float.NEGATIVE_INFINITY
        var sum = 0.0
        for (i in 0 until n) {
            val v = segment.data[i].toFloat()
            b.putFloat(HEADER + i * 4, v)
            low = minOf(low, v); high = maxOf(high, v); sum += v
        }
        if (n > 0) { number("depmin", low.toDouble()); number("depmax", high.toDouble()); number("depmen", sum / n) }
        val codes = segment.nslc.split('.')
        text("knetwk", codes.getOrElse(0) { "" })
        text("kstnm", codes.getOrElse(1) { "" })
        if (codes.getOrElse(2) { "" }.isNotEmpty()) text("khole", codes[2])
        text("kcmpnm", codes.getOrElse(3) { "" })
        station?.latitude?.let { number("stla", it) }
        station?.longitude?.let { number("stlo", it) }
        station?.elevationM?.let { number("stel", it) }
        if (countsNote && !segment.simulated) {
            text("kuser0", "COUNTS")
            if (sensitivity != null && sensitivity != 0.0) {
                number("user0", sensitivity)           // nominal counts per SI unit
                text("kuser1", "CNTPERSI")
            }
        }
        if (segment.simulated) text("kuser2", "SIMULATD")
        if (origin != null) {
            number("o", origin.time - millis / 1000.0)
            number("evla", origin.latitude)
            number("evlo", origin.longitude)
            origin.depthKm?.let { number("evdp", it) }
            origin.magnitude?.let { number("mag", it) }
            text("kevnm", origin.id)
            text("kuser2", "UNCONFRM")
        }
        return bytes
    }

    /** One file per channel and continuous stretch, named CHA.sac, CHA_02.sac, ... */
    fun export(segments: List<Segment>, folder: File, station: StationInfo? = null, origin: OriginInfo? = null,
               sensitivities: Map<String, Double>? = null, overwrite: Boolean = false): List<File> {
        val merged = Segment.merge(segments)
        require(merged.isNotEmpty()) { "no data in the selected range" }
        folder.mkdirs()
        return names(merged).map { (name, segment) ->
            var file = File(folder, "$name.sac")
            var n = 2
            while (!overwrite && file.exists()) file = File(folder, "$name-${n++}.sac")
            file.writeBytes(encode(segment, station, origin, sensitivities?.get(segment.channel),
                countsNote = sensitivities != null))
            file
        }
    }

    /** The file name (without ".sac") of each segment of an export. */
    fun names(merged: List<Segment>): List<Pair<String, Segment>> {
        val oneStation = merged.map { it.nslc.split('.').getOrElse(1) { "" } }.distinct().size == 1
        val used = HashMap<String, Int>()
        return merged.map { segment ->
            val base = if (oneStation) segment.channel else segment.nslc.replace("..", ".").replace(".", "_")
            val count = (used[base] ?: 0) + 1
            used[base] = count
            (if (count == 1) base else "%s_%02d".format(java.util.Locale.US, base, count)) to segment
        }
    }

    private fun order(bytes: ByteArray): ByteBuffer {
        if (bytes.size < HEADER) throw SacError("the file is too short to be SAC")
        for (order in listOf(ByteOrder.LITTLE_ENDIAN, ByteOrder.BIG_ENDIAN)) {
            val b = ByteBuffer.wrap(bytes).order(order)
            if (b.getInt(280 + 6 * 4) in 6..7) return b
        }
        throw SacError("not a SAC file")
    }

    /** Every header that is set, in file order. */
    fun headers(bytes: ByteArray): List<Pair<String, String>> {
        val b = order(bytes)
        val found = ArrayList<Pair<String, String>>()
        floatNames.forEachIndexed { i, name ->
            val v = b.getFloat(i * 4)
            if (v != UNSET.toFloat() && !name.startsWith("unused") && !name.startsWith("internal"))
                found.add(name to (if (v == Math.rint(v.toDouble()).toFloat() && kotlin.math.abs(v) < 1e15f)
                    v.toLong().toString() else v.toString()))
        }
        intNames.forEachIndexed { i, name ->
            val v = b.getInt(280 + i * 4)
            if (v != UNSET && !name.startsWith("unused")) found.add(name to v.toString())
        }
        for (name in textNames) {
            val (at, width) = textAt(name)
            val v = String(bytes, at, width, Charsets.US_ASCII).trim { it <= ' ' }
            if (v.isNotEmpty() && !v.startsWith("-12345")) found.add(name to v)
        }
        return found
    }

    fun read(bytes: ByteArray): Segment {
        val b = order(bytes)
        val n = b.getInt(280 + 9 * 4)
        val delta = b.getFloat(0).toDouble()
        if (n < 0 || HEADER + n * 4L > bytes.size || !(delta > 0)) throw SacError("the SAC header does not fit the file")
        if (b.getInt(280 + 35 * 4) == 0) throw SacError("unevenly sampled SAC files are not supported")
        val values = headers(bytes).toMap()
        val year = b.getInt(280)
        val day = b.getInt(284)
        val reference = if (year == UNSET || day !in 1..366) 0.0
        else LocalDate.ofYearDay(year, day).atStartOfDay(ZoneOffset.UTC).toEpochSecond().toDouble() +
            b.getInt(288).coerceAtLeast(0) * 3600 + b.getInt(292).coerceAtLeast(0) * 60 +
            b.getInt(296).coerceAtLeast(0) + b.getInt(300).coerceAtLeast(0) / 1000.0
        val begin = b.getFloat(5 * 4).let { if (it == UNSET.toFloat()) 0.0 else it.toDouble() }
        val data = DoubleArray(n) { b.getFloat(HEADER + it * 4).toDouble() }
        val whole = data.all { it == Math.rint(it) && it >= Int.MIN_VALUE && it <= Int.MAX_VALUE }
        val nslc = listOf("knetwk", "kstnm", "khole", "kcmpnm").joinToString(".") { values[it].orEmpty() }
        // delta is a 32 bit number; round the rate so that 0.01 s means 100 samples a second
        val rate = (1 / delta).let { r -> if (kotlin.math.abs(r - Math.rint(r)) < r * 1e-6) Math.rint(r) else r }
        return Segment(nslc, reference + begin, rate, data, whole)
    }
}
