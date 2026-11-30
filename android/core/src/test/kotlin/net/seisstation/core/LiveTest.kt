package net.seisstation.core

import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Talks to the real USGS and EarthScope services; runs only when SEIS_LIVE=1. */
class LiveTest {
    private fun live() = assumeTrue(System.getenv("SEIS_LIVE") == "1")

    @Test fun usgsFeed() {
        live()
        val quakes = Usgs.parse(Http.get(Usgs.DAY_FEED))
        println("USGS: ${quakes.size} events in the last day")
        assertTrue(quakes.size > 20)
    }

    @Test fun nearbyStationsDeliverDataWithHistory() {
        live()
        val now = System.currentTimeMillis() / 1000.0
        val live = Stations.parseLive(Http.get(Stations.LIVE_STREAMS, 60_000), now)
        println("EarthScope: ${live.size} vertical streams with recent data")
        assertTrue(live.size > 500)
        val stations =
            Stations.parse(Http.get(Stations.url(34.0, -117.5, 200.0, now), 120_000), 34.0, -117.5, live)
        println("${stations.size} of them within 200 km")
        assertTrue(stations.size >= 5)
        // include stations without a location code, which are asked for differently
        val asked = (stations.take(8) + stations.filter { it.location.isEmpty() }.take(4)).distinct()
        println("asking for " + asked.joinToString { "${it.key}.${it.location}.${it.channel}" })
        val first = ConcurrentHashMap<String, Double>()
        val last = ConcurrentHashMap<String, Double>()
        val done = CountDownLatch(1)
        val listener = object : FeedListener {
            override fun data(network: String, station: String, location: String, channel: String,
                              start: Double, rate: Double, samples: IntArray) {
                val key = "$network.$station"
                first.merge(key, start) { a, b -> minOf(a, b) }
                last.merge(key, start + samples.size / rate) { a, b -> maxOf(a, b) }
                // three stations with ten minutes of history that have caught up to the present
                val caughtUp = last.keys.count {
                    last.getValue(it) - first.getValue(it) > 600 &&
                        System.currentTimeMillis() / 1000.0 - last.getValue(it) < 120
                }
                // wait for every kind of request: with and without a location code
                val ready = asked.filter { it.key in last.keys }.map { it.location.isEmpty() }.toSet()
                if (caughtUp >= 3 && ready.containsAll(asked.map { it.location.isEmpty() })) done.countDown()
            }

            override fun state(state: LinkState, message: String) = println("$state $message")
        }
        val feed = SeedLinkFeed(Stations.SERVER, Stations.PORT, asked.map { it.request }, listener, 900.0)
        feed.start()
        val ok = done.await(150, TimeUnit.SECONDS)
        feed.stop()
        for (k in last.keys.sorted()) println("$k: ${(last.getValue(k) - first.getValue(k)).toInt()} s of data")
        assertTrue("too little data", ok)
    }

    /** The wave detection's connection: many stations at once, new data only. */
    @Test fun watchedStationsStreamTogether() {
        live()
        val now = System.currentTimeMillis() / 1000.0
        val streaming = Stations.parseLive(Http.get(Stations.LIVE_STREAMS, 60_000), now)
        val near = Stations.parse(Http.get(Stations.url(34.0, -117.5, 400.0, now), 120_000), 34.0, -117.5, streaming)
        val chosen = WaveMonitor.choose(near, 30, 400.0)
        println("watching ${chosen.size} of ${near.size} stations")
        val monitor = WaveMonitor(chosen)
        val seconds = ConcurrentHashMap<String, Double>()
        val records = java.util.concurrent.atomic.AtomicInteger()
        val listener = object : FeedListener {
            override fun data(network: String, station: String, location: String, channel: String,
                              start: Double, rate: Double, samples: IntArray) {
                records.incrementAndGet()
                seconds.merge("$network.$station", samples.size / rate, Double::plus)
                monitor.add("$network.$station", channel, start, rate, samples)
            }

            override fun state(state: LinkState, message: String) = println("$state $message")
        }
        val feed = SeedLinkFeed(Stations.SERVER, Stations.PORT, chosen.map { it.request }, listener, 0.0)
        feed.start()
        var estimates = 0
        repeat(150) {
            Thread.sleep(1000)
            estimates += monitor.tick().size
        }
        feed.stop()
        val activity = monitor.activity().values.groupingBy { it }.eachCount()
        println("${seconds.size} stations sent data; $activity; $estimates estimates")
        println("${records.get()} records in 150 s, about ${records.get() * 520 * 24 / 1_000_000.0} MB per hour")
        assertTrue("too few stations", seconds.size >= chosen.size * 2 / 3)
    }
}
