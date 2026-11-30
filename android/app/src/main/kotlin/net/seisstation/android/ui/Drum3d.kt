package net.seisstation.android.ui

import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.foundation.layout.padding
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import net.seisstation.android.Engine
import net.seisstation.android.drum.DrumInput
import net.seisstation.android.drum.DrumPaper
import net.seisstation.android.drum.DrumSurface
import net.seisstation.android.drum.DrumView

private val periods = listOf(60 to "1 min/turn", 300 to "5 min", 900 to "15 min")

/** The rotating drum with its pen, as on the desktop program. */
@Composable
fun Drum3dPanel(engine: Engine, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val settings by engine.settings.collectAsState()
    val store by engine.store.collectAsState()
    val channel = activeChannel(engine)
    val tablet = LocalConfiguration.current.smallestScreenWidthDp >= 600
    val paper = remember {
        engine.drumPaper
            ?: (if (tablet) DrumPaper(4096, 2048) else DrumPaper(2048, 1024)).also { engine.drumPaper = it }
    }
    var view by rememberSaveable { mutableStateOf(DrumView.ANGLE) }
    var surface by remember { mutableStateOf<DrumSurface?>(null) }

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, surface) {
        val shown = surface
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) shown?.setRunning(true)
            if (event == Lifecycle.Event.ON_PAUSE) shown?.setRunning(false)
        }
        lifecycle.addObserver(observer)
        if (lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) shown?.setRunning(true)
        onDispose {
            lifecycle.removeObserver(observer)
            shown?.setRunning(false)
        }
    }

    val views: @Composable () -> Unit = {
        DrumChoice(engine)
        DrumView.entries.forEach { v ->
            Chip(v.label, view == v) { view = v; surface?.drum?.show(v) }
        }
        Chip("Follow needle", settings.drumFollow) { engine.change { it.copy(drumFollow = !it.drumFollow) } }
    }
    val chart: @Composable () -> Unit = {
        periods.forEach { (seconds, label) ->
            Chip(label, settings.drumPeriod == seconds) { engine.change { it.copy(drumPeriod = seconds) } }
        }
        Chip("Filter", settings.filterOn) { engine.change { it.copy(filterOn = !it.filterOn) } }
        Chip("Turn downward", settings.drumDown) { engine.change { it.copy(drumDown = !it.drumDown) } }
        AssistChip(onClick = { synchronized(paper) { paper.tape.restart() } }, label = { Text("New sheet") })
        AssistChip(onClick = { synchronized(paper) { paper.tape.restart(history = true) } },
            label = { Text("Fill with earlier data") })
    }

    BoxWithConstraints(modifier) {
        // where there is little height the controls share one row and the drum keeps the space
        val low = maxHeight < 420.dp
        Column(Modifier.fillMaxSize()) {
            if (low) ChipRow { views(); chart() } else {
                ChipRow { views() }
                ChipRow { chart() }
                TraceHeight(engine)
            }
            AndroidView(
                factory = { DrumSurface(it, paper).also { made -> made.drum.show(view); surface = made } },
                update = { shown ->
                    val current = store
                    val name = channel
                    val s = settings
                    shown.drum.input = DrumInput(
                        update = { sheet ->
                            sheet.update(
                                current to name, current.buffer(name), s.drumPeriod, s.drumGain,
                                if (s.filterOn) s.filterLow else 0.0, if (s.filterOn) s.filterHigh else 0.0,
                                s.drumDown,
                            )
                        },
                        frontDown = s.drumDown,
                        follow = s.drumFollow,
                    )
                },
                modifier = Modifier.fillMaxWidth().weight(1f).clipToBounds(),
            )
            if (!low) Text(
                "Drag to turn · two fingers to move · pinch to zoom · double tap to reset",
                color = Muted, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 12.dp, vertical = 2.dp),
            )
        }
    }
}
