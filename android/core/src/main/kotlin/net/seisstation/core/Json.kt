package net.seisstation.core

class JsonError(message: String) : Exception(message)

/** Small strict JSON reader: objects become Maps, arrays Lists, numbers Doubles. */
object Json {
    fun parse(text: String): Any? {
        val p = Parser(text)
        val value = p.value(0)
        p.space()
        if (p.at < text.length) throw JsonError("unexpected text after the value")
        return value
    }

    private class Parser(val s: String) {
        var at = 0

        fun space() { while (at < s.length && s[at] <= ' ') at++ }

        private fun peek(): Char {
            space()
            if (at >= s.length) throw JsonError("unexpected end")
            return s[at]
        }

        private fun expect(c: Char) {
            if (peek() != c) throw JsonError("expected $c at $at")
            at++
        }

        fun value(depth: Int): Any? {
            if (depth > 64) throw JsonError("nested too deeply")
            return when (peek()) {
                '{' -> {
                    at++
                    val map = LinkedHashMap<String, Any?>()
                    if (peek() == '}') { at++; return map }
                    while (true) {
                        if (peek() != '"') throw JsonError("expected a name at $at")
                        val key = string()
                        expect(':')
                        map[key] = value(depth + 1)
                        if (peek() == ',') { at++; continue }
                        expect('}')
                        return map
                    }
                    @Suppress("UNREACHABLE_CODE") map
                }
                '[' -> {
                    at++
                    val list = ArrayList<Any?>()
                    if (peek() == ']') { at++; return list }
                    while (true) {
                        list.add(value(depth + 1))
                        if (peek() == ',') { at++; continue }
                        expect(']')
                        return list
                    }
                    @Suppress("UNREACHABLE_CODE") list
                }
                '"' -> string()
                't' -> word("true", true)
                'f' -> word("false", false)
                'n' -> word("null", null)
                else -> number()
            }
        }

        private fun word(w: String, result: Any?): Any? {
            if (!s.startsWith(w, at)) throw JsonError("unexpected text at $at")
            at += w.length
            return result
        }

        private fun number(): Double {
            val start = at
            while (at < s.length && (s[at].isDigit() || s[at] in "+-.eE")) at++
            return s.substring(start, at).toDoubleOrNull() ?: throw JsonError("unexpected text at $start")
        }

        private fun string(): String {
            at++
            val out = StringBuilder()
            while (true) {
                if (at >= s.length) throw JsonError("unterminated text")
                val c = s[at++]
                if (c == '"') return out.toString()
                if (c != '\\') { out.append(c); continue }
                if (at >= s.length) throw JsonError("unterminated escape")
                when (val e = s[at++]) {
                    '"', '\\', '/' -> out.append(e)
                    'n' -> out.append('\n')
                    't' -> out.append('\t')
                    'r' -> out.append('\r')
                    'b' -> out.append('\b')
                    'f' -> out.append('\u000c')
                    'u' -> {
                        if (at + 4 > s.length) throw JsonError("unterminated escape")
                        val code = s.substring(at, at + 4).toIntOrNull(16) ?: throw JsonError("bad escape")
                        out.append(code.toChar()); at += 4
                    }
                    else -> throw JsonError("bad escape")
                }
            }
        }
    }
}
