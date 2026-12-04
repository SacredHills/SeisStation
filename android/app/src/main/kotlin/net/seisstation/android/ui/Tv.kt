package net.seisstation.android.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.widget.Toast
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.material3.Slider
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.platform.LocalFocusManager
import kotlinx.coroutines.launch
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import net.seisstation.android.BuildConfig

/** True in the Android TV / Fire TV / NVIDIA Shield build: no touch screen, only a remote control. */
val IS_TV: Boolean = BuildConfig.TV

/**
 * Lets a remote control work a view that is normally worked by touch (the map, the 3D drum).
 * Move to it with the arrows like any button, then press Select: the arrows now move the view.
 * Select again switches to zooming, Back leaves. Fast forward and rewind zoom at any time.
 * On a phone or tablet this adds nothing.
 *
 * [onStep] gets -1, 0 or 1 steps right and down, and -1, 0 or 1 steps of zoom in.
 */
@Composable
fun RemoteArea(
    modifier: Modifier = Modifier,
    hint: String,
    onStep: (right: Int, down: Int, zoomIn: Int) -> Unit,
    content: @Composable BoxScope.() -> Unit,
) {
    if (!IS_TV) {
        Box(modifier) { content() }
        return
    }
    var focused by remember { mutableStateOf(false) }
    // 0 = only focused, 1 = arrows move, 2 = arrows zoom
    var mode by remember { mutableIntStateOf(0) }
    Box(
        modifier
            .onFocusChanged { focused = it.isFocused; if (!it.isFocused) mode = 0 }
            .onPreviewKeyEvent { e ->
                val down = e.type == KeyEventType.KeyDown
                val ours = when (e.key) {
                    Key.DirectionCenter, Key.Enter, Key.NumPadEnter, Key.MediaPlayPause -> {
                        if (down && e.key != Key.MediaPlayPause || down && mode != 0) {
                            mode = if (mode == 1) 2 else 1
                        }
                        true
                    }
                    Key.Back, Key.Escape -> if (mode != 0) { if (down) mode = 0; true } else false
                    Key.MediaFastForward, Key.PageUp, Key.Plus, Key.Equals, Key.ChannelUp -> {
                        if (down) onStep(0, 0, 1); true
                    }
                    Key.MediaRewind, Key.PageDown, Key.Minus, Key.ChannelDown -> {
                        if (down) onStep(0, 0, -1); true
                    }
                    Key.DirectionLeft, Key.DirectionRight, Key.DirectionUp, Key.DirectionDown -> {
                        if (mode == 0) false else {
                            if (down) {
                                val x = (if (e.key == Key.DirectionRight) 1 else 0) - (if (e.key == Key.DirectionLeft) 1 else 0)
                                val y = (if (e.key == Key.DirectionDown) 1 else 0) - (if (e.key == Key.DirectionUp) 1 else 0)
                                if (mode == 1) onStep(x, y, 0) else onStep(0, 0, -y)
                            }
                            true
                        }
                    }
                    else -> false
                }
                ours
            }
            .border(
                BorderStroke(if (mode != 0) 4.dp else if (focused) 3.dp else 0.dp,
                    if (mode != 0) Color(0xFFF59E0B) else Color(0xFF60A5FA)),
                RoundedCornerShape(4.dp),
            )
            .focusable(),
    ) {
        content()
        if (focused) Surface(
            color = Color(0xE6101826), shape = RoundedCornerShape(6.dp),
            modifier = Modifier.align(Alignment.BottomStart).padding(12.dp),
        ) {
            Text(
                when (mode) {
                    1 -> "Arrows move  ·  Select: zoom with up/down  ·  Back: done"
                    2 -> "Up/down zoom  ·  Select: move again  ·  Back: done"
                    else -> hint
                },
                color = Color.White, fontSize = 14.sp, modifier = Modifier.padding(10.dp),
            )
        }
    }
}

private fun missing(context: Context) =
    Toast.makeText(context, "Not available on this device (no app to handle it)", Toast.LENGTH_LONG).show()

/** Runs something that opens another app (a file picker, a browser) without crashing if the device has none. */
@Composable
fun rememberSafe(): (() -> Unit) -> Unit {
    val context = LocalContext.current
    return remember(context) {
        { action ->
            try { action() } catch (_: ActivityNotFoundException) { missing(context) }
            catch (_: SecurityException) { missing(context) }
        }
    }
}

/** Opens a web address if a browser exists; a TV often has none. */
@Composable
fun rememberSafeUriHandler(): UriHandler {
    val context = LocalContext.current
    val inner = LocalUriHandler.current
    return remember(context, inner) {
        object : UriHandler {
            override fun openUri(uri: String) {
                try { inner.openUri(uri) } catch (_: Exception) { missing(context) }
            }
        }
    }
}

/**
 * A scrolling column that a remote or game controller can walk through: Up and Down move to the next
 * control, and when there is none left, scroll anyway (so text and notes below can be read).
 */
@Composable
fun Modifier.tvVerticalScroll(): Modifier {
    val state = rememberScrollState()
    if (!IS_TV) return verticalScroll(state)
    val focus = LocalFocusManager.current
    val scope = rememberCoroutineScope()
    return verticalScroll(state).onPreviewKeyEvent { e ->
        val direction = when (e.key) {
            // in reading order, so no button is jumped over (a sideways search skips narrow ones)
            Key.DirectionDown -> FocusDirection.Next
            Key.DirectionUp -> FocusDirection.Previous
            else -> return@onPreviewKeyEvent false
        }
        if (e.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
        if (focus.moveFocus(direction)) true
        else if (direction == FocusDirection.Next && state.canScrollForward) {
            scope.launch { state.animateScrollBy(400f) }; true
        } else false
    }
}

/**
 * A text box. On a TV, moving onto it does not open the keyboard: press Select once to type, Done or
 * Back to stop. On a phone or tablet it is an ordinary text box.
 */
@Composable
fun TvTextField(
    value: String,
    onChange: (String) -> Unit,
    label: String,
    modifier: Modifier = Modifier,
    singleLine: Boolean = false,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
) {
    var typing by remember { mutableStateOf(false) }
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    LaunchedEffect(typing) { if (IS_TV && typing) keyboard?.show() }
    OutlinedTextField(
        value, onChange, label = { Text(label) }, singleLine = singleLine,
        readOnly = IS_TV && !typing,
        keyboardOptions = keyboardOptions,
        keyboardActions = KeyboardActions(onAny = { typing = false; keyboard?.hide() }),
        modifier = modifier
            .onFocusChanged { if (!it.isFocused) typing = false }
            .onPreviewKeyEvent { e ->
                if (!IS_TV) return@onPreviewKeyEvent false
                // a text box keeps Up and Down for moving the cursor and would trap the remote
                if (e.key == Key.DirectionDown || e.key == Key.DirectionUp) {
                    if (e.type == KeyEventType.KeyDown) {
                        typing = false
                        focus.moveFocus(if (e.key == Key.DirectionDown) FocusDirection.Next else FocusDirection.Previous)
                    }
                    return@onPreviewKeyEvent true
                }
                val select = e.key == Key.DirectionCenter || e.key == Key.Enter || e.key == Key.NumPadEnter
                when {
                    !typing && select -> { if (e.type == KeyEventType.KeyDown) typing = true; true }
                    typing && e.key == Key.Back -> { if (e.type == KeyEventType.KeyUp) { typing = false; keyboard?.hide() }; true }
                    else -> false
                }
            },
    )
}

/**
 * A slider that Left/Right change. A plain slider keeps Up and Down for itself, so a remote gets stuck on
 * it: here they move on to the next control instead.
 */
@Composable
fun TvSlider(
    value: Float,
    onValueChange: (Float) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    valueRange: ClosedFloatingPointRange<Float> = 0f..1f,
    onValueChangeFinished: (() -> Unit)? = null,
) {
    val focus = LocalFocusManager.current
    Slider(
        value, onValueChange,
        modifier = modifier.onPreviewKeyEvent { e ->
            if (!IS_TV || (e.key != Key.DirectionUp && e.key != Key.DirectionDown)) return@onPreviewKeyEvent false
            if (e.type == KeyEventType.KeyDown) {
                focus.moveFocus(if (e.key == Key.DirectionDown) FocusDirection.Next else FocusDirection.Previous)
            }
            true
        },
        enabled = enabled, valueRange = valueRange, onValueChangeFinished = onValueChangeFinished,
    )
}

/** Like clickable, but on a TV the row that has the focus gets an outline so you can see where you are. */
@Composable
fun Modifier.tvClickable(onClick: () -> Unit): Modifier {
    if (!IS_TV) return clickable(onClick = onClick)
    var focused by remember { mutableStateOf(false) }
    return onFocusChanged { focused = it.isFocused }
        .border(if (focused) 3.dp else 0.dp, Color(0xFF60A5FA), RoundedCornerShape(6.dp))
        .clickable(onClick = onClick)
}
