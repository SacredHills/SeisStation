package net.seisstation.core

import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.time.Instant
import java.time.ZoneOffset
import kotlin.math.roundToLong

/** Writes miniSEED 2 records of 512 bytes: Steim2 for whole numbers, 32 bit decimals otherwise. */
object MiniSeedWriter {
    const val RECORD_LENGTH = 512

    fun encode(segments: List<Segment>): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        var sequence = 1
        for (segment in Segment.merge(segments)) {
            var at = 0
            while (at < segment.size) {
                val (record, used) = record(segment, at, sequence)
                out.write(record)
                at += used
                sequence = if (sequence >= 999999) 1 else sequence + 1
            }
        }
        return out.toByteArray()
    }

    /** Adds whole records to a file; an interrupted write can only damage the last one. */
    fun append(file: File, segments: List<Segment>) {
        if (segments.none { it.size > 0 }) return
        val bytes = encode(segments)
        file.parentFile?.mkdirs()
        FileOutputStream(file, true).use {
            it.write(bytes)
            it.fd.sync()
        }
    }

    fun write(file: File, segments: List<Segment>) {
        file.parentFile?.mkdirs()
        file.writeBytes(encode(segments))
    }

    /** Cuts off a partly written last record. Returns the number of bytes removed. */
    fun repair(file: File): Int {
        val excess = (file.length() % RECORD_LENGTH).toInt()
        if (excess > 0) RandomAccessFile(file, "rw").use { it.setLength(file.length() - excess) }
        return excess
    }

    private fun record(segment: Segment, from: Int, sequence: Int): Pair<ByteArray, Int> {
        val bytes = ByteArray(RECORD_LENGTH)
        val b = ByteBuffer.wrap(bytes)
        val rate = segment.rate
        val factor: Int
        val multiplier: Int
        var exact = true
        if (rate == Math.rint(rate) && rate <= 32767) {
            factor = rate.toInt(); multiplier = 1
        } else if (rate < 1 && 1 / rate == Math.rint(1 / rate) && 1 / rate <= 32767) {
            factor = -(1 / rate).toInt(); multiplier = 1
        } else {
            factor = Math.rint(rate).toInt().coerceIn(1, 32767); multiplier = 1; exact = false
        }
        val dataStart = if (exact) 64 else 128
        var used = 0
        var encoding = if (segment.integer) STEIM2 else FLOAT32
        if (encoding == STEIM2) {
            used = steim2(b, dataStart, segment.data, from)
            if (used == 0) { encoding = INT32; bytes.fill(0, dataStart) }
        }
        if (encoding != STEIM2) {
            used = minOf((RECORD_LENGTH - dataStart) / 4, segment.size - from)
            for (i in 0 until used) {
                val v = segment.data[from + i]
                if (encoding == INT32) b.putInt(dataStart + i * 4, v.toInt())
                else b.putFloat(dataStart + i * 4, v.toFloat())
            }
        }

        val codes = segment.nslc.split('.')
        fun text(at: Int, value: String, width: Int) {
            val padded = value.take(width).padEnd(width)
            for (i in 0 until width) bytes[at + i] = padded[i].code.toByte()
        }
        text(0, "%06d".format(java.util.Locale.US, sequence), 6)
        text(6, "D ", 2)
        text(8, codes.getOrElse(1) { "" }, 5)
        text(13, codes.getOrElse(2) { "" }, 2)
        text(15, codes.getOrElse(3) { "" }, 3)
        text(18, codes.getOrElse(0) { "" }, 2)
        val micros = ((segment.start + from / rate) * 1e6).roundToLong()
        val tenths = Math.floorDiv(micros, 100L)            // BTIME counts in 0.0001 s
        val rest = Math.floorMod(micros, 100L).toInt()
        val time = Instant.ofEpochSecond(Math.floorDiv(tenths, 10_000L)).atOffset(ZoneOffset.UTC)
        b.putShort(20, time.year.toShort())
        b.putShort(22, time.dayOfYear.toShort())
        b.put(24, time.hour.toByte()); b.put(25, time.minute.toByte()); b.put(26, time.second.toByte())
        b.putShort(28, Math.floorMod(tenths, 10_000L).toInt().toShort())
        b.putShort(30, used.toShort())
        b.putShort(32, factor.toShort())
        b.putShort(34, multiplier.toShort())
        b.put(39, (if (exact) 2 else 3).toByte())            // number of blockettes
        b.putShort(44, dataStart.toShort())
        b.putShort(46, 48)
        b.putShort(48, 1000); b.putShort(50, 56)
        b.put(52, encoding.toByte()); b.put(53, 1); b.put(54, 9)
        b.putShort(56, 1001); b.putShort(58, (if (exact) 0 else 64).toShort())
        b.put(61, rest.toByte())
        if (!exact) {
            b.putShort(64, 100); b.putShort(66, 0)
            b.putFloat(68, rate.toFloat())
        }
        return bytes to used
    }

    /** How many differences of how many bits go in one word, with the two bit codes that say so. */
    private class Packing(val count: Int, val bits: Int, val code: Int, val sub: Int)

    private val packings = listOf(
        Packing(7, 4, 3, 2), Packing(6, 5, 3, 1), Packing(5, 6, 3, 0), Packing(4, 8, 1, -1),
        Packing(3, 10, 2, 3), Packing(2, 15, 2, 2), Packing(1, 30, 2, 1),
    )

    /** Returns the number of samples written, or 0 when a step is too large for Steim2. */
    private fun steim2(b: ByteBuffer, dataStart: Int, data: DoubleArray, from: Int): Int {
        val frames = (RECORD_LENGTH - dataStart) / 64
        val first = data[from].toLong()
        var previous = if (from > 0) data[from - 1].toLong() else first
        var at = from
        for (frame in 0 until frames) {
            var control = 0
            val base = dataStart + frame * 64
            for (word in (if (frame == 0) 3 else 1)..15) {
                if (at >= data.size) break
                var chosen: Packing? = null
                for (p in packings) {
                    if (at + p.count > data.size) continue
                    val limit = 1L shl (p.bits - 1)
                    var last = previous
                    var fits = true
                    for (i in 0 until p.count) {
                        val value = data[at + i].toLong()
                        val difference = value - last
                        // the very first difference is not used by a reader, so it may be stored as zero
                        if ((at + i != from) && (difference < -limit || difference >= limit)) { fits = false; break }
                        last = value
                    }
                    if (fits) { chosen = p; break }
                }
                val p = chosen ?: return 0
                val mask = (1 shl p.bits) - 1
                var packed = if (p.sub >= 0) p.sub shl 30 else 0
                for (i in 0 until p.count) {
                    val value = data[at].toLong()
                    var difference = value - previous
                    val limit = 1L shl (p.bits - 1)
                    if (at == from && (difference < -limit || difference >= limit)) difference = 0
                    packed = packed or ((difference.toInt() and mask) shl ((p.count - 1 - i) * p.bits))
                    previous = value
                    at++
                }
                b.putInt(base + word * 4, packed)
                control = control or (p.code shl (30 - 2 * word))
            }
            b.putInt(base, control)
        }
        b.putInt(dataStart + 4, first.toInt())
        b.putInt(dataStart + 8, data[at - 1].toLong().toInt())
        return at - from
    }

    private const val INT32 = 3
    private const val FLOAT32 = 4
    private const val STEIM2 = 11
}
