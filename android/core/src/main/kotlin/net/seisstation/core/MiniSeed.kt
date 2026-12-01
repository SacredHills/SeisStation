package net.seisstation.core

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.time.LocalDate
import java.time.ZoneOffset

/** One decoded miniSEED 2 data record. [start] is UTC seconds since 1970 of the first sample. */
class MiniSeedRecord(
    val network: String,
    val station: String,
    val location: String,
    val channel: String,
    val start: Double,
    val sampleRate: Double,
    val samples: IntArray,
    /** The values of a record of decimals; [samples] is then empty. */
    val decimals: DoubleArray? = null,
) {
    val key: String get() = "$network.$station.$location.$channel"
}

class MiniSeedError(message: String) : Exception(message)

/** Decoder for the record types seismic stations send: Steim1, Steim2 and plain integers. */
object MiniSeed {
    fun decode(data: ByteArray, offset: Int = 0, length: Int = data.size - offset): MiniSeedRecord {
        if (length < 64 || offset < 0 || offset + length > data.size) throw MiniSeedError("record too short")
        val b = ByteBuffer.wrap(data, offset, length).slice()
        b.order(ByteOrder.BIG_ENDIAN)
        if (b.getShort(20).toInt() !in 1900..2200) b.order(ByteOrder.LITTLE_ENDIAN)
        val year = b.getShort(20).toInt()
        val day = u16(b, 22)
        if (year !in 1900..2200 || day !in 1..366) throw MiniSeedError("not a miniSEED record")

        fun text(from: Int, count: Int) = String(data, offset + from, count, Charsets.US_ASCII).trim()
        val count = u16(b, 30)
        var rate = nominalRate(b.getShort(32).toInt(), b.getShort(34).toInt())
        val activity = b.get(36).toInt()
        val correction = b.getInt(40)
        val dataStart = u16(b, 44)
        var blockette = u16(b, 46)

        var encoding = -1
        var bigEndianData = b.order() == ByteOrder.BIG_ENDIAN
        var microseconds = 0
        var visited = 0
        while (blockette in 48..(length - 4) && visited++ < 32) {
            val type = u16(b, blockette)
            val next = u16(b, blockette + 2)
            if (type == 1000 && blockette + 7 <= length) {
                encoding = b.get(blockette + 4).toInt()
                bigEndianData = b.get(blockette + 5).toInt() == 1
            } else if (type == 100 && blockette + 8 <= length) {
                val actual = b.getFloat(blockette + 4).toDouble()
                if (actual > 0) rate = actual
            } else if (type == 1001 && blockette + 6 <= length) {
                microseconds = b.get(blockette + 5).toInt()
            }
            if (next <= blockette) break
            blockette = next
        }

        var start = LocalDate.ofYearDay(year, day).atStartOfDay(ZoneOffset.UTC).toEpochSecond().toDouble() +
            (b.get(24).toInt() and 255) * 3600 + (b.get(25).toInt() and 255) * 60 + (b.get(26).toInt() and 255) +
            u16(b, 28) / 10000.0 + microseconds / 1e6
        if (activity and 2 == 0) start += correction / 10000.0

        if (encoding < 0) throw MiniSeedError("record does not say how it is encoded")
        if (encoding == 0 || count == 0) {
            return MiniSeedRecord(text(18, 2), text(8, 5), text(13, 2), text(15, 3), start, 0.0, IntArray(0))
        }
        if (dataStart !in 48 until length) throw MiniSeedError("data offset outside the record")
        val payload = ByteBuffer.wrap(data, offset + dataStart, length - dataStart).slice()
        payload.order(if (bigEndianData) ByteOrder.BIG_ENDIAN else ByteOrder.LITTLE_ENDIAN)
        if (encoding == 4 || encoding == 5) {
            val width = if (encoding == 4) 4 else 8
            if (payload.limit() < count * width) throw MiniSeedError("record is shorter than its sample count")
            val values = DoubleArray(count) {
                if (encoding == 4) payload.getFloat(it * 4).toDouble() else payload.getDouble(it * 8)
            }
            return MiniSeedRecord(text(18, 2), text(8, 5), text(13, 2), text(15, 3), start, rate, IntArray(0), values)
        }
        val samples = when (encoding) {
            1 -> {
                if (payload.limit() < count * 2) throw MiniSeedError("record is shorter than its sample count")
                IntArray(count) { payload.getShort(it * 2).toInt() }
            }
            3 -> {
                if (payload.limit() < count * 4) throw MiniSeedError("record is shorter than its sample count")
                IntArray(count) { payload.getInt(it * 4) }
            }
            10 -> steim(payload, count, 1)
            11 -> steim(payload, count, 2)
            else -> throw MiniSeedError("unsupported data encoding $encoding")
        }
        return MiniSeedRecord(text(18, 2), text(8, 5), text(13, 2), text(15, 3), start, rate, samples)
    }

    /** Every record of a whole file, joined where contiguous. */
    fun read(bytes: ByteArray): List<Segment> {
        val segments = ArrayList<Segment>()
        var at = 0
        while (at + 64 <= bytes.size) {
            val length = recordLength(bytes, at)
            if (at + length > bytes.size) break
            val record = decode(bytes, at, length)
            val values = record.decimals
            if (record.sampleRate > 0) {
                if (values != null) {
                    segments.add(Segment(record.key, record.start, record.sampleRate, values, integer = false))
                } else if (record.samples.isNotEmpty()) {
                    segments.add(Segment.of(record.key, record.start, record.sampleRate, record.samples))
                }
            }
            at += length
        }
        if (segments.isEmpty()) throw MiniSeedError("the file holds no samples")
        return Segment.merge(segments)
    }

    /** The record length that blockette 1000 gives; 512 where a record does not say. */
    private fun recordLength(bytes: ByteArray, offset: Int): Int {
        val b = ByteBuffer.wrap(bytes, offset, bytes.size - offset).slice().order(ByteOrder.BIG_ENDIAN)
        if (b.getShort(20).toInt() !in 1900..2200) b.order(ByteOrder.LITTLE_ENDIAN)
        var blockette = u16(b, 46)
        var visited = 0
        while (blockette >= 48 && blockette + 7 <= b.limit() && visited++ < 32) {
            if (u16(b, blockette) == 1000) {
                val exponent = b.get(blockette + 6).toInt()
                if (exponent in 7..16) return 1 shl exponent
            }
            val next = u16(b, blockette + 2)
            if (next <= blockette) break
            blockette = next
        }
        return 512
    }

    /** Text carried by an ASCII record, as used by SeedLink INFO replies. */
    fun asciiPayload(data: ByteArray, offset: Int): String {
        val b = ByteBuffer.wrap(data, offset, data.size - offset).slice().order(ByteOrder.BIG_ENDIAN)
        if (b.getShort(20).toInt() !in 1900..2200) b.order(ByteOrder.LITTLE_ENDIAN)
        val count = u16(b, 30)
        val start = u16(b, 44)
        if (start < 48 || start >= b.limit()) return ""
        return String(data, offset + start, minOf(count, b.limit() - start), Charsets.US_ASCII)
    }

    private fun u16(b: ByteBuffer, at: Int) = b.getShort(at).toInt() and 0xffff

    private fun nominalRate(factor: Int, multiplier: Int): Double {
        if (factor == 0 || multiplier == 0) return 0.0
        val f = if (factor > 0) factor.toDouble() else -1.0 / factor
        return if (multiplier > 0) f * multiplier else f / -multiplier
    }

    private fun steim(p: ByteBuffer, count: Int, level: Int): IntArray {
        val out = IntArray(count)
        var n = 0
        var first = 0
        var last = 0
        var previous = 0
        val frames = p.limit() / 64

        fun add(difference: Int) {
            if (n >= count) return
            previous = if (n == 0) first else previous + difference
            out[n++] = previous
        }

        /** [number] signed values of [bits] bits each, packed into the low end of [word]. */
        fun unpack(word: Int, number: Int, bits: Int) {
            for (i in number - 1 downTo 0) add((word shl (32 - bits - i * bits)) shr (32 - bits))
        }

        var frame = 0
        while (frame < frames && n < count) {
            val control = p.getInt(frame * 64)
            for (w in 1..15) {
                val word = p.getInt(frame * 64 + w * 4)
                if (frame == 0 && w == 1) { first = word; continue }
                if (frame == 0 && w == 2) { last = word; continue }
                val code = (control ushr (30 - 2 * w)) and 3
                if (code == 0) continue
                if (code == 1) { unpack(word, 4, 8); continue }
                if (level == 1) {
                    if (code == 2) unpack(word, 2, 16) else add(word)
                } else {
                    val sub = word ushr 30
                    when {
                        code == 2 && sub == 1 -> unpack(word, 1, 30)
                        code == 2 && sub == 2 -> unpack(word, 2, 15)
                        code == 2 && sub == 3 -> unpack(word, 3, 10)
                        code == 3 && sub == 0 -> unpack(word, 5, 6)
                        code == 3 && sub == 1 -> unpack(word, 6, 5)
                        code == 3 && sub == 2 -> unpack(word, 7, 4)
                        else -> throw MiniSeedError("invalid Steim2 frame")
                    }
                }
            }
            frame++
        }
        if (n != count) throw MiniSeedError("compressed data ended after $n of $count samples")
        if (count > 0 && out[count - 1] != last) throw MiniSeedError("decompression check failed")
        return out
    }
}
