package net.seisstation.android.drum

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import net.seisstation.core.Calibration
import net.seisstation.core.DrumConfig
import net.seisstation.core.DrumGeometry
import net.seisstation.core.DrumTape
import net.seisstation.core.SampleBuffer
import net.seisstation.core.TapeUpdate
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.ceil
import kotlin.math.roundToInt

/**
 * The chart on the drum, kept as an image: x runs around the drum, y along its axis. It outlives the
 * 3D view, so changing tabs does not throw the sheet away. Used by one drawing thread at a time
 * (callers synchronize on it).
 */
class DrumPaper(largest: Int, val circumferenceMm: Double, val widthMm: Double) {
    private val pxPerMm = minOf(largest / circumferenceMm, largest / widthMm, 8.0).toFloat()
    val width = maxOf(64, (circumferenceMm * pxPerMm).roundToInt())
    val height = maxOf(64, (widthMm * pxPerMm).roundToInt())
    val bitmap: Bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
    private val canvas = Canvas(bitmap)
    val tape = DrumTape(width)
    private var source: Any? = null
    private var config = DrumConfig(circumferenceMm = circumferenceMm, widthMm = widthMm)

    private val minor = Paint().apply { color = Color.argb(105, 184, 92, 72); strokeWidth = 1f }
    private val major = Paint().apply { color = Color.argb(190, 155, 55, 42); strokeWidth = 2f }
    private val trace = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.SQUARE }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(110, 40, 30); textSize = minOf(4.2f * pxPerMm, 32f); isFakeBoldText = true
    }
    private val clock = SimpleDateFormat("HH:mm:ss", Locale.US)

    /** The sheet the drum is on, once it has one: its rows are labelled with their times. */
    private var sheet: Long? = null

    /** Which part of the image changed in the last [update]; null if nothing did. */
    var changed: Rect? = null
        private set

    init { drawGrid(null) }

    fun update(source: Any, buffer: SampleBuffer?, wanted: DrumConfig, calibration: Calibration, gain: Float,
               low: Double, high: Double): TapeUpdate {
        changed = null
        var blank = false
        if (source != this.source) {
            // the first channel keeps what was asked of the new paper
            if (this.source != null) tape.restart()
            this.source = source
            sheet = null
            blank = true
        }
        if (wanted != config) {
            config = wanted
            blank = true
        }
        val result = tape.update(buffer, wanted, calibration, gain, low, high)
        if (result.newSheet) {
            sheet = tape.geometry.sheet(result.time)
            drawGrid(sheet)
        } else if (blank) {
            drawGrid(sheet)
            tape.repaint()
        }
        trace.color = if (wanted.traceColor == 0) Color.rgb(16, 24, 40) else wanted.traceColor
        trace.strokeWidth = (wanted.tracePx / 4 * pxPerMm).toFloat()
        var left = width
        var right = 0
        for (s in result.strokes) {
            val x = s.x + 0.5f
            canvas.drawLine(x, s.low * pxPerMm, x, s.high * pxPerMm + 0.5f, trace)
            left = minOf(left, s.x - 8)
            right = maxOf(right, s.x + 9)
        }
        if (result.newSheet || blank) changed = Rect(0, 0, width, height)
        else if (right > left) changed = Rect(maxOf(0, left), 0, minOf(width, right), height)
        return result
    }

    /** The ruled paper; with a [sheet] number the rows are labelled with their start times. */
    private fun drawGrid(sheet: Long?) {
        val geometry = tape.geometry
        val period = geometry.period
        canvas.drawColor(Color.rgb(243, 237, 221))
        minor.alpha = (105 * config.gridOpacity).toInt()
        major.alpha = (190 * config.gridOpacity).toInt()
        // lines across the paper at set times; too dense a spacing is left out
        for ((step, paint) in listOf(config.gridMinorSeconds to minor, config.gridMajorSeconds to major)) {
            if (step / period * width < 4) continue
            var i = 0
            while (i * step < period) {
                val x = (i * step / period * width).toFloat()
                canvas.drawLine(x, 0f, x, height.toFloat(), paint)
                i++
            }
        }
        var line = 0
        while (line * config.gridAxialMm <= widthMm + 1e-6) {
            val y = (line * config.gridAxialMm).toFloat() * pxPerMm
            canvas.drawLine(0f, y, width.toFloat(), y, if (line % 5 == 0) major else minor)
            line++
        }
        var step = config.gridMajorSeconds
        while (step / period * width < 8 * pxPerMm) step *= 2
        var seconds = step
        while (seconds < period - step * 0.4) {
            val label = if (seconds < 120) "+%.0fs".format(Locale.US, seconds)
            else "+%d:%02d".format(Locale.US, seconds.toInt() / 60, seconds.toInt() % 60)
            along(label, (seconds / period * width).toFloat() + 4, 4f)
            seconds += step
        }
        if (sheet == null) return
        val start = geometry.sheetStart(sheet)
        val every = maxOf(1, ceil(5.0 / geometry.advanceMm).toInt())
        for (row in 0 until geometry.rows step every) {
            val label = clock.format(Date(((start + row * period) * 1000).toLong()))
            around(label, 6f, (DrumGeometry.MARGIN_MM + row * geometry.advanceMm).toFloat() * pxPerMm - 2)
        }
    }

    // Seen on the drum the image is mirrored when the front moves up, so the letters are drawn mirrored.

    /** Text running around the drum, starting at x. */
    private fun around(label: String, x: Float, baseline: Float) {
        canvas.save()
        if (config.frontDown) canvas.translate(x, baseline)
        else {
            canvas.translate(x + text.measureText(label), baseline)
            canvas.scale(-1f, 1f)
        }
        canvas.drawText(label, 0f, 0f, text)
        canvas.restore()
    }

    /** Text running along the drum's axis, reading left to right in front of you. */
    private fun along(label: String, x: Float, y: Float) {
        canvas.save()
        if (config.frontDown) canvas.translate(x, y)
        else {
            canvas.translate(x + text.textSize * 0.8f, y)
            canvas.scale(-1f, 1f)
        }
        canvas.rotate(90f)
        canvas.drawText(label, 0f, 0f, text)
        canvas.restore()
    }
}
