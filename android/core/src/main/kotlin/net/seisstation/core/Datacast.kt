package net.seisstation.core

import kotlin.math.abs
import kotlin.math.roundToInt

/** One Raspberry Shake UDP DATACAST datagram: `{'EHZ', 1507760140.530, 614, 916, ...}` */
class DatacastPacket(val channel: String, val time: Double, val samples: IntArray)

object Datacast {
    private val shape = Regex("""^\{\s*'([A-Z0-9]{3})'\s*,\s*(\d{1,11}(?:\.\d+)?)\s*,([\s\d,\-]+)\}$""")

    /** Null for anything that is not a well formed packet. */
    fun parse(bytes: ByteArray, length: Int = bytes.size): DatacastPacket? {
        if (length <= 0 || length > 65507) return null
        val text = String(bytes, 0, length, Charsets.US_ASCII).trim { it <= ' ' }
        val match = shape.find(text) ?: return null
        val time = match.groupValues[2].toDoubleOrNull() ?: return null
        if (time <= 0) return null
        val parts = match.groupValues[3].split(',')
        val samples = IntArray(parts.size)
        for (i in parts.indices) samples[i] = parts[i].trim().toIntOrNull() ?: return null
        return DatacastPacket(match.groupValues[1], time, samples)
    }
}

/** DATACAST packets carry no sample rate: work it out from the spacing of consecutive packets. */
class RateDetector {
    private class State(var time: Double, var count: Int, var candidate: Int = 0, var rate: Int = 0)

    private val channels = HashMap<String, State>()

    /** The rate in samples per second, or 0 while it is still unknown. */
    fun update(packet: DatacastPacket): Int {
        val state = channels[packet.channel]
        if (state == null) {
            channels[packet.channel] = State(packet.time, packet.samples.size)
            return 0
        }
        val step = packet.time - state.time
        if (step > 0) {
            val estimate = (state.count / step).roundToInt()
            // two agreeing packets are required, so a lost datagram cannot change the rate
            if (estimate in 1..1000 && abs(state.count / step - estimate) < 0.02 * estimate) {
                if (estimate == state.candidate) state.rate = estimate
                state.candidate = estimate
            }
            state.time = packet.time
            state.count = packet.samples.size
        }
        return state.rate
    }
}
