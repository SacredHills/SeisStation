package net.seisstation.android

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import net.seisstation.android.drum.Camera
import net.seisstation.android.drum.DrumPaper
import net.seisstation.android.drum.DrumView
import net.seisstation.core.DrumConfig
import net.seisstation.core.DatacastFeed
import net.seisstation.core.Estimate
import net.seisstation.core.StationActivity
import net.seisstation.core.WaveMonitor
import net.seisstation.core.Feed
import net.seisstation.core.FeedListener
import net.seisstation.core.Http
import net.seisstation.core.LinkState
import net.seisstation.core.Quake
import net.seisstation.core.RemoteStation
import net.seisstation.core.SampleBuffer
import net.seisstation.core.Segment
import net.seisstation.core.SeedLinkFeed
import net.seisstation.core.Stations
import net.seisstation.core.spreadOut
import net.seisstation.core.StationWatch
import net.seisstation.core.Usgs
import java.util.concurrent.ConcurrentHashMap

data class LinkStatus(val state: LinkState = LinkState.STOPPED, val message: String = "Not connected")

data class QuakeState(
    val quakes: List<Quake> = emptyList(),
    val updated: Long = 0,
    val loading: Boolean = false,
    val error: String? = null,
)

data class StationState(
    val stations: List<RemoteStation> = emptyList(),
    val loading: Boolean = false,
    val error: String? = null,
)

enum class EventsPage(val label: String) { DETECTIONS("Detections"), RECORDINGS("Recordings"), AUDIO("Audio") }

/** The map as you left it. */
class MapMemory {
    var started = false
    var centerX by mutableStateOf(0f)
    var centerY by mutableStateOf(0f)
    var zoom by mutableStateOf(0f)

    /** You moved the map yourself, so new events leave it alone until you press Latest or Follow. */
    var moved by mutableStateOf(false)
    var followed = ""
    var followedEstimate = 0

    /** Where the view was before a possible earthquake took it, and when it should go back (0 = not waiting). */
    var beforeX = 0f
    var beforeY = 0f
    var beforeZoom = 0f
    var holdUntil = 0.0
    var lastSelected = ""
}

/** What the watch on nearby stations has found. Estimates are automatic and unconfirmed. */
data class DetectionState(
    val estimates: List<Estimate> = emptyList(),
    val activity: Map<String, StationActivity> = emptyMap(),
    val message: String = "",
)

/** The data received from one station, one buffer of [seconds] per channel. */
class ChannelStore(private val seconds: Double = SECONDS) {
    private val buffers = ConcurrentHashMap<String, SampleBuffer>()
    private val codes = ConcurrentHashMap<String, String>()
    private val mutableChannels = MutableStateFlow<List<String>>(emptyList())
    private val mutableName = MutableStateFlow("")
    val channels: StateFlow<List<String>> = mutableChannels.asStateFlow()
    val name: StateFlow<String> = mutableName.asStateFlow()

    fun buffer(channel: String): SampleBuffer? = buffers[channel]

    fun add(network: String, station: String, channel: String, start: Double, rate: Double, samples: IntArray) {
        if (station.isNotEmpty()) mutableName.value = "$network.$station"
        bufferFor(channel)?.add(start, rate, samples)
    }

    /** Data read from a recording. */
    fun add(segment: Segment) {
        val parts = segment.nslc.split('.')
        if (parts.size == 4 && parts[1].isNotEmpty()) mutableName.value = "${parts[0]}.${parts[1]}"
        codes[segment.channel] = segment.nslc
        bufferFor(segment.channel)?.addValues(segment.start, segment.rate, segment.data)
    }

    /** The full code "network.station.location.channel" of a channel, as far as it is known. */
    fun code(channel: String): String = codes[channel] ?: "...$channel"

    fun name(channel: String, nslc: String) { codes[channel] = nslc }

    private fun bufferFor(channel: String): SampleBuffer? {
        if (!buffers.containsKey(channel)) {
            if (buffers.size >= MAX_CHANNELS) return null
            buffers.putIfAbsent(channel, SampleBuffer(seconds))
            mutableChannels.value = buffers.keys.sortedWith(compareBy({ order(it) }, { it }))
        }
        return buffers[channel]
    }

    fun oldest(): Double = buffers.values.filter { !it.isEmpty() }.minOfOrNull { it.startTime() } ?: 0.0

    fun newest(): Double = buffers.values.maxOfOrNull { it.endTime() } ?: 0.0

    /** Vertical ground motion first. */
    private fun order(channel: String) = when {
        channel.endsWith("HZ") -> 0
        channel.endsWith("Z") -> 1
        channel.startsWith("EH") || channel.startsWith("EN") -> 2
        else -> 3
    }

    companion object {
        const val SECONDS = 6 * 3600.0
        const val MAX_CHANNELS = 8
    }
}

/** Seconds of earlier data asked for when the Watch tab opens: its charts and the detector's warm up. */
private const val WATCH_HISTORY = 150.0

/**
 * Holds the connections and data. Connections run while the app is on screen; your own Shake also stays
 * connected in the background while the background service holds it.
 */
class Engine(private val context: Context) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val mutableSettings = MutableStateFlow(Settings.load(context))
    val settings: StateFlow<Settings> = mutableSettings.asStateFlow()

    var shake = ChannelStore()
        private set
    private var network = ChannelStore()
    private val mutableStore = MutableStateFlow(if (settings.value.station == null) shake else network)

    /** The data shown on the waveform, spectrogram and drum. */
    val store: StateFlow<ChannelStore> = mutableStore.asStateFlow()

    val channel = MutableStateFlow("")
    val shakeStatus = MutableStateFlow(LinkStatus())
    val stationStatus = MutableStateFlow(LinkStatus())
    val quakes = MutableStateFlow(QuakeState())
    val stations = MutableStateFlow(StationState())
    val alert = MutableStateFlow<Quake?>(null)

    /** Your own Shake has just detected something strong enough to tell you about. */
    val detectionAlert = MutableStateFlow<net.seisstation.core.Detection?>(null)
    private val alerted = HashSet<Long>()
    private var lastLocalAlert = 0.0

    /** Set by the list or the map; the map moves to it. */
    val selectedQuake = MutableStateFlow<String?>(null)

    private var drumPaper: DrumPaper? = null

    /** The sheet on the 3D drum, kept while you look at other screens; a new paper size needs a new one. */
    fun paper(config: DrumConfig, largest: Int): DrumPaper {
        val current = drumPaper
        if (current != null && current.circumferenceMm == config.circumferenceMm &&
            current.widthMm == config.widthMm) return current
        return DrumPaper(largest, config.circumferenceMm, config.widthMm).also { drumPaper = it }
    }

    // how you left the drum and the map; changing tabs does not reset them
    val drumCamera by lazy { Camera(view(settings.value.drumView)) }
    val panelCamera by lazy { Camera(view(settings.value.panelView)) }
    val mapView = MapMemory()

    private fun view(name: String) = DrumView.entries.firstOrNull { it.name == name } ?: DrumView.ANGLE

    val detection = MutableStateFlow(DetectionState())

    /** A possible earthquake just found, for the banner. */
    val possible = MutableStateFlow<Estimate?>(null)

    /** The data of the stations on the Watch tab, while it is open. */
    val watch = MutableStateFlow<StationWatch?>(null)
    val watchStatus = MutableStateFlow(LinkStatus())
    private var watchFeed: Feed? = null
    private var watchSetup = ""
    private var watchShown = false

    fun showWatch(shown: Boolean) {
        watchShown = shown
        updateWatch()
    }

    /** Streams the watched stations only while they are on screen. */
    private fun updateWatch() {
        val s = settings.value
        val list = if (active && watchShown) s.watched else emptyList()
        val setup = if (list.isEmpty()) "" else "${s.detectRatio} " + list.joinToString { it.key + it.channel }
        if (setup == watchSetup) return
        watchSetup = setup
        watchFeed?.stop(); watchFeed = null
        watchStatus.value = LinkStatus()
        if (list.isEmpty()) {
            watch.value = null
            return
        }
        val data = StationWatch(list, s.detectRatio)
        watch.value = data
        lateinit var feed: Feed
        val listener = object : FeedListener {
            override fun data(network: String, station: String, location: String, channel: String,
                              start: Double, rate: Double, samples: IntArray) {
                data.add("$network.$station", channel, start, rate, samples)
            }

            override fun state(state: LinkState, message: String) {
                if (watchFeed === feed) watchStatus.value = LinkStatus(state, message)
            }
        }
        feed = SeedLinkFeed(Stations.SERVER, Stations.PORT, list.map { it.request }, listener, WATCH_HISTORY)
        watchFeed = feed
        feed.start()
    }

    @Volatile private var monitor: WaveMonitor? = null
    private var monitorSetup = ""
    private var monitorFeed: Feed? = null
    private var monitorStatus = LinkStatus()
    private var watching: Job? = null

    val logbook = Logbook(context) { settings.value }

    /** Name of the nearest town for station labels. */
    private val towns: net.seisstation.core.Places by lazy {
        net.seisstation.core.Places(context.assets.open("places.tsv").bufferedReader().use { it.readText() })
    }
    private val townLabels = java.util.concurrent.ConcurrentHashMap<String, String>()
    fun townLabel(latitude: Double, longitude: Double): String =
        townLabels.getOrPut("%.3f,%.3f".format(java.util.Locale.ROOT, latitude, longitude)) { towns.label(latitude, longitude) }

    init {
        logbook.onDetection = { _, found -> localAlert(found) }
    }

    /** At the start, and again at the end if only then it proves strong enough; once for each detection. */
    @Synchronized
    private fun localAlert(found: net.seisstation.core.Detection) {
        val s = settings.value
        if (!s.localAlerts || found.id in alerted || found.peakRatio < s.localMinRatio) return
        val now = System.currentTimeMillis() / 1000.0
        if (now - lastLocalAlert < s.localCooldown) return
        alerted.add(found.id)
        lastLocalAlert = now
        detectionAlert.value = found
        Alerts.local(context, found)
    }
    val sound = SoundPlayer()

    /** The page of the Events tab, and the detection opened on it. */
    val eventsPage = MutableStateFlow(EventsPage.DETECTIONS)
    val openedEvent = MutableStateFlow<Long?>(null)

    /** The recording being replayed and the audio being listened to, kept while you look at other screens. */
    val replay = MutableStateFlow<Replay?>(null)
    val audio = AudioState()

    /** Why background recording could not start. */
    val backgroundProblem = MutableStateFlow<String?>(null)

    /** True while the background service keeps your station connected. */
    private var held = false
    private var shakeFeed: Feed? = null
    private var stationFeed: Feed? = null
    private var polling: Job? = null
    private var active = false

    private fun poll() {
        if (polling?.isActive == true) return
        polling = scope.launch {
            while (isActive) {
                refreshQuakes()
                // counted a second at a time, so that a new interval applies straight away
                var waited = 0
                while (waited < settings.value.quakeSeconds) {
                    delay(1000)
                    waited++
                }
            }
        }
    }

    /** The background service started: your Shake stays connected when the screen is left. */
    fun hold() {
        held = true
        logbook.start()
        if (shakeFeed == null) connectShake()
        poll()
    }

    fun release() {
        held = false
        if (!active) disconnect()
    }

    private fun disconnect() {
        polling?.cancel()
        shakeFeed?.stop(); shakeFeed = null
        shakeStatus.value = LinkStatus()
        logbook.pause()
    }

    fun start() {
        if (active) return
        active = true
        logbook.start()
        if (shakeFeed == null) connectShake()
        connectStation()
        poll()
        if (stations.value.stations.isEmpty() && settings.value.home != null) loadStations()
        updateMonitor()
        updateWatch()
        watching = scope.launch {
            while (isActive) {
                watch()
                delay(1000)
            }
        }
    }

    fun stop() {
        active = false
        watching?.cancel()
        monitorFeed?.stop(); monitorFeed = null
        monitorStatus = LinkStatus()
        stationFeed?.stop(); stationFeed = null
        stationStatus.value = LinkStatus()
        sound.stop()
        updateWatch()
        if (!held) disconnect()
    }

    fun change(transform: (Settings) -> Settings) {
        val old = settings.value
        val new = transform(old)
        if (new == old) return
        mutableSettings.value = new
        new.save(context)
        val shakeChanged = old.shakeMode != new.shakeMode || old.shakeHost != new.shakeHost ||
            old.shakePort != new.shakePort || old.udpPort != new.udpPort
        if (shakeChanged) {
            logbook.stationChanged()
            shake = ChannelStore()
            if (new.station == null) { mutableStore.value = shake; channel.value = "" }
        }
        if (old.station?.key != new.station?.key) {
            network = ChannelStore()
            mutableStore.value = if (new.station == null) shake else network
            channel.value = ""
        }
        if (old.detector != new.detector || old.recording != new.recording) logbook.configure()
        if ((active || held) && (shakeChanged || new.drumHours > old.drumHours)) connectShake()
        if (active) {
            if (old.station?.key != new.station?.key || new.drumHours > old.drumHours) connectStation()
        }
        if (old.alertsOn != new.alertsOn) {
            if (new.alertsOn) Alerts.forget(context)
            Alerts.schedule(context, new.alertsOn)
        }
        if (old.home != new.home || old.radiusKm != new.radiusKm) {
            stations.value = StationState()
            if (active && new.home != null) loadStations()
        }
        updateMonitor()
        updateWatch()
    }

    /** Starts, replaces or ends the watch on nearby stations to match the settings and station list. */
    private fun updateMonitor() {
        val s = settings.value
        val list = stations.value.stations
        val chosen = if (s.detect && s.home != null) WaveMonitor.choose(list, s.detectStations, s.radiusKm)
        else emptyList()
        val setup = if (chosen.isEmpty()) "" else
            "${s.detectRatio} ${s.detectNeeded} ${s.home} " + chosen.joinToString { it.key + it.channel }
        if (setup != monitorSetup) {
            monitorSetup = setup
            monitorFeed?.stop(); monitorFeed = null
            monitorStatus = LinkStatus()
            // while the list is being fetched again, what was found stays on the map
            monitor = if (chosen.isEmpty()) null else WaveMonitor(chosen, s.detectRatio, s.detectNeeded)
            possible.value = null
        }
        val current = monitor
        if (active && current != null && monitorFeed == null) {
            lateinit var feed: Feed
            val listener = object : FeedListener {
                override fun data(network: String, station: String, location: String, channel: String,
                                  start: Double, rate: Double, samples: IntArray) {
                    current.add("$network.$station", channel, start, rate, samples)
                }

                override fun state(state: LinkState, message: String) {
                    if (monitorFeed === feed) monitorStatus = LinkStatus(state, message)
                }
            }
            feed = SeedLinkFeed(Stations.SERVER, Stations.PORT, current.stations.map { it.request }, listener, 0.0)
            monitorFeed = feed
            feed.start()
        }
        if (current == null) detection.value = DetectionState(message = idleMessage())
    }

    private fun idleMessage(): String {
        val s = settings.value
        val list = stations.value
        return when {
            !s.detect -> "Wave detection is off"
            s.home == null -> "Set your home location to watch for incoming waves"
            list.loading -> "Finding stations to watch…"
            else -> list.error ?: "No stations to watch"
        }
    }

    /** One pass over the watched stations, once a second. */
    private suspend fun watch() {
        val current = monitor
        if (current == null) {
            detection.value = DetectionState(message = idleMessage())
            return
        }
        val found = withContext(Dispatchers.Default) { current.tick() }
        if (monitor !== current) return
        val activity = current.activity()
        val sending = activity.values.count { it != StationActivity.SILENT }
        val needed = settings.value.detectNeeded
        val message = when {
            current.stations.size < needed ->
                "Only ${current.stations.size} stations in range; $needed are needed. Try a larger radius."
            sending == 0 -> "Watching ${current.stations.size} stations: ${monitorStatus.message.lowercase()}"
            else -> "Watching ${current.stations.size} stations, $sending sending data"
        }
        detection.value = DetectionState(current.estimates(), activity, message)
        found.lastOrNull()?.let { possible.value = it }
    }

    fun showStation(station: RemoteStation?) = change { it.copy(station = station) }

    /** How far back to ask the server: only what is missing. */
    private fun historyFor(store: ChannelStore): Double {
        val now = System.currentTimeMillis() / 1000.0
        val wanted = settings.value.drumHours * 3600.0
        val oldest = store.oldest()
        return if (oldest > 0 && oldest <= now - wanted + 120) (now - store.newest()).coerceIn(1.0, wanted)
        else wanted
    }

    private fun listener(store: ChannelStore, status: MutableStateFlow<LinkStatus>, current: () -> Feed?,
                         self: () -> Feed) = object : FeedListener {
        override fun data(network: String, station: String, location: String, channel: String,
                          start: Double, rate: Double, samples: IntArray) {
            store.add(network, station, channel, start, rate, samples)
        }

        override fun state(state: LinkState, message: String) {
            if (current() === self()) status.value = LinkStatus(state, message)
        }
    }

    private fun connectShake() {
        shakeFeed?.stop(); shakeFeed = null
        val s = settings.value
        if (!s.shakeConfigured) {
            shakeStatus.value = LinkStatus(LinkState.STOPPED, "Your Shake is not set up (see Settings)")
            return
        }
        lateinit var feed: Feed
        val store = shake
        val show = listener(store, shakeStatus, { shakeFeed }, { feed })
        val listener = object : FeedListener by show {
            override fun data(network: String, station: String, location: String, channel: String,
                              start: Double, rate: Double, samples: IntArray) {
                show.data(network, station, location, channel, start, rate, samples)
                // a UDP datacast does not say which station it comes from
                val named = station.isNotEmpty()
                val nslc = "${if (named) network else "AM"}.${if (named) station else settings.value.udpStation}." +
                    "${if (named) location else "00"}.$channel"
                store.name(channel, nslc)
                if (rate > 0 && samples.isNotEmpty()) logbook.add(Segment.of(nslc, start, rate, samples))
                // your own vertical channel helps to place the source
                val home = settings.value.home
                if (home != null && channel.endsWith("HZ")) {
                    val key = if (station.isEmpty()) "own" else "$network.$station"
                    monitor?.addHome(key, home, start, rate, samples)
                }
            }
        }
        feed = if (s.shakeMode == ShakeMode.UDP) DatacastFeed(s.udpPort, listener)
        else SeedLinkFeed(s.shakeHost.trim(), s.shakePort, emptyList(), listener, historyFor(shake))
        shakeFeed = feed
        feed.start()
    }

    private fun connectStation() {
        stationFeed?.stop(); stationFeed = null
        val station = settings.value.station
        if (station == null) {
            stationStatus.value = LinkStatus()
            return
        }
        lateinit var feed: Feed
        val listener = listener(network, stationStatus, { stationFeed }, { feed })
        feed = SeedLinkFeed(Stations.SERVER, Stations.PORT, listOf(station.request), listener, historyFor(network))
        stationFeed = feed
        feed.start()
    }

    fun refreshQuakes() {
        if (quakes.value.loading) return
        quakes.update { it.copy(loading = true) }
        scope.launch {
            try {
                val list = withContext(Dispatchers.IO) { Usgs.parse(Http.get(Usgs.DAY_FEED)) }
                quakes.value = QuakeState(list, System.currentTimeMillis())
                logbook.catalogueUpdated(list)
                val fresh = withContext(Dispatchers.IO) { Alerts.check(context, list, settings.value) }
                fresh.firstOrNull()?.let { alert.value = it }
            } catch (e: kotlinx.coroutines.CancellationException) {
                quakes.update { it.copy(loading = false) }
                throw e
            } catch (e: Exception) {
                // keep what is already listed and say that it could not be updated
                quakes.update { it.copy(loading = false, error = "Cannot reach USGS: ${e.message}") }
            }
        }
    }

    fun loadStations() {
        val s = settings.value
        val home = s.home
        if (home == null) {
            stations.value = StationState(error = "Set your home location first (Settings, or long-press the map)")
            return
        }
        if (stations.value.loading) return
        stations.value = stations.value.copy(loading = true, error = null)
        scope.launch {
            val result = try {
                val list = withContext(Dispatchers.IO) {
                    val now = System.currentTimeMillis() / 1000.0
                    val live = Stations.parseLive(Http.get(Stations.LIVE_STREAMS, 60_000), now)
                    if (live.isEmpty()) throw java.io.IOException("the live server lists no streams")
                    Stations.parse(
                        Http.get(Stations.url(home.latitude, home.longitude, s.radiusKm, now), 90_000),
                        home.latitude, home.longitude, live,
                    ).let { if (s.spreadStations) it.spreadOut(s.spreadKm, s.allWithinKm) else it }
                }
                StationState(list, error = if (list.isEmpty()) "No stations are streaming within this radius" else null)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                StationState(error = "Cannot get the station list: ${e.message}")
            }
            // a changed location starts its own request, which replaces this one
            val latest = settings.value
            if (latest.home == home && latest.radiusKm == s.radiusKm && latest.spreadStations == s.spreadStations &&
                latest.spreadKm == s.spreadKm && latest.allWithinKm == s.allWithinKm) {
                stations.value = result
                updateMonitor()
            }
        }
    }
}
