package net.seisstation.android.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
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

/**
 * The drum, flat like a paper chart or as a rotating 3D drum. Its settings are under Settings, Drum.
 * [panel] is the second drum on the phone's Live screen.
 */
@Composable
fun DrumPanel(engine: Engine, modifier: Modifier = Modifier, panel: Boolean = false) {
    val settings by engine.settings.collectAsState()
    // a replay is drawn on the flat drum
    if (settings.drum3d && LocalReplay.current == null) Drum3d(engine, panel, modifier)
    else FlatDrum(engine, modifier)
}

/** A flat drum chart: one line per period of time, newest at the bottom, drawn left to right. */
@Composable
private fun FlatDrum(engine: Engine, modifier: Modifier) {
    val settings by engine.settings.collectAsState()
    val store = shownStore(engine)
    val replay = LocalReplay.current
    val channels by store.channels.collectAsState()
    val shown = activeChannel(engine)
    val channel = settings.drum.channel.takeIf { it in channels } ?: shown
    val margin = with(LocalDensity.current) { 46.dp.toPx() }
    var width by remember { mutableIntStateOf(0) }
    // a short recording gets a line a minute, so that there is something to see
    val rowSeconds = if (replay != null && replay.length <= 1800) 60 else settings.rowMinutes * 60
    val rows = if (replay != null) (kotlin.math.ceil(replay.length / rowSeconds).toInt() + 1).coerceIn(4, 120)
    else settings.drumHours * 60 / settings.rowMinutes
    val page by produceState<DrumPage?>(null, store, channel, width, rows, rowSeconds, settings.drumGain,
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
                        buffer, rows, rowSeconds, (width - margin).toInt(), settings.drumGain,
                        if (settings.filterOn) settings.filterLow else 0.0,
                        if (settings.filterOn) settings.filterHigh else 0.0, offset,
                    )
                }
            }
            delay(1000)
        }
    }

    val measurer = rememberTextMeasurer()
    val text = TextStyle(color = Label, fontSize = 11.sp)
    Canvas(
        modifier.padding(horizontal = 4.dp).background(Paper).clipToBounds()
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
        val most = if (settings.drum.fullTravel) rows.toFloat() else 2f
        val last = current.rows.last().start
        // the newest row sits at the bottom; earlier rows keep their places above it
        for (i in 0 until rows) {
            val y = (i + 0.5f) * rowHeight
            drawLine(Ruling.copy(alpha = settings.drum.gridOpacity.toFloat()), Offset(margin, y),
                Offset(size.width, y))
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
            val color = if (settings.drum.traceColor != 0) Color(settings.drum.traceColor)
            else Ink[((row.start / current.rowSeconds).toLong() % 2).toInt()]
            val path = Path()
            var pen = false
            var tip = Offset.Zero
            for (c in 0 until columns) {
                val low = row.envelope.low[c]
                if (low.isNaN()) { pen = false; continue }
                val high = row.envelope.high[c]
                val x = margin + (c + 0.5f) * (size.width - margin) / columns
                // with full travel only the page's edges stop the pen; otherwise two lines do
                val a = (middle - (low / current.fullScale).coerceIn(-most, most) * rowHeight)
                    .coerceIn(0f, size.height)
                val b = (middle - (high / current.fullScale).coerceIn(-most, most) * rowHeight)
                    .coerceIn(0f, size.height)
                if (pen) path.lineTo(x, a) else path.moveTo(x, a)
                path.lineTo(x, b)
                pen = true
                tip = Offset(x, b)
            }
            drawPath(path, color, style = Stroke(width = 0.8f.dp.toPx() * (settings.drum.tracePx / 2.2).toFloat(),
                join = StrokeJoin.Round))
            if (row === current.rows.last() && tip != Offset.Zero) {
                drawCircle(Color(0xFFDC2626), 3.5.dp.toPx(), tip)
            }
        }
    }
}
