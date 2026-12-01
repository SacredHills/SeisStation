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

/** What the drawing thread needs for a frame. */
class DrumInput(
    val paper: DrumPaper,
    val camera: Camera,
    val update: () -> TapeUpdate,
    val frontDown: Boolean,
    val follow: Boolean,
    /** The picture turned a quarter turn, so that the trace runs left to right. */
    val rotated: Boolean = false,
) {
    /** Degrees the picture is turned anticlockwise; later trace then lies to the right. */
    val roll: Float get() = if (!rotated) 0f else if (frontDown) -90f else 90f
}

/** Draws the drum, its supports and the pen with OpenGL ES 2. */
class DrumRenderer : GLSurfaceView.Renderer {
    @Volatile var input: DrumInput? = null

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
    private var shownPaper: DrumPaper? = null
    private var paperMesh: Mesh? = null
    private var paperShape = ""
    private var radius = 95.5f
    private var drumWidth = 300f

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

    /** Millimetres on screen that one pixel of finger movement stands for. */
    fun millimetresPerPixel(camera: Camera): Float =
        synchronized(camera) { 2 * camera.distance * fit(camera) * tan(Math.toRadians(FOV / 2.0)).toFloat() / height }

    /** Larger drums and narrow screens need the viewer further back so that everything fits. */
    private fun fit(camera: Camera): Float {
        if (camera.view == DrumView.NEEDLE) return 1f
        val aspect = width.toFloat() / height
        if (input?.rotated == true) {
            // the axle stands upright: the millimetres needed from top to bottom, then the distance for them
            val needed = maxOf(drumWidth + 120, (2 * radius + 150) / aspect)
            val distance = needed / (2 * tan(Math.toRadians(FOV / 2.0)).toFloat()) + radius
            return distance / DrumView.FRONT.distance
        }
        return maxOf(drumWidth / 300f, radius / 95.5f) * maxOf(1f, 1.15f / aspect)
    }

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
        val paper = now.paper
        if (paper !== shownPaper) {
            shownPaper = paper
            upload = true
        }
        val state: TapeUpdate
        synchronized(paper) {
            state = now.update()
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
        radius = geometry.radiusMm.toFloat()
        drumWidth = geometry.widthMm.toFloat()
        val half = drumWidth / 2
        val rest = state.restMm.toFloat() - half
        val tip = state.penMm.toFloat() - half

        val camera = now.camera
        Matrix.setIdentityM(viewing, 0)
        synchronized(camera) {
            // aim at the needle once for the close view, or keep following it
            if (now.follow) camera.targetX += (rest - camera.targetX) * 0.15f
            else if (camera.aim) camera.targetX = if (camera.view == DrumView.NEEDLE) rest else 0f
            camera.aim = false
            val distance = camera.distance * fit(camera)
            Matrix.perspectiveM(projection, 0, FOV, width.toFloat() / height, 5f, 40000f)
            Matrix.translateM(viewing, 0, camera.panX, camera.panY, -distance)
            if (now.roll != 0f) Matrix.rotateM(viewing, 0, now.roll, 0f, 0f, 1f)
            Matrix.rotateM(viewing, 0, -camera.pitch, 1f, 0f, 0f)
            Matrix.rotateM(viewing, 0, -camera.yaw, 0f, 1f, 0f)
            // the close view looks at the paper under the needle, not at the axle
            val depth = if (camera.view == DrumView.NEEDLE) radius else 0f
            Matrix.translateM(viewing, 0, -camera.targetX, 8f, -depth)
        }
        Matrix.multiplyMM(viewProjection, 0, projection, 0, viewing, 0)

        GLES20.glEnable(GLES20.GL_DEPTH_TEST)
        GLES20.glUseProgram(program)

        // the drum turns so that the present time is under the needle
        val direction = if (now.frontDown) 1 else -1
        Matrix.setRotateM(spin, 0, direction * (geometry.turn(state.time) * 360).toFloat(), 1f, 0f, 0f)
        GLES20.glUniform1f(uPaper, 1f)
        // front moving up: u runs downward on the drum
        val around = if (now.frontDown) 1 else -1
        val shape = "$radius $drumWidth $around"
        if (shape != paperShape) {
            paperShape = shape
            paperMesh = Mesh.paper(radius, drumWidth, around)
        }
        draw(paperMesh!!, spin, WHITE)
        GLES20.glUniform1f(uPaper, 0f)

        val w = drumWidth
        val r = radius
        for (side in listOf(-1f, 1f)) {
            turning(cylinder, side * (w / 2 + 5), 0f, 0f, 10f, r + 3, r + 3, BRASS, 0.5f)
            turning(cylinder, side * (w / 2 + 11), 0f, 0f, 5f, 21f, 21f, STEEL, 0.6f)
            turning(cube, side * (w / 2 + 14), 12f, 0f, 3f, 7f, 7f, DARK, 0.2f)
            // bearing supports
            box(side * (w / 2 + 34), -(r + 22) / 2, 0f, 14f, r + 22, 50f, DARK)
            part(cylinder, side * (w / 2 + 34), 0f, 0f, 18f, 18f, 18f, STEEL, 0.6f)
            // posts of the lead rail
            box(side * (w / 2 + 28), -(r + 68) / 2, r + 52, 8f, maxOf(r - 24, 4f), 8f, DARK)
        }
        turning(cylinder, 0f, 0f, 0f, w + 96, 7f, 7f, STEEL, 0.6f)
        box(0f, -r - 34, 20f, w + 140, 24f, 2 * r + 100, WOOD)
        box(0f, -r - 50, 20f, w + 164, 10f, 2 * r + 124, DARK)
        part(cylinder, 0f, -46f, r + 52, w + 60, 3.5f, 3.5f, STEEL, 0.6f)

        // carriage, pivot, arm and needle; the tip rests on the paper in front
        box(rest, -46f, r + 52, 22f, 18f, 18f, DARK)
        between(cylinder, rest, -40f, r + 52, rest, -20f, r + 52, 4.5f, BRASS)
        between(cylinder, rest, -20f, r + 52, tip, 0f, r + 15, 1.8f, BRASS)
        between(cone, tip, 0f, r + 15, tip, 0f, r + 0.4f, 2.6f, STEEL)
        part(cube, tip, 0f, r + 1.2f, 2.6f, 2.6f, 2.6f, if (state.writing) RED else GREY, 0f)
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
