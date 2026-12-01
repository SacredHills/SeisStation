package net.seisstation.android.drum

import android.annotation.SuppressLint
import android.content.Context
import android.opengl.GLSurfaceView
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import javax.microedition.khronos.egl.EGL10
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.egl.EGLDisplay

/**
 * The 3D drum on screen. One finger turns it, two fingers move it, pinching zooms and a double tap
 * brings back the chosen view.
 */
@SuppressLint("ViewConstructor")
class DrumSurface(context: Context) : GLSurfaceView(context) {
    val drum = DrumRenderer()
    private var running = false
    private var lastX = 0f
    private var lastY = 0f
    private var fingers = 0
    private val density = resources.displayMetrics.density

    private val frame = object : Runnable {
        override fun run() {
            if (!running) return
            requestRender()
            postDelayed(this, FRAME_MILLIS)
        }
    }

    private val zoom = ScaleGestureDetector(context, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScale(detector: ScaleGestureDetector): Boolean {
            val factor = detector.scaleFactor
            val camera = drum.input?.camera ?: return true
            if (factor > 0) synchronized(camera) {
                camera.distance = (camera.distance / factor).coerceIn(60f, 3000f)
            }
            return true
        }
    })

    private val taps = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true
        override fun onDoubleTap(e: MotionEvent): Boolean {
            drum.input?.camera?.let { it.show(it.view) }
            return true
        }
    })

    init {
        setEGLContextClientVersion(2)
        setEGLConfigChooser(Smooth)
        setRenderer(drum)
        renderMode = RENDERMODE_WHEN_DIRTY
        contentDescription = "3D drum"
    }

    fun setRunning(on: Boolean) {
        if (on == running) return
        running = on
        removeCallbacks(frame)
        if (on) {
            onResume()
            post(frame)
        } else {
            onPause()
        }
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        if (running) {
            removeCallbacks(frame)
            post(frame)
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(event: MotionEvent): Boolean {
        parent?.requestDisallowInterceptTouchEvent(true)
        zoom.onTouchEvent(event)
        taps.onTouchEvent(event)
        // the middle of the fingers, leaving out one that is being lifted
        val lifted = if (event.actionMasked == MotionEvent.ACTION_POINTER_UP) event.actionIndex else -1
        var x = 0f
        var y = 0f
        var count = 0
        for (i in 0 until event.pointerCount) {
            if (i == lifted) continue
            x += event.getX(i)
            y += event.getY(i)
            count++
        }
        if (count == 0) return true
        x /= count
        y /= count
        val camera = drum.input?.camera
        if (camera != null && event.actionMasked == MotionEvent.ACTION_MOVE && count == fingers) {
            var dx = x - lastX
            var dy = y - lastY
            val roll = drum.input?.roll ?: 0f
            if (count == 1 && roll != 0f) {
                // turned view: give the movement in the drum's own directions
                val turn = if (roll > 0) 1f else -1f
                val across = dx
                dx = -turn * dy
                dy = turn * across
            }
            if (count == 1) synchronized(camera) {
                camera.yaw -= dx / density * 0.35f
                camera.pitch = (camera.pitch - dy / density * 0.35f).coerceIn(-89f, 89f)
            } else {
                val k = drum.millimetresPerPixel(camera)
                synchronized(camera) {
                    camera.panX += dx * k
                    camera.panY -= dy * k
                }
            }
        }
        fingers = count
        lastX = x
        lastY = y
        return true
    }

    /** Asks for four samples per pixel, and takes any suitable configuration if there is none. */
    private object Smooth : EGLConfigChooser {
        override fun chooseConfig(egl: EGL10, display: EGLDisplay): EGLConfig {
            for (samples in intArrayOf(4, 2, 0)) {
                val wanted = intArrayOf(
                    EGL10.EGL_RED_SIZE, 8, EGL10.EGL_GREEN_SIZE, 8, EGL10.EGL_BLUE_SIZE, 8,
                    EGL10.EGL_DEPTH_SIZE, 16, EGL10.EGL_RENDERABLE_TYPE, 4,          // OpenGL ES 2
                    EGL10.EGL_SAMPLE_BUFFERS, if (samples > 0) 1 else 0, EGL10.EGL_SAMPLES, samples,
                    EGL10.EGL_NONE,
                )
                val found = arrayOfNulls<EGLConfig>(1)
                val count = IntArray(1)
                if (egl.eglChooseConfig(display, wanted, found, 1, count) && count[0] > 0) return found[0]!!
            }
            error("no OpenGL ES 2 configuration")
        }
    }

    private companion object {
        const val FRAME_MILLIS = 33L
    }
}
