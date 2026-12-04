package net.seisstation.android.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import net.seisstation.android.Engine
import net.seisstation.android.Settings
import net.seisstation.core.Bandpass
import net.seisstation.core.Envelope
import net.seisstation.core.SampleBuffer
import net.seisstation.core.Spectrogram
import net.seisstation.core.Window
import net.seisstation.core.amplitude
import net.seisstation.core.mean

/** The newest [seconds] of a buffer, optionally band-pass filtered. */
private fun latest(buffer: SampleBuffer, settings: Settings): Window? {
    val end = buffer.endTime()
    if (end <= 0) return null
    val start = end - settings.waveSeconds
    val filtering = settings.filterOn
    val warm = if (filtering) Bandpass.warmupSeconds(settings.filterLow) else 0.0
    val window = buffer.read(start - warm, end)
    val filter = if (filtering) Bandpass.design(settings.filterLow, settings.filterHigh, window.rate) else null
    val data = filter?.apply(window.data) ?: window.data
    val skip = ((start - window.start) * window.rate + 0.5).toInt().coerceIn(0, data.size)
    return Window(window.start + skip / window.rate, window.rate, data.copyOfRange(skip, data.size))
}

private class Wave(val envelope: Envelope, val offset: Float, val scale: Float, val end: Double)

@Composable
fun WaveformPanel(engine: Engine, modifier: Modifier = Modifier) {
    val settings = chartSettings(engine)
    val replay = LocalReplay.current
    val store = shownStore(engine)
    val channel = activeChannel(engine)
    var width by remember { mutableIntStateOf(0) }
    val wave by produceState<Wave?>(null, store, channel, width, settings.waveSeconds, settings.filterOn,
        settings.filterLow, settings.filterHigh) {
        var seen = -1L
        if (store.buffer(channel) == null) value = null
        while (width > 0) {
            val buffer = store.buffer(channel)
            if (buffer != null && buffer.version != seen) {
                seen = buffer.version
                value = withContext(Dispatchers.Default) {
                    latest(buffer, settings)?.let { wave(it, settings.waveSeconds, width) }
                }
            }
            delay(200)
        }
    }

    // red where a detection started, gray where it ended
    val version by engine.logbook.version.collectAsState()
    val events = remember(version) { engine.logbook.library.events().map { it.detection } }
    Column(modifier) {
        ChipRow {
            // a replay shows the whole recording
            if (replay == null) listOf(30, 60, 120, 300, 600).forEach { s ->
                Chip(if (s < 60) "$s s" else "${s / 60} min", settings.waveSeconds == s) {
                    engine.change { it.copy(waveSeconds = s) }
                }
            }
            Chip("Filter %s–%s Hz".format(trim(settings.filterLow), trim(settings.filterHigh)), settings.filterOn) {
                engine.change { it.copy(filterOn = !it.filterOn) }
            }
        }
        val measurer = rememberTextMeasurer()
        val label = TextStyle(color = Muted, fontSize = 11.sp)
        Canvas(
            Modifier.fillMaxWidth().weight(1f).padding(horizontal = 4.dp).clipToBounds()
                .semantics { contentDescription = "Waveform" }.onSizeChanged { width = it.width },
        ) {
            if (size.width < 60 || size.height < 40) return@Canvas
            for (i in 1..3) drawLine(Grid, Offset(0f, size.height * i / 4), Offset(size.width, size.height * i / 4))
            for (i in 1..5) drawLine(Grid, Offset(size.width * i / 6, 0f), Offset(size.width * i / 6, size.height))
            drawWave(wave, measurer, label)
            wave?.let { w ->
                val from = w.end - settings.waveSeconds
                for (d in events) {
                    for ((t, color) in listOf(d.start to Color(0xFFF87171), d.end to Muted)) {
                        if (t == null || t < from || t > w.end) continue
                        val x = ((t - from) / settings.waveSeconds * size.width).toFloat()
                        drawLine(color, Offset(x, 0f), Offset(x, size.height), 2f)
                    }
                }
            }
        }
    }
}

private fun DrawScope.drawWave(w: Wave?, measurer: TextMeasurer, label: TextStyle) {
    if (w == null) {
        drawText(measurer, "Waiting for data", Offset(12f, size.height / 2 - 20f), label)
        return
    }
    val columns = w.envelope.low.size
    val path = Path()
    var pen = false
    val middle = size.height / 2
    for (c in 0 until columns) {
        val low = w.envelope.low[c]
        if (low.isNaN()) { pen = false; continue }
        val high = w.envelope.high[c]
        val x = (c + 0.5f) * size.width / columns
        val a = middle - low / w.scale * middle
        val b = middle - high / w.scale * middle
        if (pen) path.lineTo(x, a) else path.moveTo(x, a)
        if (b != a) path.lineTo(x, b)
        pen = true
    }
    drawPath(path, Accent, style = Stroke(width = 1.dp.toPx(), join = StrokeJoin.Round))
    drawText(measurer, "±%,.0f counts".format(w.scale), Offset(6f, 4f), label)
    val end = measurer.measure(timeOfDay(w.end), label)
    drawText(end, topLeft = Offset(size.width - end.size.width - 6f, size.height - end.size.height - 2f))
}

private fun wave(w: Window, seconds: Int, width: Int): Wave {
    val offset = mean(w.data)
    val total = (seconds * w.rate + 0.5).toInt()
    return Wave(Envelope.of(w.data, 0, total, minOf(width, total), offset), offset,
        maxOf(amplitude(w.data, offset, 1.0) * 1.1f, 1f), w.end)
}

private fun DrawScope.drawSpectrogram(p: Picture?, measurer: TextMeasurer, label: TextStyle) {
    if (p == null) {
        drawText(measurer, "Waiting for data", Offset(12f, size.height / 2 - 20f), label)
        return
    }
    drawImage(p.image, dstSize = IntSize(size.width.toInt(), size.height.toInt()),
        filterQuality = FilterQuality.Low)
    drawText(measurer, "%.0f Hz".format(p.maxFrequency), Offset(6f, 4f), label)
    val zero = measurer.measure("0 Hz", label)
    drawText(zero, topLeft = Offset(6f, size.height - zero.size.height - 2f))
}

/** The last two minutes of one watched station, as a waveform or a spectrogram. */
@Composable
fun StationTrace(engine: Engine, buffer: SampleBuffer?, spectrogram: Boolean, sensitivity: Float,
                 modifier: Modifier = Modifier) {
    val settings by engine.settings.collectAsState()
    var width by remember { mutableIntStateOf(0) }
    val drawn by produceState<Pair<Wave?, Picture?>>(null to null, buffer, spectrogram, sensitivity, width,
        settings.filterOn, settings.filterSpectrogram, settings.filterLow, settings.filterHigh, settings.palette) {
        val colors = paletteColors(settings.palette)
        val shown = settings.copy(waveSeconds = WATCH_SECONDS,
            filterOn = settings.filterOn && (!spectrogram || settings.filterSpectrogram))
        var seen = -1L
        while (width > 0 && buffer != null) {
            if (buffer.version != seen) {
                seen = buffer.version
                value = withContext(Dispatchers.Default) {
                    val w = latest(buffer, shown)
                    if (w == null) null to null
                    else if (spectrogram) {
                        val columns = (width / 3).coerceIn(1, 300)
                        null to Spectrogram.compute(w, columns, 256)?.let { picture(it, sensitivity, colors) }
                    } else wave(w, WATCH_SECONDS, width) to null
                }
            }
            delay(1000)
        }
    }
    val measurer = rememberTextMeasurer()
    val label = if (spectrogram) TextStyle(color = Color.White, fontSize = 11.sp, background = Color(0x99000000))
    else TextStyle(color = Muted, fontSize = 11.sp)
    Canvas(
        modifier.clipToBounds().onSizeChanged { width = it.width }
            .semantics { contentDescription = if (spectrogram) "Watched spectrogram" else "Watched waveform" },
    ) {
        if (size.width < 60 || size.height < 40) return@Canvas
        if (spectrogram) drawSpectrogram(drawn.second, measurer, label)
        else drawWave(drawn.first, measurer, label)
    }
}

private const val WATCH_SECONDS = 120

private fun trim(value: Double) = if (value == value.toLong().toDouble()) value.toLong().toString() else "$value"

/** Spectrogram colours from weak to strong, as on the desktop program. */
private val paletteStops = linkedMapOf(
    "Inferno" to intArrayOf(0x000004, 0x1B0C41, 0x4A0C6B, 0x781C6D, 0xA52C60, 0xCF4446, 0xED6925, 0xFB9B06,
        0xF7D13D, 0xFCFFA4),
    "Rainbow" to intArrayOf(0x30007F, 0x0050FF, 0x00C8C8, 0x30D030, 0xE8E800, 0xFF8000, 0xE00000),
    "Grayscale" to intArrayOf(0x000000, 0xFFFFFF),
    "Blue/White" to intArrayOf(0x04102B, 0x1D4ED8, 0x93C5FD, 0xFFFFFF),
    "Seismic" to intArrayOf(0x00004C, 0x0000FF, 0xFFFFFF, 0xFF0000, 0x7F0000),
)

val spectrogramPalettes: List<String> get() = paletteStops.keys.toList()

fun paletteColors(name: String): IntArray {
    val stops = paletteStops[name] ?: paletteStops.getValue("Inferno")
    return IntArray(256) { i ->
        val position = i / 255f * (stops.size - 1)
        val n = minOf(position.toInt(), stops.size - 2)
        val f = position - n
        fun mix(shift: Int): Int {
            val a = (stops[n] shr shift) and 255
            val b = (stops[n + 1] shr shift) and 255
            return (a + (b - a) * f).toInt()
        }
        (0xFF shl 24) or (mix(16) shl 16) or (mix(8) shl 8) or mix(0)
    }
}

private class Picture(val image: ImageBitmap, val maxFrequency: Double)

private fun picture(s: Spectrogram, sensitivity: Float, palette: IntArray): Picture {
    val low = -20f - sensitivity
    val high = 60f - sensitivity
    val pixels = IntArray(s.columns * s.bins)
    for (c in 0 until s.columns) for (b in 0 until s.bins) {
        val v = s.at(c, b)
        pixels[(s.bins - 1 - b) * s.columns + c] = if (v.isNaN()) 0
        else palette[(((v - low) / (high - low)) * 255).toInt().coerceIn(0, 255)]
    }
    val bitmap = Bitmap.createBitmap(pixels, s.columns, s.bins, Bitmap.Config.ARGB_8888)
    return Picture(bitmap.asImageBitmap(), s.maxFrequency)
}

@Composable
fun SpectrogramPanel(engine: Engine, modifier: Modifier = Modifier) {
    val settings = chartSettings(engine)
    val store = shownStore(engine)
    val channel = activeChannel(engine)
    var width by remember { mutableIntStateOf(0) }
    val shown = settings.copy(filterOn = settings.filterOn && settings.filterSpectrogram)
    val image by produceState<Picture?>(null, store, channel, width, settings.waveSeconds, shown.filterOn,
        settings.filterLow, settings.filterHigh, settings.sensitivityDb, settings.palette) {
        val colors = paletteColors(settings.palette)
        var seen = -1L
        if (store.buffer(channel) == null) value = null
        while (width > 0) {
            val buffer = store.buffer(channel)
            if (buffer != null && buffer.version != seen) {
                seen = buffer.version
                value = withContext(Dispatchers.Default) {
                    latest(buffer, shown)?.let { w ->
                        val columns = (width / 3).coerceIn(1, 400)
                        Spectrogram.compute(w, columns, 256)?.let { picture(it, settings.sensitivityDb, colors) }
                    }
                }
            }
            delay(1000)
        }
    }

    Column(modifier) {
        Row(Modifier.padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("Spectrogram sensitivity", color = Muted, fontSize = 12.sp)
            TvSlider(
                value = settings.sensitivityDb,
                onValueChange = { v -> engine.change { it.copy(sensitivityDb = v) } },
                valueRange = -40f..40f,
                modifier = Modifier.weight(1f).padding(start = 12.dp),
            )
        }
        val measurer = rememberTextMeasurer()
        val label = TextStyle(color = Color.White, fontSize = 11.sp, background = Color(0x99000000))
        Box(Modifier.fillMaxWidth().weight(1f).padding(horizontal = 4.dp)) {
            Canvas(
                Modifier.fillMaxSize().clipToBounds().semantics { contentDescription = "Spectrogram" }
                    .onSizeChanged { width = it.width },
            ) {
                if (size.width < 60 || size.height < 40) return@Canvas
                drawSpectrogram(image, measurer, label)
            }
        }
    }
}

/** The settings the charts draw with; a replay's time span is the length of its recording. */
@Composable
private fun chartSettings(engine: Engine): Settings {
    val settings by engine.settings.collectAsState()
    val replay = LocalReplay.current ?: return settings
    return settings.copy(waveSeconds = kotlin.math.ceil(replay.length).toInt().coerceAtLeast(1))
}
