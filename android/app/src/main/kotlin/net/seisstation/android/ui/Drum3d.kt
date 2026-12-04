package net.seisstation.android.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import net.seisstation.android.Engine
import net.seisstation.android.drum.DrumInput
import net.seisstation.android.drum.DrumSurface
import net.seisstation.core.Calibration

/** The largest side of the paper image: tablets can show more detail. */
@Composable
fun paperSize(): Int = if ((IS_TV || LocalConfiguration.current.smallestScreenWidthDp >= 600)) 4096 else 2048

/** The rotating drum with its pen. [panel] is the second drum on the phone's Live screen. */
@Composable
fun Drum3d(engine: Engine, panel: Boolean, modifier: Modifier = Modifier) {
    val settings by engine.settings.collectAsState()
    val store by engine.store.collectAsState()
    val shown = activeChannel(engine)
    val channels by store.channels.collectAsState()
    // the drum can stay on one channel of its own
    val channel = settings.drum.channel.takeIf { it in channels } ?: shown
    val largest = paperSize()
    val paper = engine.paper(settings.drum, largest)
    var surface by remember { mutableStateOf<DrumSurface?>(null) }

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, surface) {
        val current = surface
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) current?.setRunning(true)
            if (event == Lifecycle.Event.ON_PAUSE) current?.setRunning(false)
        }
        lifecycle.addObserver(observer)
        if (lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) current?.setRunning(true)
        onDispose {
            lifecycle.removeObserver(observer)
            current?.setRunning(false)
        }
    }

    val camera = if (panel) engine.panelCamera else engine.drumCamera
    RemoteArea(
        modifier,
        hint = "Select: turn and zoom the drum with the arrows",
        onStep = { right, down, zoomIn ->
            synchronized(camera) {
                camera.yaw -= right * 8f
                camera.pitch = (camera.pitch - down * 8f).coerceIn(-89f, 89f)
                if (zoomIn != 0) camera.distance = (camera.distance * Math.pow(0.8, zoomIn.toDouble()).toFloat())
                    .coerceIn(60f, 3000f)
            }
        },
    ) {
        AndroidView(
            factory = { DrumSurface(it).also { made -> surface = made } },
            update = { view ->
                val data = store
                val name = channel
                val s = settings
                // your calibration describes your own instrument, not a station on the network
                val calibration = if (s.station == null) s.calibration
                else Calibration(stylusGain = s.calibration.stylusGain,
                    needleSensitivity = s.calibration.needleSensitivity)
                view.drum.input = DrumInput(
                    paper = paper,
                    camera = if (panel) engine.panelCamera else engine.drumCamera,
                    update = {
                        paper.update(
                            data to name, data.buffer(name), s.drum, calibration, s.drumGain,
                            if (s.filterOn) s.filterLow else 0.0, if (s.filterOn) s.filterHigh else 0.0,
                        )
                    },
                    frontDown = s.drum.frontDown,
                    follow = if (panel) s.panelFollow else s.drumFollow,
                    rotated = if (panel) s.panelRotated else s.drumRotated,
                )
            },
            modifier = Modifier.fillMaxSize().clipToBounds(),
        )
        if (!IS_TV) {
        val rotated = if (panel) settings.panelRotated else settings.drumRotated
        OutlinedButton(
            onClick = {
                engine.change {
                    if (panel) it.copy(panelRotated = !it.panelRotated) else it.copy(drumRotated = !it.drumRotated)
                }
            },
            colors = ButtonDefaults.outlinedButtonColors(
                containerColor = if (rotated) Color(0xFF24467A) else Color(0xCC1B2436), contentColor = Color.White),
            modifier = Modifier.align(Alignment.BottomEnd).padding(8.dp)
                .semantics { stateDescription = if (rotated) "On its side" else "Level" },
        ) { Text("Rotate drum") }
        }
    }
}
