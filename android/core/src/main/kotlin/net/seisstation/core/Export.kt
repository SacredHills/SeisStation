package net.seisstation.core

import java.io.File
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToLong

object Times {
    private val millis = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US).withZone(ZoneOffset.UTC)
    private val shown = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss 'UTC'", Locale.US).withZone(ZoneOffset.UTC)

    private fun instant(t: Double) = Instant.ofEpochSecond(0, (t * 1e6).roundToLong() * 1000)

    fun iso(t: Double): String = millis.format(instant(t))
    fun display(t: Double): String = shown.format(instant(t))
    fun format(t: Double, pattern: String): String =
        DateTimeFormatter.ofPattern(pattern, Locale.US).withZone(ZoneOffset.UTC).format(instant(t))
}

/** Comma separated text, one row per sample. */
object Csv {
    fun write(segments: List<Segment>, out: OutputStream) {
        val writer = out.bufferedWriter()
        writer.write("nslc,time_utc,epoch_seconds,value\r\n")
        for (segment in Segment.merge(segments)) {
            for (i in 0 until segment.size) {
                val t = segment.start + i / segment.rate
                val v = segment.data[i]
                val value = if (segment.integer) v.toLong().toString() else v.toString()
                writer.write("${segment.nslc},${Times.iso(t)},${String.format(Locale.US, "%.6f", t)},$value\r\n")
            }
        }
        writer.flush()
    }

    fun write(segments: List<Segment>, file: File) = file.outputStream().use { write(segments, it) }
}

/** 16 bit mono PCM sound. */
object Wav {
    fun sample(value: Float): Short = (value.coerceIn(-1f, 1f) * 32767f).toInt().toShort()

    fun write(samples: FloatArray, rate: Int, out: OutputStream) {
        val size = samples.size * 2
        val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        header.put("RIFF".toByteArray()).putInt(36 + size).put("WAVE".toByteArray())
        header.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(rate).putInt(rate * 2)
            .putShort(2).putShort(16)
        header.put("data".toByteArray()).putInt(size)
        out.write(header.array())
        val block = ByteBuffer.allocate(65536).order(ByteOrder.LITTLE_ENDIAN)
        for (v in samples) {
            block.putShort(sample(v))
            if (!block.hasRemaining()) { out.write(block.array()); block.clear() }
        }
        out.write(block.array(), 0, block.position())
        out.flush()
    }
}

/** Opens SAC and miniSEED files, telling them apart by their content. */
object WaveFiles {
    fun read(bytes: ByteArray): List<Segment> {
        val sac = runCatching { Sac.read(bytes) }
        sac.getOrNull()?.let { return listOf(it) }
        return try {
            MiniSeed.read(bytes)
        } catch (e: Exception) {
            throw java.io.IOException("not a readable SAC or miniSEED file (${e.message})")
        }
    }

    fun read(files: List<File>): List<Segment> = Segment.merge(files.flatMap { read(it.readBytes()) })
}
