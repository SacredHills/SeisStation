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
        val stations = Stations.parse(Http.get(Stations.url(34.0, -117.5, 200.0, now), 120_000), 34.0, -117.5)
        println("EarthScope: ${stations.size} stations within 200 km")
        assertTrue(stations.size > 10)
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
                if (caughtUp >= 3) done.countDown()
            }

            override fun state(state: LinkState, message: String) = println("$state $message")
        }
        val feed = SeedLinkFeed(Stations.SERVER, Stations.PORT, stations.take(12).map { it.request }, listener, 900.0)
        feed.start()
        val ok = done.await(150, TimeUnit.SECONDS)
        feed.stop()
        for (k in last.keys.sorted()) println("$k: ${(last.getValue(k) - first.getValue(k)).toInt()} s of data")
        assertTrue("too little data", ok)
    }
}
