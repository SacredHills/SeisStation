package net.seisstation.core

import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.time.Instant
import java.time.ZoneOffset

/** A station to follow. [selector] such as "00EHZ.D"; empty asks for every channel. */
data class StreamRequest(val network: String, val station: String, val selector: String = "")

/** A channel a server offers. */
data class StreamInfo(val network: String, val station: String, val location: String, val channel: String)

class SeedLinkError(message: String) : IOException(message)

/** A minimal SeedLink 3 client in multi-station mode. */
class SeedLinkSession(
    private val host: String,
    private val port: Int,
    private val timeoutMillis: Int = 20_000,
) : AutoCloseable {
    private val socket = Socket()
    private lateinit var input: DataInputStream
    private lateinit var output: OutputStream
    @Volatile private var closed = false

    fun open(): String {
        socket.soTimeout = timeoutMillis
        socket.connect(InetSocketAddress(host, port), timeoutMillis)
        input = DataInputStream(BufferedInputStream(socket.getInputStream(), 1 shl 15))
        output = socket.getOutputStream()
        send("HELLO")
        val greeting = line(input)
        line(input)
        if (!greeting.lowercase().startsWith("seedlink")) throw SeedLinkError("not a SeedLink server: $greeting")
        return greeting
    }

    /** Everything the server carries. Only for a small server such as your own instrument. */
    fun streams(): List<StreamInfo> {
        send("INFO STREAMS")
        val xml = StringBuilder()
        val packet = ByteArray(RECORD)
        val header = ByteArray(HEADER)
        while (true) {
            input.readFully(header)
            val tag = String(header, Charsets.US_ASCII)
            if (!tag.startsWith("SLINFO")) throw SeedLinkError("the server did not answer the stream list request")
            input.readFully(packet)
            xml.append(MiniSeed.asciiPayload(packet, 0))
            if (tag[7] != '*') break
            if (xml.length > 8_000_000) throw SeedLinkError("stream list is too long")
        }
        return parseStreams(xml.toString())
    }

    /**
     * Asks for the stations and starts the data. With [since] (UTC seconds) the server is asked to
     * send what it still holds from that time on. Returns how many stations were accepted.
     */
    fun subscribe(requests: List<StreamRequest>, since: Double? = null): Int {
        var accepted = 0
        for (r in requests) {
            if (!command("STATION ${r.station} ${r.network}")) continue
            if (r.selector.isNotEmpty() && !command("SELECT ${r.selector}")) continue
            val started = since != null && command("TIME ${slTime(since)}")
            if (started || command("DATA")) accepted++
        }
        if (accepted == 0) throw SeedLinkError("the server refused the station")
        send("END")
        return accepted
    }

    /** Waits for the next data record. */
    fun next(): MiniSeedRecord {
        val header = ByteArray(HEADER)
        val record = ByteArray(RECORD)
        while (true) {
            input.readFully(header)
            if (header[0] != 'S'.code.toByte() || header[1] != 'L'.code.toByte()) {
                val text = String(header, Charsets.US_ASCII)
                throw SeedLinkError(if (text.startsWith("END") || text.startsWith("ERROR"))
                    "the server ended the stream" else "unexpected data from the server")
            }
            input.readFully(record)
            if (String(header, Charsets.US_ASCII).startsWith("SLINFO")) continue
            try {
                return MiniSeed.decode(record)
            } catch (_: MiniSeedError) {
                continue          // a damaged record is skipped, never repaired
            }
        }
    }

    override fun close() {
        closed = true
        try { socket.close() } catch (_: IOException) { }
    }

    private fun send(text: String) {
        output.write((text + "\r\n").toByteArray(Charsets.US_ASCII))
        output.flush()
    }

    private fun command(text: String): Boolean {
        send(text)
        val reply = line(input)
        if (reply == "OK") return true
        if (reply.startsWith("ERROR")) return false
        throw SeedLinkError("unexpected reply to $text: $reply")
    }

    companion object {
        private const val HEADER = 8
        private const val RECORD = 512

        fun line(input: InputStream): String {
            val text = StringBuilder()
            while (true) {
                val c = input.read()
                if (c < 0) throw SeedLinkError("the server closed the connection")
                if (c == '\n'.code) return text.toString().trim()
                text.append(c.toChar())
                if (text.length > 400) throw SeedLinkError("unexpected data from the server")
            }
        }

        fun slTime(seconds: Double): String {
            val t = Instant.ofEpochSecond(seconds.toLong()).atZone(ZoneOffset.UTC)
            return "${t.year},${t.monthValue},${t.dayOfMonth},${t.hour},${t.minute},${t.second}"
        }

        private val attribute = Regex("""(\w+)="([^"]*)"""")
        private val tag = Regex("""<(station|stream)\b([^>]*)>""")

        fun parseStreams(xml: String): List<StreamInfo> {
            val found = ArrayList<StreamInfo>()
            var network = ""
            var station = ""
            for (m in tag.findAll(xml)) {
                val a = attribute.findAll(m.groupValues[2]).associate { it.groupValues[1] to it.groupValues[2] }
                if (m.groupValues[1] == "station") {
                    network = a["network"].orEmpty().trim()
                    station = a["name"].orEmpty().trim()
                } else if (a["type"] == null || a["type"] == "D") {
                    val channel = a["seedname"].orEmpty().trim()
                    if (station.isNotEmpty() && channel.isNotEmpty())
                        found.add(StreamInfo(network, station, a["location"].orEmpty().trim(), channel))
                }
            }
            return found
        }
    }
}
