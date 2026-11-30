package net.seisstation.android.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

val Background = Color(0xFF0B0E14)
val Panel = Color(0xFF141923)
val Accent = Color(0xFF5AA9FF)
val Muted = Color(0xFF8B94A7)
val Grid = Color(0xFF252C3A)

@Composable
fun SeisTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Accent, background = Background, surface = Background, surfaceContainer = Panel,
            secondaryContainer = Color(0xFF24405F),
        ),
        content = content,
    )
}

/** A row of chips that scrolls sideways when the screen is narrow. */
@Composable
fun ChipRow(modifier: Modifier = Modifier, content: @Composable RowScope.() -> Unit) {
    Row(
        modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
        content = content,
    )
}

@Composable
fun Chip(label: String, selected: Boolean, onClick: () -> Unit) {
    FilterChip(selected = selected, onClick = onClick, label = { Text(label) })
}

private val clock = DateTimeFormatter.ofPattern("HH:mm")
private val clockSeconds = DateTimeFormatter.ofPattern("HH:mm:ss")
private val dateTime = DateTimeFormatter.ofPattern("MMM d, HH:mm:ss")

private fun at(seconds: Double) = Instant.ofEpochMilli((seconds * 1000).toLong()).atZone(ZoneId.systemDefault())

fun hourMinute(seconds: Double): String = clock.format(at(seconds))
fun timeOfDay(seconds: Double): String = clockSeconds.format(at(seconds))
fun localTime(seconds: Double): String = dateTime.format(at(seconds))

fun ago(seconds: Double): String {
    val s = maxOf(0.0, System.currentTimeMillis() / 1000.0 - seconds)
    return when {
        s < 90 -> "${s.toInt()} s ago"
        s < 5400 -> "${(s / 60).toInt()} min ago"
        s < 172800 -> "%.1f h ago".format(s / 3600)
        else -> "${(s / 86400).toInt()} days ago"
    }
}
