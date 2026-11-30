package net.seisstation.android.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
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
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import net.seisstation.android.Engine
import net.seisstation.core.Drum
import net.seisstation.core.DrumPage
import java.util.TimeZone

private val Paper = Color(0xFFF2ECDD)
private val Ink = listOf(Color(0xFF14245C), Color(0xFF8C1D1D))
private val Ruling = Color(0xFFCFC6AE)
private val Label = Color(0xFF55503F)

/** The drum, flat like a paper chart or as a rotating 3D drum. */
@Composable
fun DrumPanel(engine: Engine, modifier: Modifier = Modifier) {
    val settings by engine.settings.collectAsState()
    if (settings.drum3d) Drum3dPanel(engine, modifier) else FlatDrumPanel(engine, modifier)
}

@Composable
fun DrumChoice(engine: Engine) {
    val settings by engine.settings.collectAsState()
    Chip("Flat", !settings.drum3d) { engine.change { it.copy(drum3d = false) } }
    Chip("3D", settings.drum3d) { engine.change { it.copy(drum3d = true) } }
}

@Composable
fun TraceHeight(engine: Engine) {
    val settings by engine.settings.collectAsState()
    Row(Modifier.padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Text("Trace height", color = Muted, fontSize = 12.sp)
        Slider(
            value = settings.drumGain,
            onValueChange = { v -> engine.change { it.copy(drumGain = v) } },
            valueRange = 0.1f..8f,
            modifier = Modifier.weight(1f).padding(start = 12.dp),
        )
    }
}

/** A flat drum chart: one line per period of time, newest at the bottom, drawn left to right. */
@Composable
private fun FlatDrumPanel(engine: Engine, modifier: Modifier) {
    val settings by engine.settings.collectAsState()
    val store by engine.store.collectAsState()
    val channel = activeChannel(engine)
    val margin = with(LocalDensity.current) { 46.dp.toPx() }
    var width by remember { mutableIntStateOf(0) }
    val rows = settings.drumHours * 60 / settings.rowMinutes
    val page by produceState<DrumPage?>(null, store, channel, width, rows, settings.rowMinutes, settings.drumGain,
        settings.filterOn, settings.filterLow, settings.filterHigh) {
        var seen = -1L
        if (store.buffer(channel) == null) value = null
        while (width > margin + 10) {
            val buffer = store.buffer(channel)
            if (buffer != null && buffer.version != seen) {
                seen = buffer.version
                value = withContext(Dispatchers.Default) {
                    val offset = TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 1000
                    Drum.page(
                        buffer, rows, settings.rowMinutes * 60, (width - margin).toInt(), settings.drumGain,
                        if (settings.filterOn) settings.filterLow else 0.0,
                        if (settings.filterOn) settings.filterHigh else 0.0, offset,
                    )
                }
            }
            delay(1000)
        }
    }

    Column(modifier) {
        ChipRow {
            DrumChoice(engine)
            listOf(5, 15, 30, 60).forEach { m ->
                Chip("$m min lines", settings.rowMinutes == m) { engine.change { it.copy(rowMinutes = m) } }
            }
            listOf(1, 3, 6).forEach { h ->
                Chip("$h h", settings.drumHours == h) { engine.change { it.copy(drumHours = h) } }
            }
            Chip("Filter", settings.filterOn) { engine.change { it.copy(filterOn = !it.filterOn) } }
        }
        TraceHeight(engine)
        val measurer = rememberTextMeasurer()
        val text = TextStyle(color = Label, fontSize = 11.sp)
        Canvas(
            Modifier.fillMaxWidth().weight(1f).padding(horizontal = 4.dp).background(Paper).clipToBounds()
                .semantics { contentDescription = "Drum chart" }.onSizeChanged { width = it.width },
        ) {
            if (size.width <= margin + 10 || size.height < 40) return@Canvas
            val current = page
            if (current == null || current.rows.isEmpty()) {
                drawText(measurer, "Waiting for data. The pen draws only what the station sends.",
                    Offset(12f, 12f), text, size = androidx.compose.ui.geometry.Size(size.width - 24f, size.height - 24f))
                return@Canvas
            }
            val rowHeight = size.height / rows
            val last = current.rows.last().start
            // the newest row sits at the bottom; earlier rows keep their places above it
            for (i in 0 until rows) {
                val y = (i + 0.5f) * rowHeight
                drawLine(Ruling, Offset(margin, y), Offset(size.width, y))
                val start = last - (rows - 1 - i) * current.rowSeconds.toDouble()
                if (rowHeight > 12.sp.toPx() || i % 2 == (rows - 1) % 2) {
                    drawText(measurer, hourMinute(start), Offset(6f, y - 7.sp.toPx()), text)
                }
            }
            for (row in current.rows) {
                val i = rows - 1 - ((last - row.start) / current.rowSeconds + 0.5).toInt()
                if (i < 0) continue
                val middle = (i + 0.5f) * rowHeight
                val columns = row.envelope.low.size
                val color = Ink[((row.start / current.rowSeconds).toLong() % 2).toInt()]
                val path = Path()
                var pen = false
                var tip = Offset.Zero
                for (c in 0 until columns) {
                    val low = row.envelope.low[c]
                    if (low.isNaN()) { pen = false; continue }
                    val high = row.envelope.high[c]
                    val x = margin + (c + 0.5f) * (size.width - margin) / columns
                    // very large motion is clipped so it cannot cover the whole page
                    val a = middle - (low / current.fullScale).coerceIn(-2f, 2f) * rowHeight
                    val b = middle - (high / current.fullScale).coerceIn(-2f, 2f) * rowHeight
                    if (pen) path.lineTo(x, a) else path.moveTo(x, a)
                    path.lineTo(x, b)
                    pen = true
                    tip = Offset(x, b)
                }
                drawPath(path, color, style = Stroke(width = 1f.dp.toPx() * 0.8f, join = StrokeJoin.Round))
                if (row === current.rows.last() && tip != Offset.Zero) {
                    drawCircle(Color(0xFFDC2626), 3.5.dp.toPx(), tip)
                }
            }
        }
    }
}
