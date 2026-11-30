package net.seisstation.core

import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress
import java.net.SocketTimeoutException

enum class LinkState { CONNECTING, CONNECTED, RECEIVING, RETRYING, STOPPED }

interface FeedListener {
    fun data(network: String, station: String, location: String, channel: String,
             start: Double, rate: Double, samples: IntArray)

    fun state(state: LinkState, message: String)
}

/** A connection that runs on its own thread until [stop], reconnecting after failures. */
abstract class Feed(private val name: String, protected val listener: FeedListener) {
    @Volatile protected var running = false
    private var thread: Thread? = null

    fun start() {
        check(thread == null)
        running = true
        thread = Thread({ loop() }, name).apply { isDaemon = true; start() }
    }

    fun stop() {
        running = false
        interrupt()
        thread?.interrupt()
    }

    fun join(millis: Long) { thread?.join(millis) }

    protected abstract fun interrupt()

    /** Runs one connection; returns or throws when it is over. [progress] resets the retry delay. */
    protected abstract fun connectOnce(progress: () -> Unit)

    private fun loop() {
        var delay = 2000L
        while (running) {
            var problem = "connection closed"
            try {
                connectOnce { delay = 2000L }
            } catch (e: Exception) {
                problem = describe(e)
            }
            if (!running) break
            report(LinkState.RETRYING, "$problem. Trying again in ${delay / 1000} s")
            try { Thread.sleep(delay) } catch (_: InterruptedException) { break }
            delay = minOf(delay * 2, 30_000L)
        }
        listener.state(LinkState.STOPPED, "stopped")
    }

    protected fun report(state: LinkState, message: String) {
        if (running) listener.state(state, message)
    }

    private fun describe(e: Exception): String = when (e) {
        is java.net.UnknownHostException -> "cannot find ${e.message}"
        is SocketTimeoutException -> "no answer (timed out)"
        is java.net.ConnectException -> "cannot connect"
        else -> e.message ?: e.javaClass.simpleName
    }
}

/**
 * Follows stations on a SeedLink server. With no [requests] the first station the server offers is
 * used (for a single instrument, so only its address is needed).
 */
class SeedLinkFeed(
    private val host: String,
    private val port: Int,
    private val requests: List<StreamRequest>,
    listener: FeedListener,
    private val history: Double = 3600.0,
    private val clock: () -> Double = { System.currentTimeMillis() / 1000.0 },
) : Feed("seedlink-$host", listener) {
    @Volatile private var session: SeedLinkSession? = null
    private var newest = 0.0

    override fun interrupt() { session?.close() }

    override fun connectOnce(progress: () -> Unit) {
        report(LinkState.CONNECTING, "Connecting to $host:$port")
        var wanted = requests
        if (wanted.isEmpty()) {
            SeedLinkSession(host, port).use { s ->
                session = s
                s.open()
                val first = s.streams().firstOrNull() ?: throw SeedLinkError("the server lists no stations")
                wanted = listOf(StreamRequest(first.network, first.station))
            }
        }
        SeedLinkSession(host, port, 60_000).use { s ->
            session = s
            if (!running) return
            s.open()
            // fill in recent history, or only what was missed since the last connection
            val now = clock()
            val since = if (newest > now - history) newest else now - history
            s.subscribe(wanted, if (history > 0) since else null)
            report(LinkState.CONNECTED, "Connected, waiting for data")
            var receiving = false
            while (running) {
                val r = s.next()
                if (r.samples.isEmpty() || r.sampleRate <= 0) continue
                if (!receiving) {
                    receiving = true
                    progress()
                    report(LinkState.RECEIVING, "Receiving ${r.network}.${r.station}")
                }
                newest = maxOf(newest, r.start + r.samples.size / r.sampleRate)
                listener.data(r.network, r.station, r.location, r.channel, r.start, r.sampleRate, r.samples)
            }
        }
    }
}

/** Listens for the DATACAST packets a Raspberry Shake can be told to send to this device. */
class DatacastFeed(private val port: Int, listener: FeedListener) : Feed("datacast-$port", listener) {
    @Volatile private var socket: DatagramSocket? = null

    override fun interrupt() { socket?.close() }

    override fun connectOnce(progress: () -> Unit) {
        val s = DatagramSocket(null as java.net.SocketAddress?)
        socket = s
        s.use {
            s.reuseAddress = true
            try { s.bind(InetSocketAddress(port)) }
            catch (e: IOException) { throw IOException("cannot listen on UDP port $port: ${e.message}") }
            if (!running) return
            s.soTimeout = 10_000
            report(LinkState.CONNECTED, "Listening on UDP port $port")
            val buffer = ByteArray(65536)
            val rates = RateDetector()
            var receiving = false
            while (running) {
                val datagram = DatagramPacket(buffer, buffer.size)
                try {
                    s.receive(datagram)
                } catch (_: SocketTimeoutException) {
                    receiving = false
                    report(LinkState.CONNECTED, "No packets on UDP port $port yet")
                    continue
                }
                val packet = Datacast.parse(datagram.data, datagram.length) ?: continue
                val rate = rates.update(packet)
                if (rate == 0) continue
                if (!receiving) {
                    receiving = true
                    progress()
                    report(LinkState.RECEIVING, "Receiving from ${datagram.address.hostAddress}")
                }
                listener.data("", "", "", packet.channel, packet.time, rate.toDouble(), packet.samples)
            }
        }
    }
}
