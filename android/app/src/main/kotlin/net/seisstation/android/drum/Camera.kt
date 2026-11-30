package net.seisstation.android.drum

enum class DrumView(val label: String, val pitch: Float, val yaw: Float, val distance: Float) {
    ANGLE("Angle", -22f, -24f, 620f),
    FRONT("Front", 0f, 0f, 560f),
    SIDE("Side", -8f, -72f, 620f),
    NEEDLE("Needle", -8f, -10f, 230f),
}

/**
 * Where the viewer stands: degrees up/down and around, distance and the point looked at. It is kept
 * outside the 3D view, so the view stays as you left it. Guarded by itself: used by two threads.
 */
class Camera(view: DrumView) {
    var view = view
        private set
    var pitch = view.pitch
    var yaw = view.yaw
    var distance = view.distance
    var panX = 0f
    var panY = 0f

    /** The point along the drum that is looked at. */
    var targetX = 0f

    /** Set when the view should point at the needle once. */
    var aim = true

    @Synchronized
    fun show(chosen: DrumView) {
        view = chosen
        pitch = chosen.pitch
        yaw = chosen.yaw
        distance = chosen.distance
        panX = 0f
        panY = 0f
        aim = true
    }
}
