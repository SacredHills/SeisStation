package net.seisstation.android

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import kotlinx.coroutines.flow.MutableStateFlow
import net.seisstation.core.Wav
import kotlin.concurrent.thread

enum class PlayState { STOPPED, PLAYING, PAUSED }

/** Plays a prepared sound with pause, seek and loop. Call from the main thread. */
class SoundPlayer {
    val state = MutableStateFlow(PlayState.STOPPED)
    @Volatile var loop = false
    var problem: String? = null
        private set

    private var samples = FloatArray(0)
    private var rate = 44100
    private var track: AudioTrack? = null
    @Volatile private var session = 0
    private var from = 0
    private var resting = 0

    val duration: Double get() = samples.size.toDouble() / rate

    fun load(sound: FloatArray, sampleRate: Int) {
        stop()
        samples = sound
        rate = sampleRate
    }

    /** How far through the sound is, from 0 to 1. */
    fun position(): Float {
        if (samples.isEmpty()) return 0f
        val current = track ?: return resting.toFloat() / samples.size
        val played = current.playbackHeadPosition.toLong() and 0xffffffffL
        val length = samples.size - from
        if (length <= 0) return 1f
        val within = if (loop) (from + played % samples.size) % samples.size else from + minOf(played, length.toLong())
        return within.toFloat() / samples.size
    }

    /** Call regularly while playing: notices the end. */
    fun check() {
        val current = track ?: return
        if (state.value != PlayState.PLAYING) return
        val played = current.playbackHeadPosition.toLong() and 0xffffffffL
        if (played >= samples.size - from) {
            if (loop) start(0) else stop()
        }
    }

    fun play(): Boolean {
        val current = track
        if (state.value == PlayState.PAUSED && current != null) {
            current.play()
            state.value = PlayState.PLAYING
            return true
        }
        return start(resting)
    }

    private fun start(offset: Int): Boolean {
        release()
        if (samples.isEmpty()) return false
        val made = try {
            val size = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT)
            AudioTrack.Builder()
                .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
                .setAudioFormat(AudioFormat.Builder().setSampleRate(rate)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setBufferSizeInBytes(maxOf(size, rate / 2))
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
        } catch (e: Exception) {
            problem = "No sound output: ${e.message}"
            return false
        }
        problem = null
        track = made
        from = offset.coerceIn(0, samples.size - 1)
        val mine = ++session
        made.play()
        state.value = PlayState.PLAYING
        val sound = samples
        val start = from
        thread(name = "sound") {
            val block = ShortArray(2048)
            var at = start
            var written = 0L
            // a sound shorter than the output's buffer would never start, so silence follows it
            var silence = rate
            try {
                while (session == mine) {
                    if (at >= sound.size && loop) at = 0
                    val count: Int
                    if (at < sound.size) {
                        count = minOf(block.size, sound.size - at)
                        for (i in 0 until count) block[i] = Wav.sample(sound[at + i])
                    } else if (silence > 0) {
                        count = minOf(block.size, silence)
                        block.fill(0)
                    } else break
                    // a paused track takes nothing, so this waits until it plays again
                    val done = made.write(block, 0, count, AudioTrack.WRITE_NON_BLOCKING)
                    if (done < 0) break
                    if (done == 0) { Thread.sleep(10); continue }
                    if (at < sound.size) at += done else silence -= done
                    written += done
                }
            } catch (_: IllegalStateException) {
                // the track was released while writing
            }
        }
        return true
    }

    fun pause() {
        if (state.value == PlayState.PLAYING) {
            track?.pause()
            state.value = PlayState.PAUSED
        }
    }

    fun seek(fraction: Float) {
        if (samples.isEmpty()) return
        val offset = (fraction.coerceIn(0f, 0.999f) * samples.size).toInt()
        if (state.value == PlayState.PLAYING) start(offset)
        else {
            release()
            resting = offset
            state.value = PlayState.STOPPED
        }
    }

    fun stop() {
        release()
        resting = 0
        state.value = PlayState.STOPPED
    }

    private fun release() {
        session++
        track?.let { runCatching { it.pause(); it.flush(); it.release() } }
        track = null
    }
}
