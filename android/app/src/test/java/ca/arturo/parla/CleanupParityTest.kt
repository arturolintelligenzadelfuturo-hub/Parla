package ca.arturo.parla

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The Android cleanup must give exactly what the desktop gives (cases made by android/tools/make_cleanup_cases.py). */
class CleanupParityTest {
    private fun unesc(s: String): String {
        val out = StringBuilder()
        var i = 0
        while (i < s.length) {
            val c = s[i]
            if (c == '\\' && i + 1 < s.length) {
                out.append(when (s[i + 1]) { 'n' -> '\n'; 't' -> '\t'; 'r' -> '\r'; else -> s[i + 1] })
                i += 2
            } else {
                out.append(c); i++
            }
        }
        return out.toString()
    }

    @Test
    fun sameAsDesktop() {
        val text = javaClass.classLoader!!.getResource("cleanup_cases.tsv")!!.readText()
        val failures = ArrayList<String>()
        var count = 0
        for (line in text.lines()) {
            if (line.isEmpty()) continue
            val f = line.split('\t')
            val (lang, spoken, spacing) = Triple(f[0], f[1] == "1", f[2] == "1")
            val input = unesc(f[3])
            val expected = unesc(f[4])
            val got = Cleanup.clean(input, lang, spoken, spacing)
            count++
            if (got != expected) failures += "[$lang $spoken $spacing] «$input»\n   want «$expected»\n   got  «$got»"
        }
        assertTrue("no cases", count > 1000)
        assertEquals(failures.take(15).joinToString("\n"), 0, failures.size)
    }

    @Test
    fun examples() {
        assertEquals("Ciao, come stai?\nTutto bene!",
            Cleanup.clean("Ciao, virgola, come stai punto interrogativo vai a capo ehm tutto bene punto esclamativo", "it"))
        assertEquals("Bonjour, ça va${Cleanup.NNBSP}?\nNous nous sommes vus hier.",
            Cleanup.clean("euh bonjour virgule ça va point d'interrogation à la ligne nous nous sommes vus hier point", "fr"))
    }
}
