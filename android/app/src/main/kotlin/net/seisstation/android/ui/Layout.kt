package net.seisstation.android.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import net.seisstation.android.Engine

/** Whether the app fills the whole screen, and how to change that. */
class FullScreen(val on: Boolean, val set: (Boolean) -> Unit)

val LocalFullScreen = compositionLocalOf { FullScreen(false) {} }

/** The small square that opens full screen, or the cross that leaves it. */
@Composable
fun FullScreenButton(modifier: Modifier = Modifier) {
    val full = LocalFullScreen.current
    Box(
        modifier.padding(4.dp).size(40.dp).background(Color(0xCC1B2436), RoundedCornerShape(8.dp))
            .semantics { contentDescription = if (full.on) "Exit full screen" else "Full screen" }
            .clickable { full.set(!full.on) },
        contentAlignment = Alignment.Center,
    ) { Text(if (full.on) "✕" else "⛶", fontSize = 20.sp, color = Color.White) }
}

/**
 * Two parts with a divider between them that can be dragged to give one of them more room; a double
 * tap puts it back. [stacked] puts the first part above the second, otherwise they are side by side.
 * The place is saved under [name].
 */
@Composable
fun Split(
    engine: Engine, name: String, usual: Float, stacked: Boolean, modifier: Modifier,
    first: @Composable (Modifier) -> Unit, second: @Composable (Modifier) -> Unit,
) {
    val settings by engine.settings.collectAsState()
    // a remote cannot drag a divider: on a TV the parts keep their usual sizes and there is no handle
    val saved = if (IS_TV) usual else settings.splits[name] ?: usual
    var share by remember(name) { mutableFloatStateOf(saved) }
    LaunchedEffect(name, saved) { share = saved }
    var room by remember { mutableIntStateOf(0) }
    val handle: @Composable () -> Unit = {
        Box(
            (if (stacked) Modifier.fillMaxWidth().height(18.dp) else Modifier.fillMaxHeight().width(18.dp))
                .semantics { contentDescription = "Divider $name" }
                .pointerInput(name, stacked) {
                    detectDragGestures(onDragEnd = {
                        engine.change { it.copy(splits = it.splits + (name to share)) }
                    }) { change, drag ->
                        change.consume()
                        val along = if (stacked) drag.y else drag.x
                        if (room > 0) share = (share + along / room).coerceIn(0.12f, 0.88f)
                    }
                }
                .pointerInput(name) {
                    detectTapGestures(onDoubleTap = {
                        share = usual
                        engine.change { it.copy(splits = it.splits - name) }
                    })
                },
            contentAlignment = Alignment.Center,
        ) {
            Box((if (stacked) Modifier.size(56.dp, 5.dp) else Modifier.size(5.dp, 56.dp))
                .background(Muted, RoundedCornerShape(3.dp)))
        }
    }
    val sized = modifier.onSizeChanged { room = if (stacked) it.height else it.width }
    if (stacked) Column(sized) {
        first(Modifier.fillMaxWidth().weight(share))
        if (!IS_TV) handle()
        second(Modifier.fillMaxWidth().weight(1f - share))
    } else Row(sized) {
        first(Modifier.fillMaxHeight().weight(share))
        if (!IS_TV) handle()
        second(Modifier.fillMaxHeight().weight(1f - share))
    }
}
