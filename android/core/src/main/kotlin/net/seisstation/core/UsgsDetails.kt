package net.seisstation.core

/** The products USGS attaches to one earthquake, as far as the app shows them. */
data class UsgsDetails(
    val products: List<String>,
    val felt: Int?,
    val shakeMapPage: String?,
    val shakeMapImage: String?,
    val maxIntensity: String?,
) {
    companion object {
        fun url(id: String) = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/" +
            java.net.URLEncoder.encode(id, "UTF-8") + ".geojson"

        fun parse(text: String): UsgsDetails {
            val properties = (Json.parse(text) as? Map<*, *>)?.get("properties") as? Map<*, *>
                ?: throw JsonError("invalid event detail document")
            val products = properties["products"] as? Map<*, *> ?: emptyMap<String, Any>()
            val page = properties["url"] as? String ?: ""
            val best = (products["shakemap"] as? List<*>)?.filterIsInstance<Map<*, *>>()
                ?.maxByOrNull { it["preferredWeight"] as? Double ?: 0.0 }
            val images = (best?.get("contents") as? Map<*, *>)?.mapNotNull { (name, item) ->
                val url = (item as? Map<*, *>)?.get("url") as? String
                val file = name.toString()
                if (url != null && (file.endsWith(".jpg") || file.endsWith(".png"))) file to url else null
            }?.toMap().orEmpty()
            val image = images["download/intensity.jpg"] ?: images["download/intensity.png"]
                ?: images.values.firstOrNull()
            return UsgsDetails(
                products.keys.map { it.toString() }.sorted(),
                (properties["felt"] as? Double)?.toInt(),
                if (best != null && page.startsWith("https://")) "$page/shakemap" else null,
                image?.takeIf { it.startsWith("https://") },
                (best?.get("properties") as? Map<*, *>)?.get("maxmmi")?.toString(),
            )
        }
    }
}
