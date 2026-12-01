package net.seisstation.android

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import net.seisstation.core.Segment

enum class ReplayView(val label: String) { WAVEFORM("Waveform"), SPECTROGRAM("Spectrogram"), DRUM("Drum") }

/**
 * A stored recording being replayed, as the desktop program does it. The data are handed to the charts up to
 * the replay position. Use from the main thread.
 */
class Replay(val title: String, private val segments: List<Segment>, view: ReplayView) {
    val start = segments.minOf { it.start }
    val end = segments.maxOf { it.end }
    val length = maxOf(end - start, 1.0)

    var view by mutableStateOf(view)
        private set
    var position by mutableStateOf(start)
        private set
    var playing by mutableStateOf(false)
    var speed by mutableStateOf(1.0)

    /** What has been replayed so far; a new one after going backwards. */
    var store by mutableStateOf(ChannelStore(length + 10))
        private set
    private var fed = start

    init {
        // waveform and spectrogram open showing all of it; the drum draws it from the beginning
        if (view == ReplayView.DRUM) { seek(start + 0.5); playing = true } else seek(end)
    }

    fun show(new: ReplayView) { view = new }

    fun seek(to: Double) {
        val target = to.coerceIn(start, end)
        if (target < fed) {
            store = ChannelStore(length + 10)
            fed = start
        }
        for (segment in segments) {
            val part = segment.between(fed, if (target >= end) end + 1 else target)
            if (part.size > 0) store.add(part)
        }
        fed = target
        position = target
    }

    fun toggle() {
        if (!playing && position >= end) seek(start + 0.5)
        playing = !playing
    }

    /** [seconds] of real time have passed. */
    fun advance(seconds: Double) {
        if (!playing) return
        seek(position + seconds * speed)
        if (position >= end) playing = false
    }
}

/** What the audio screen holds: the data, the channel chosen and the sound made from it. */
class AudioState {
    var segments by mutableStateOf<List<Segment>>(emptyList())
    var label by mutableStateOf("")
    var channel by mutableStateOf("")
    var samples by mutableStateOf<FloatArray?>(null)
    var message by mutableStateOf("")

    /** The data and settings the sound was made from, so that it is made only when they change. */
    var made: Any? = null

    fun load(new: List<Segment>, name: String) {
        segments = new
        label = name
        val names = new.map { it.nslc }.distinct().sorted()
        channel = names.firstOrNull { it.endsWith("HZ") } ?: names.firstOrNull().orEmpty()
        samples = null
        made = null
    }
}
