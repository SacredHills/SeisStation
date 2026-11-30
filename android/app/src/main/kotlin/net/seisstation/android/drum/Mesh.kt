package net.seisstation.android.drum

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/** Triangles as interleaved position (3), normal (3) and texture coordinate (2). */
class Mesh(values: FloatArray) {
    val count = values.size / STRIDE
    val data: FloatBuffer = ByteBuffer.allocateDirect(values.size * 4).order(ByteOrder.nativeOrder())
        .asFloatBuffer().apply { put(values); position(0) }

    companion object {
        const val STRIDE = 8

        private class Builder {
            val values = ArrayList<Float>()
            fun vertex(x: Float, y: Float, z: Float, nx: Float, ny: Float, nz: Float, u: Float = 0f, v: Float = 0f) {
                values.add(x); values.add(y); values.add(z); values.add(nx); values.add(ny); values.add(nz)
                values.add(u); values.add(v)
            }
            fun mesh() = Mesh(values.toFloatArray())
        }

        /**
         * The paper: an open cylinder along X. u runs once around from the angle facing the viewer,
         * upward for [direction] +1 and downward for -1; v runs along the axis from -X to +X.
         */
        fun paper(radius: Float, width: Float, direction: Int, slices: Int = 144): Mesh {
            val b = Builder()
            fun point(i: Int, v: Float) {
                val u = i.toFloat() / slices
                val angle = direction * 2 * Math.PI.toFloat() * u
                b.vertex((v - 0.5f) * width, radius * sin(angle), radius * cos(angle), 0f, sin(angle), cos(angle), u, v)
            }
            for (i in 0 until slices) {
                point(i, 0f); point(i, 1f); point(i + 1, 0f)
                point(i + 1, 0f); point(i, 1f); point(i + 1, 1f)
            }
            return b.mesh()
        }

        /** Radius 1 around the X axis from x = -0.5 to 0.5, with end caps. */
        fun cylinder(slices: Int = 48): Mesh {
            val b = Builder()
            fun angle(i: Int) = 2 * Math.PI.toFloat() * i / slices
            for (i in 0 until slices) {
                val a = angle(i)
                val c = angle(i + 1)
                for ((x, t) in listOf(-0.5f to a, 0.5f to a, -0.5f to c, -0.5f to c, 0.5f to a, 0.5f to c)) {
                    b.vertex(x, sin(t), cos(t), 0f, sin(t), cos(t))
                }
                for (x in listOf(-0.5f, 0.5f)) {
                    val n = if (x < 0) -1f else 1f
                    b.vertex(x, 0f, 0f, n, 0f, 0f)
                    b.vertex(x, sin(a), cos(a), n, 0f, 0f)
                    b.vertex(x, sin(c), cos(c), n, 0f, 0f)
                }
            }
            return b.mesh()
        }

        /** Radius 1 at x = 0 narrowing to a point at x = 1. */
        fun cone(slices: Int = 24): Mesh {
            val b = Builder()
            val slope = 1 / sqrt(2f)
            for (i in 0 until slices) {
                val a = 2 * Math.PI.toFloat() * i / slices
                val c = 2 * Math.PI.toFloat() * (i + 1) / slices
                val m = (a + c) / 2
                b.vertex(0f, sin(a), cos(a), slope, slope * sin(a), slope * cos(a))
                b.vertex(1f, 0f, 0f, slope, slope * sin(m), slope * cos(m))
                b.vertex(0f, sin(c), cos(c), slope, slope * sin(c), slope * cos(c))
                b.vertex(0f, 0f, 0f, -1f, 0f, 0f)
                b.vertex(0f, sin(a), cos(a), -1f, 0f, 0f)
                b.vertex(0f, sin(c), cos(c), -1f, 0f, 0f)
            }
            return b.mesh()
        }

        /** Edge length 1, centred. */
        fun cube(): Mesh {
            val b = Builder()
            for (axis in 0..2) for (side in listOf(-1f, 1f)) {
                fun corner(s: Float, t: Float) {
                    val p = FloatArray(3)
                    p[axis] = side * 0.5f
                    p[(axis + 1) % 3] = s * 0.5f
                    p[(axis + 2) % 3] = t * 0.5f
                    val n = FloatArray(3)
                    n[axis] = side
                    b.vertex(p[0], p[1], p[2], n[0], n[1], n[2])
                }
                corner(-1f, -1f); corner(1f, -1f); corner(1f, 1f)
                corner(-1f, -1f); corner(1f, 1f); corner(-1f, 1f)
            }
            return b.mesh()
        }
    }
}
