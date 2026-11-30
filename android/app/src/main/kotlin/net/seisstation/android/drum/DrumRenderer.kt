package net.seisstation.android.drum

import android.graphics.Bitmap
import android.opengl.GLES20
import android.opengl.GLSurfaceView
import android.opengl.GLUtils
import android.opengl.Matrix
import net.seisstation.core.TapeUpdate
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10
import kotlin.math.sqrt
import kotlin.math.tan

/** Where the viewer stands: degrees up/down and around, distance and the point looked at. */
data class Camera(
    var pitch: Float = -22f,
    var yaw: Float = -24f,
    var distance: Float = 620f,
    var panX: Float = 0f,
    var panY: Float = 0f,
)

enum class DrumView(val label: String, val pitch: Float, val yaw: Float, val distance: Float) {
    ANGLE("Angle", -22f, -24f, 620f),
    FRONT("Front", 0f, 0f, 560f),
    SIDE("Side", -8f, -72f, 620f),
    NEEDLE("Needle", -8f, -10f, 230f),
}

/** What the drawing thread needs for a frame. */
class DrumInput(
    val update: (DrumPaper) -> TapeUpdate,
    val frontDown: Boolean,
    val follow: Boolean,
)

/** Draws the drum, its supports and the pen with OpenGL ES 2. */
class DrumRenderer(private val paper: DrumPaper) : GLSurfaceView.Renderer {
    @Volatile var input: DrumInput? = null

    /** Guarded by itself: touched by gestures on the main thread. */
    val camera = Camera()
    @Volatile var view = DrumView.ANGLE
        private set
    @Volatile private var aim = false

    private var program = 0
    private var texture = 0
    private var aPosition = 0
    private var aNormal = 0
    private var aTexture = 0
    private var uMvp = 0
    private var uNormal = 0
    private var uColor = 0
    private var uPaper = 0
    private var uShine = 0

    private var width = 1
    private var height = 1
    private var upload = true
    private var targetX = 0f

    private lateinit var paperUp: Mesh
    private lateinit var paperDown: Mesh
    private val cylinder by lazy { Mesh.cylinder() }
    private val cone by lazy { Mesh.cone() }
    private val cube by lazy { Mesh.cube() }

    private val projection = FloatArray(16)
    private val viewing = FloatArray(16)
    private val viewProjection = FloatArray(16)
    private val model = FloatArray(16)
    private val spin = FloatArray(16)
    private val result = FloatArray(16)
    private val inverse = FloatArray(16)
    private val normals = FloatArray(16)

    fun show(chosen: DrumView) {
        view = chosen
        synchronized(camera) {
            camera.pitch = chosen.pitch
            camera.yaw = chosen.yaw
            camera.distance = chosen.distance
            camera.panX = 0f
            camera.panY = 0f
        }
        aim = true
    }

    /** Millimetres on screen that one pixel of finger movement stands for. */
    fun millimetresPerPixel(): Float =
        synchronized(camera) { 2 * camera.distance * fit() * tan(Math.toRadians(FOV / 2.0)).toFloat() / height }

    /** Narrow screens stand further back so that the whole drum fits. */
    private fun fit(): Float =
        if (view == DrumView.NEEDLE) 1f else maxOf(1f, 1.15f / (width.toFloat() / height))

    override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
        program = link(VERTEX, FRAGMENT)
        aPosition = GLES20.glGetAttribLocation(program, "aPosition")
        aNormal = GLES20.glGetAttribLocation(program, "aNormal")
        aTexture = GLES20.glGetAttribLocation(program, "aTexture")
        uMvp = GLES20.glGetUniformLocation(program, "uMvp")
        uNormal = GLES20.glGetUniformLocation(program, "uNormal")
        uColor = GLES20.glGetUniformLocation(program, "uColor")
        uPaper = GLES20.glGetUniformLocation(program, "uPaper")
        uShine = GLES20.glGetUniformLocation(program, "uShine")
        paperUp = Mesh.paper(RADIUS, WIDTH, -1)
        paperDown = Mesh.paper(RADIUS, WIDTH, 1)
        val ids = IntArray(1)
        GLES20.glGenTextures(1, ids, 0)
        texture = ids[0]
        GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texture)
        // no mipmaps: they would have to be rebuilt for every new stretch of trace
        for ((name, value) in listOf(
            GLES20.GL_TEXTURE_MIN_FILTER to GLES20.GL_LINEAR, GLES20.GL_TEXTURE_MAG_FILTER to GLES20.GL_LINEAR,
            GLES20.GL_TEXTURE_WRAP_S to GLES20.GL_CLAMP_TO_EDGE, GLES20.GL_TEXTURE_WRAP_T to GLES20.GL_CLAMP_TO_EDGE,
        )) GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, name, value)
        upload = true
    }

    override fun onSurfaceChanged(gl: GL10?, w: Int, h: Int) {
        width = maxOf(1, w)
        height = maxOf(1, h)
        GLES20.glViewport(0, 0, width, height)
    }

    override fun onDrawFrame(gl: GL10?) {
        GLES20.glClearColor(0.043f, 0.055f, 0.078f, 1f)
        GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT or GLES20.GL_DEPTH_BUFFER_BIT)
        val now = input ?: return
        val state: TapeUpdate
        synchronized(paper) {
            state = now.update(paper)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texture)
            val dirty = paper.changed
            if (upload || (dirty != null && dirty.width() > paper.width / 2)) {
                GLUtils.texImage2D(GLES20.GL_TEXTURE_2D, 0, paper.bitmap, 0)
                upload = false
            } else if (dirty != null) {
                val part = Bitmap.createBitmap(paper.bitmap, dirty.left, 0, dirty.width(), paper.height)
                GLUtils.texSubImage2D(GLES20.GL_TEXTURE_2D, 0, dirty.left, 0, part)
                if (part !== paper.bitmap) part.recycle()
            }
        }
        val geometry = paper.tape.geometry
        val half = geometry.widthMm.toFloat() / 2
        val rest = state.restMm.toFloat() - half
        val tip = state.penMm.toFloat() - half

        // aim at the needle once for the close view, or keep following it
        if (now.follow) targetX += (rest - targetX) * 0.15f
        else if (aim) targetX = if (view == DrumView.NEEDLE) rest else 0f
        aim = false

        Matrix.setIdentityM(viewing, 0)
        synchronized(camera) {
            val distance = camera.distance * fit()
            Matrix.perspectiveM(projection, 0, FOV, width.toFloat() / height, 5f, 8000f)
            Matrix.translateM(viewing, 0, camera.panX, camera.panY, -distance)
            Matrix.rotateM(viewing, 0, -camera.pitch, 1f, 0f, 0f)
            Matrix.rotateM(viewing, 0, -camera.yaw, 0f, 1f, 0f)
            // the close view looks at the paper under the needle, not at the axle
            val depth = if (view == DrumView.NEEDLE) RADIUS else 0f
            Matrix.translateM(viewing, 0, -targetX, 8f, -depth)
        }
        Matrix.multiplyMM(viewProjection, 0, projection, 0, viewing, 0)

        GLES20.glEnable(GLES20.GL_DEPTH_TEST)
        GLES20.glUseProgram(program)

        // the drum turns so that the present time is under the needle
        val direction = if (now.frontDown) 1 else -1
        Matrix.setRotateM(spin, 0, direction * (geometry.turn(state.time) * 360).toFloat(), 1f, 0f, 0f)
        GLES20.glUniform1f(uPaper, 1f)
        draw(if (direction > 0) paperDown else paperUp, spin, WHITE)
        GLES20.glUniform1f(uPaper, 0f)

        val w = WIDTH
        for (side in listOf(-1f, 1f)) {
            turning(cylinder, side * (w / 2 + 5), 0f, 0f, 10f, RADIUS + 3, RADIUS + 3, BRASS, 0.5f)
            turning(cylinder, side * (w / 2 + 11), 0f, 0f, 5f, 21f, 21f, STEEL, 0.6f)
            turning(cube, side * (w / 2 + 14), 12f, 0f, 3f, 7f, 7f, DARK, 0.2f)
            // bearing supports
            box(side * (w / 2 + 34), -(RADIUS + 22) / 2, 0f, 14f, RADIUS + 22, 50f, DARK)
            part(cylinder, side * (w / 2 + 34), 0f, 0f, 18f, 18f, 18f, STEEL, 0.6f)
            // posts of the lead rail
            box(side * (w / 2 + 28), -(RADIUS + 68) / 2, RADIUS + 52, 8f, RADIUS - 24, 8f, DARK)
        }
        turning(cylinder, 0f, 0f, 0f, w + 96, 7f, 7f, STEEL, 0.6f)
        box(0f, -RADIUS - 34, 20f, w + 140, 24f, 2 * RADIUS + 100, WOOD)
        box(0f, -RADIUS - 50, 20f, w + 164, 10f, 2 * RADIUS + 124, DARK)
        part(cylinder, 0f, -46f, RADIUS + 52, w + 60, 3.5f, 3.5f, STEEL, 0.6f)

        // carriage, pivot, arm and needle; the tip rests on the paper in front
        box(rest, -46f, RADIUS + 52, 22f, 18f, 18f, DARK)
        between(cylinder, rest, -40f, RADIUS + 52, rest, -20f, RADIUS + 52, 4.5f, BRASS)
        between(cylinder, rest, -20f, RADIUS + 52, tip, 0f, RADIUS + 15, 1.8f, BRASS)
        between(cone, tip, 0f, RADIUS + 15, tip, 0f, RADIUS + 0.4f, 2.6f, STEEL)
        part(cube, tip, 0f, RADIUS + 1.2f, 2.6f, 2.6f, 2.6f, if (state.writing) RED else GREY, 0f)
    }

    private fun box(x: Float, y: Float, z: Float, sx: Float, sy: Float, sz: Float, color: FloatArray) =
        part(cube, x, y, z, sx, sy, sz, color, if (color === WOOD) 0.08f else 0.25f)

    private fun part(mesh: Mesh, x: Float, y: Float, z: Float, sx: Float, sy: Float, sz: Float,
                     color: FloatArray, shine: Float) {
        Matrix.setIdentityM(model, 0)
        Matrix.translateM(model, 0, x, y, z)
        Matrix.scaleM(model, 0, sx, sy, sz)
        GLES20.glUniform1f(uShine, shine)
        draw(mesh, model, color)
    }

    /** A part fixed to the drum, turning with it. */
    private fun turning(mesh: Mesh, x: Float, y: Float, z: Float, sx: Float, sy: Float, sz: Float,
                        color: FloatArray, shine: Float) {
        System.arraycopy(spin, 0, model, 0, 16)
        Matrix.translateM(model, 0, x, y, z)
        Matrix.scaleM(model, 0, sx, sy, sz)
        GLES20.glUniform1f(uShine, shine)
        draw(mesh, model, color)
    }

    /** A rod (or cone) whose axis goes from one point to another. */
    private fun between(mesh: Mesh, ax: Float, ay: Float, az: Float, bx: Float, by: Float, bz: Float,
                        radius: Float, color: FloatArray) {
        val dx = bx - ax
        val dy = by - ay
        val dz = bz - az
        val length = sqrt(dx * dx + dy * dy + dz * dz)
        if (length < 1e-3f) return
        val x = floatArrayOf(dx / length, dy / length, dz / length)
        // any direction at right angles to the rod
        val up = if (kotlin.math.abs(x[1]) < 0.9f) floatArrayOf(0f, 1f, 0f) else floatArrayOf(1f, 0f, 0f)
        var zx = x[1] * up[2] - x[2] * up[1]
        var zy = x[2] * up[0] - x[0] * up[2]
        var zz = x[0] * up[1] - x[1] * up[0]
        val n = sqrt(zx * zx + zy * zy + zz * zz)
        zx /= n; zy /= n; zz /= n
        val yx = zy * x[2] - zz * x[1]
        val yy = zz * x[0] - zx * x[2]
        val yz = zx * x[1] - zy * x[0]
        // the cylinder is centred on its origin, the cone starts there
        val shift = if (mesh === cylinder) 0.5f else 0f
        floatArrayOf(
            x[0] * length, x[1] * length, x[2] * length, 0f,
            yx * radius, yy * radius, yz * radius, 0f,
            zx * radius, zy * radius, zz * radius, 0f,
            ax + dx * shift, ay + dy * shift, az + dz * shift, 1f,
        ).copyInto(model)
        GLES20.glUniform1f(uShine, 0.5f)
        draw(mesh, model, color)
    }

    private fun draw(mesh: Mesh, matrix: FloatArray, color: FloatArray) {
        Matrix.multiplyMM(result, 0, viewProjection, 0, matrix, 0)
        GLES20.glUniformMatrix4fv(uMvp, 1, false, result, 0)
        // normals follow the inverse transpose, so that stretched shapes are lit correctly
        if (Matrix.invertM(inverse, 0, matrix, 0)) Matrix.transposeM(normals, 0, inverse, 0)
        GLES20.glUniformMatrix4fv(uNormal, 1, false, normals, 0)
        GLES20.glUniform3fv(uColor, 1, color, 0)
        val stride = Mesh.STRIDE * 4
        for ((attribute, offset) in listOf(aPosition to 0, aNormal to 3, aTexture to 6)) {
            if (attribute < 0) continue
            mesh.data.position(offset)
            GLES20.glEnableVertexAttribArray(attribute)
            GLES20.glVertexAttribPointer(attribute, if (offset == 6) 2 else 3, GLES20.GL_FLOAT, false, stride,
                mesh.data)
        }
        GLES20.glDrawArrays(GLES20.GL_TRIANGLES, 0, mesh.count)
        mesh.data.position(0)
    }

    private fun link(vertex: String, fragment: String): Int {
        fun compile(type: Int, source: String): Int {
            val shader = GLES20.glCreateShader(type)
            GLES20.glShaderSource(shader, source)
            GLES20.glCompileShader(shader)
            val ok = IntArray(1)
            GLES20.glGetShaderiv(shader, GLES20.GL_COMPILE_STATUS, ok, 0)
            check(ok[0] != 0) { "shader: " + GLES20.glGetShaderInfoLog(shader) }
            return shader
        }
        val id = GLES20.glCreateProgram()
        GLES20.glAttachShader(id, compile(GLES20.GL_VERTEX_SHADER, vertex))
        GLES20.glAttachShader(id, compile(GLES20.GL_FRAGMENT_SHADER, fragment))
        GLES20.glLinkProgram(id)
        val ok = IntArray(1)
        GLES20.glGetProgramiv(id, GLES20.GL_LINK_STATUS, ok, 0)
        check(ok[0] != 0) { "program: " + GLES20.glGetProgramInfoLog(id) }
        return id
    }

    private companion object {
        const val FOV = 40f
        const val RADIUS = (600.0 / (2 * Math.PI)).toFloat()
        const val WIDTH = 300f

        fun rgb(value: Int) = floatArrayOf((value shr 16 and 255) / 255f, (value shr 8 and 255) / 255f,
            (value and 255) / 255f)

        val WHITE = rgb(0xFFFFFF)
        val STEEL = rgb(0xAAB1BD)
        val DARK = rgb(0x2A303C)
        val BRASS = rgb(0xC49A45)
        val WOOD = rgb(0x4A3020)
        val RED = rgb(0xD11422)
        val GREY = rgb(0x6B7280)

        const val VERTEX = """
            uniform mat4 uMvp;
            uniform mat4 uNormal;
            attribute vec4 aPosition;
            attribute vec3 aNormal;
            attribute vec2 aTexture;
            varying vec3 vNormal;
            varying vec2 vTexture;
            void main() {
                gl_Position = uMvp * aPosition;
                vNormal = (uNormal * vec4(aNormal, 0.0)).xyz;
                vTexture = aTexture;
            }
        """

        // the paper is unlit: grid and trace keep full contrast right up to the edges
        const val FRAGMENT = """
            #ifdef GL_FRAGMENT_PRECISION_HIGH
            precision highp float;
            #else
            precision mediump float;
            #endif
            uniform sampler2D uSampler;
            uniform vec3 uColor;
            uniform float uPaper;
            uniform float uShine;
            varying vec3 vNormal;
            varying vec2 vTexture;
            void main() {
                if (uPaper > 0.5) {
                    gl_FragColor = texture2D(uSampler, vTexture);
                    return;
                }
                vec3 n = normalize(vNormal);
                vec3 key = normalize(vec3(-0.30, 0.62, 0.72));
                vec3 fill = normalize(vec3(0.80, -0.10, 0.45));
                float d = max(dot(n, key), 0.0);
                vec3 lit = uColor * (0.36 + 0.75 * d) + uColor * vec3(0.72, 0.78, 1.0) * 0.22 * max(dot(n, fill), 0.0);
                lit += uShine * pow(max(dot(n, normalize(key + vec3(0.0, 0.0, 1.0))), 0.0), 24.0);
                gl_FragColor = vec4(lit, 1.0);
            }
        """
    }
}
