package net.seisstation.android

import android.graphics.Color
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import net.seisstation.android.ui.AppRoot
import net.seisstation.android.ui.IS_TV

class MainActivity : ComponentActivity() {
    private val engine get() = (application as SeisApp).engine

    override fun onCreate(savedInstanceState: Bundle?) {
        // light system bar icons, because the app is always dark
        enableEdgeToEdge(SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))
        super.onCreate(savedInstanceState)
        lifecycleScope.launch {
            engine.settings.collect {
                if (it.keepScreenOn || IS_TV) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            }
        }
        // the service can only be started while the app is on screen
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                engine.settings
                    .map { listOf(it.background, it.shakeConfigured, it.detector.enabled, it.recording) }
                    .distinctUntilChanged()
                    .collect { RecordService.apply(this@MainActivity, engine.settings.value) }
            }
        }
        setContent { AppRoot(engine) }
    }

    override fun onStart() {
        super.onStart()
        engine.start()
    }

    override fun onStop() {
        engine.stop()
        super.onStop()
    }
}
