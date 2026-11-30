package net.seisstation.android.ui

import android.content.Context
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Path
import net.seisstation.core.Geo
import net.seisstation.core.Json

/** Map coordinates are Web Mercator scaled to 0..[WORLD]. */
const val WORLD = 4096f

fun worldX(longitude: Double) = (Geo.mercatorX(longitude) * WORLD).toFloat()
fun worldY(latitude: Double) = (Geo.mercatorY(latitude) * WORLD).toFloat()

class Shape(val path: Path, val bounds: Rect, val minZoom: Float)

class Place(val x: Float, val y: Float, val name: String, val minZoom: Float, val kind: String)

class MapData(
    val land: List<Shape>,
    val lakes: List<Shape>,
    val rivers: List<Shape>,
    val states: List<Shape>,
    val counties: List<Shape>,
    val faults: List<Shape>,
    val places: List<Place>,
) {
    companion object {
        private val empty = emptyList<Shape>()
        private var cached: MapData? = null

        /** Reads the bundled maps (Natural Earth and GEM faults). Slow: call off the main thread. */
        @Synchronized
        fun load(context: Context): MapData {
            cached?.let { return it }
            fun read(name: String): Map<*, *> {
                val text = context.assets.open("maps/$name").bufferedReader().use { it.readText() }
                return Json.parse(text) as Map<*, *>
            }
            val land = shapes(read("world_countries_50m.geojson"), closed = true)
            val detail = read("detail.json")
            fun layer(name: String, closed: Boolean) = (detail[name] as? Map<*, *>)?.let { shapes(it, closed) } ?: empty
            val places = (detail["labels"] as? List<*>).orEmpty().mapNotNull { raw ->
                val l = raw as? List<*> ?: return@mapNotNull null
                val lon = l.getOrNull(0) as? Double ?: return@mapNotNull null
                val lat = l.getOrNull(1) as? Double ?: return@mapNotNull null
                val name = l.getOrNull(2) as? String ?: return@mapNotNull null
                val zoom = l.getOrNull(3) as? Double ?: return@mapNotNull null
                Place(worldX(lon), worldY(lat), name, zoom.toFloat(), l.getOrNull(4) as? String ?: "")
            }.sortedBy { it.minZoom }
            val data = MapData(
                land, layer("lakes", true), layer("rivers", false), layer("states", false),
                layer("counties", false), shapes(read("faults.geojson"), closed = false), places,
            )
            cached = data
            return data
        }

        private fun shapes(collection: Map<*, *>, closed: Boolean): List<Shape> =
            (collection["features"] as? List<*>).orEmpty().flatMap { raw ->
                val feature = raw as? Map<*, *> ?: return@flatMap empty
                val geometry = feature["geometry"] as? Map<*, *> ?: return@flatMap empty
                val zoom = ((feature["properties"] as? Map<*, *>)?.get("z") as? Double)?.toFloat() ?: 0f
                val lines = ArrayList<List<*>>()
                collect(geometry["coordinates"], lines)
                // one shape per line keeps the parts outside the screen cheap to skip
                lines.mapNotNull { shape(it, closed, zoom) }
            }

        /** Finds every list of points, however deeply the geometry nests them. */
        private fun collect(value: Any?, into: MutableList<List<*>>) {
            val list = value as? List<*> ?: return
            val first = list.firstOrNull() as? List<*> ?: return
            if (first.firstOrNull() is Double) into.add(list) else list.forEach { collect(it, into) }
        }

        private fun shape(points: List<*>, closed: Boolean, zoom: Float): Shape? {
            val path = Path()
            var left = Float.MAX_VALUE
            var top = Float.MAX_VALUE
            var right = -Float.MAX_VALUE
            var bottom = -Float.MAX_VALUE
            var started = false
            var previous = 0f
            for (raw in points) {
                val p = raw as? List<*> ?: continue
                val x = worldX(p.getOrNull(0) as? Double ?: continue)
                val y = worldY(p.getOrNull(1) as? Double ?: continue)
                // a line crossing the date line must not be drawn across the whole map
                if (!started || (!closed && kotlin.math.abs(x - previous) > WORLD / 2)) path.moveTo(x, y)
                else path.lineTo(x, y)
                started = true
                previous = x
                left = minOf(left, x); right = maxOf(right, x)
                top = minOf(top, y); bottom = maxOf(bottom, y)
            }
            if (!started) return null
            if (closed) path.close()
            return Shape(path, Rect(left, top, right, bottom), zoom)
        }
    }
}
