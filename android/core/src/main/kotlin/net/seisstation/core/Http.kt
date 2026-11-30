package net.seisstation.core

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.GZIPInputStream

object Http {
    private const val MAX_BYTES = 40 * 1024 * 1024

    /** The body of a successful reply; empty for "204 No Content". */
    fun get(url: String, timeoutMillis: Int = 30_000): String {
        val c = URL(url).openConnection() as HttpURLConnection
        try {
            c.connectTimeout = timeoutMillis
            c.readTimeout = timeoutMillis
            c.setRequestProperty("User-Agent", "SeisStation-Android")
            c.setRequestProperty("Accept-Encoding", "gzip")
            val status = c.responseCode
            if (status == 204) return ""
            if (status != 200) throw IOException("the server answered HTTP $status")
            val raw = c.inputStream
            val stream = if (c.contentEncoding.equals("gzip", true)) GZIPInputStream(raw) else raw
            stream.use { input ->
                val out = ByteArrayOutputStream()
                val chunk = ByteArray(16384)
                while (true) {
                    val n = input.read(chunk)
                    if (n < 0) break
                    out.write(chunk, 0, n)
                    if (out.size() > MAX_BYTES) throw IOException("response is too large")
                }
                return out.toString("UTF-8")
            }
        } finally {
            c.disconnect()
        }
    }
}
