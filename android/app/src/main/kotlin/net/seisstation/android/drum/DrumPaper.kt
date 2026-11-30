package net.seisstation.android.drum

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import net.seisstation.core.DrumGeometry
import net.seisstation.core.DrumTape
import net.seisstation.core.SampleBuffer
import net.seisstation.core.TapeUpdate
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * The chart on the drum, kept as an image: x runs around the drum, y along its axis. It outlives the
 * 3D view, so changing tabs does not throw the sheet away. Used by one drawing thread at a time
 * (callers synchronize on it).
 */
class DrumPaper(val width: Int, val height: Int) {
    val bitmap: Bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
    private val canvas = Canvas(bitmap)
    val tape = DrumTape(width)
    private var source: Any? = null
    private var down = false
    private val pxPerMm = height / DrumGeometry().widthMm.toFloat()

    private val minor = Paint().apply { color = Color.argb(105, 184, 92, 72); strokeWidth = 1f }
    private val major = Paint().apply { color = Color.argb(190, 155, 55, 42); strokeWidth = 2f }
    private val trace = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(16, 24, 40); strokeWidth = 1.7f * width / 2048f; strokeCap = Paint.Cap.SQUARE
    }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(110, 40, 30); textSize = 4.2f * pxPerMm; isFakeBoldText = true
    }
    private val clock = SimpleDateFormat("HH:mm:ss", Locale.US)

    /** Which part of the image changed in the last [update]; null if nothing did. */
    var changed: Rect? = null
        private set

    init { drawGrid(null) }

    fun update(source: Any, buffer: SampleBuffer?, period: Int, gain: Float, low: Double, high: Double,
               frontDown: Boolean): TapeUpdate {
        changed = null
        var blank = false
        if (source != this.source) {
            this.source = source
            tape.restart()
            blank = true
        }
        if (frontDown != down || period.toDouble() != tape.geometry.period) {
            down = frontDown
            tape.repaint()
            blank = true
        }
        val result = tape.update(buffer, period.toDouble(), gain, low, high)
        if (result.newSheet) {
            drawGrid(tape.geometry.sheet(result.time))
        } else if (blank) {
            drawGrid(null)
            tape.repaint()
        }
        var left = width
        var right = 0
        for (s in result.strokes) {
            val x = s.x + 0.5f
            canvas.drawLine(x, s.low * pxPerMm, x, s.high * pxPerMm + 0.5f, trace)
            left = minOf(left, s.x - 2)
            right = maxOf(right, s.x + 3)
        }
        if (result.newSheet || blank) changed = Rect(0, 0, width, height)
        else if (right > left) changed = Rect(maxOf(0, left), 0, minOf(width, right), height)
        return result
    }

    /** The ruled paper; with a [sheet] number the rows are labelled with their start times. */
    private fun drawGrid(sheet: Long?) {
        val geometry = tape.geometry
        canvas.drawColor(Color.rgb(243, 237, 221))
        // 60 divisions around the drum, every sixth of the revolution heavier
        for (i in 0 until 60) {
            val x = i * width / 60f
            canvas.drawLine(x, 0f, x, height.toFloat(), if (i % 10 == 0) major else minor)
        }
        var mm = 0
        while (mm <= geometry.widthMm) {
            val y = mm * pxPerMm
            canvas.drawLine(0f, y, width.toFloat(), y, if (mm % 25 == 0) major else minor)
            mm += 5
        }
        for (i in 10 until 60 step 10) {
            val seconds = i * geometry.period / 60
            val label = if (seconds < 120) "+%.0fs".format(Locale.US, seconds)
            else "+%d:%02d".format(Locale.US, seconds.toInt() / 60, seconds.toInt() % 60)
            along(label, i * width / 60f + 4, 4f)
        }
        if (sheet == null) return
        val start = geometry.sheetStart(sheet)
        for (row in 0 until geometry.rows) {
            val label = clock.format(Date(((start + row * geometry.period) * 1000).toLong()))
            around(label, 6f, (DrumGeometry.MARGIN_MM + row * geometry.advanceMm).toFloat() * pxPerMm - 2)
        }
    }

    // Seen on the drum the image is mirrored when the front moves up, so the letters are drawn mirrored.

    /** Text running around the drum, starting at x. */
    private fun around(label: String, x: Float, baseline: Float) {
        canvas.save()
        if (down) canvas.translate(x, baseline)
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
        if (down) canvas.translate(x, y)
        else {
            canvas.translate(x + text.textSize * 0.8f, y)
            canvas.scale(-1f, 1f)
        }
        canvas.rotate(90f)
        canvas.drawText(label, 0f, 0f, text)
        canvas.restore()
    }
}
