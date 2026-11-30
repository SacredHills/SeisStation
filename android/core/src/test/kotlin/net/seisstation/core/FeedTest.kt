package net.seisstation.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.Collections
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

private class Collect(private val wanted: Int) : FeedListener {
    val samples: MutableList<Int> = Collections.synchronizedList(ArrayList())
    val states: MutableList<LinkState> = Collections.synchronizedList(ArrayList())
    val stations: MutableSet<String> = Collections.synchronizedSet(HashSet())
    val done = CountDownLatch(1)

    override fun data(network: String, station: String, location: String, channel: String,
                      start: Double, rate: Double, samples: IntArray) {
        this.samples.addAll(samples.asList())
        stations.add("$network.$station.$location.$channel")
        if (this.samples.size >= wanted) done.countDown()
    }

    override fun state(state: LinkState, message: String) { states.add(state) }
}

/** A stand-in SeedLink server for tests, replaying a recorded file. */
private class FakeServer(private val refuseTime: Boolean = false) : AutoCloseable {
    private val server = ServerSocket(0)
    val port get() = server.localPort
    val commands: MutableList<String> = Collections.synchronizedList(ArrayList())
    private val data = FakeServer::class.java.getResourceAsStream("/steim2.mseed")!!.use { it.readBytes() }

    init {
        thread(isDaemon = true) {
            while (!server.isClosed) {
                val client = try { server.accept() } catch (_: Exception) { break }
                thread(isDaemon = true) { try { serve(client) } catch (_: Exception) { } }
            }
        }
    }

    private fun serve(client: Socket) {
        val input = client.getInputStream()
        val out = client.getOutputStream()
        fun say(text: String) { out.write("$text\r\n".toByteArray()); out.flush() }
        while (true) {
            val command = SeedLinkSession.line(input)
            commands.add(command)
            when {
                command == "HELLO" -> { say("SeedLink v3.1 (test)"); say("test server") }
                command.startsWith("TIME") && refuseTime -> say("ERROR")
                command == "INFO STREAMS" -> {
                    val xml = """<?xml version="1.0"?><seedlink><station name="TEST" network="XX">
                        <stream location="00" seedname="EHZ" type="D"/></station></seedlink>""".toByteArray()
                    val record = data.copyOf(512)
                    val start = ((record[44].toInt() and 255) shl 8) or (record[45].toInt() and 255)
                    record.fill(0, start, 512)
                    xml.copyInto(record, start)
                    record[30] = (xml.size shr 8).toByte(); record[31] = xml.size.toByte()
                    out.write("SLINFO  ".toByteArray()); out.write(record); out.flush()
                }
                command == "END" -> {
                    for (i in 0 until data.size / 512) {
                        out.write(String.format("SL%06X", i).toByteArray())
                        out.write(data, i * 512, 512)
                    }
                    out.flush()
                    Thread.sleep(5000)
                    client.close()
                    return
                }
                else -> say("OK")
            }
        }
    }

    override fun close() = server.close()
}

class FeedTest {
    private val total = FeedTest::class.java.getResourceAsStream("/steim2.txt")!!
        .use { String(it.readBytes()).trim().lines().size }

    private fun run(feed: Feed, listener: Collect) {
        feed.start()
        assertTrue("no data arrived", listener.done.await(10, TimeUnit.SECONDS))
        feed.stop()
        feed.join(3000)
        assertEquals(LinkState.STOPPED, listener.states.last())
    }

    @Test fun followsNamedStationAndAsksForHistory() {
        FakeServer().use { server ->
            val c = Collect(total)
            run(SeedLinkFeed("127.0.0.1", server.port, listOf(StreamRequest("XX", "TEST", "00EHZ.D")), c,
                3600.0) { 1772604367.0 }, c)
            assertEquals(total, c.samples.size)
            assertEquals(listOf("HELLO", "STATION TEST XX", "SELECT 00EHZ.D", "TIME 2026,3,4,5,6,7", "END"),
                server.commands.toList())
            assertTrue(LinkState.RECEIVING in c.states)
        }
    }

    @Test fun findsTheStationByItselfAndFallsBackToLiveData() {
        FakeServer(refuseTime = true).use { server ->
            val c = Collect(total)
            run(SeedLinkFeed("127.0.0.1", server.port, emptyList(), c), c)
            assertEquals(setOf("XX.TEST.00.EHZ"), c.stations.toSet())
            assertTrue("INFO STREAMS" in server.commands && "STATION TEST XX" in server.commands)
            assertTrue("DATA" in server.commands)
        }
    }

    @Test fun reportsAnUnreachableServer() {
        val port = ServerSocket(0).use { it.localPort }
        val c = Collect(1)
        val feed = SeedLinkFeed("127.0.0.1", port, emptyList(), c)
        feed.start()
        Thread.sleep(800)
        feed.stop(); feed.join(3000)
        assertTrue(LinkState.RETRYING in c.states)
    }

    @Test fun receivesDatacast() {
        val port = DatagramSocket(0).use { it.localPort }
        val c = Collect(50)
        val feed = DatacastFeed(port, c)
        feed.start()
        Thread.sleep(400)
        DatagramSocket().use { s ->
            for (i in 0 until 6) {
                val text = "{'EHZ', ${1000 + i * 0.25}, ${(1..25).joinToString(", ")}}".toByteArray()
                s.send(DatagramPacket(text, text.size, InetAddress.getByName("127.0.0.1"), port))
                Thread.sleep(30)
            }
        }
        assertTrue(c.done.await(5, TimeUnit.SECONDS))
        feed.stop(); feed.join(3000)
        assertEquals(setOf("...EHZ"), c.stations.toSet())
    }
}
