package ca.arturo.parla

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

class VocabTest {
    @Test
    fun parseWordsAndFixes() {
        val (words, fixes) = Vocab.parse("# comment\nMontréal\n  parla piano => Parlà  # note\n\nMontréal\n=> nothing\n")
        assertEquals(listOf("Montréal", "Parlà"), words)
        assertEquals(listOf("parla piano" to "Parlà"), fixes)
    }

    @Test
    fun templateHasNoActiveEntries() {
        val (words, fixes) = Vocab.parse(Vocab.TEMPLATE)
        assertEquals(emptyList<String>(), words)
        assertEquals(0, fixes.size)
    }

    @Test
    fun fixesWholeWordsIgnoringCase() {
        val fixes = listOf("parla piano" to "Parlà", "okta" to "Okta")
        assertEquals("Apri Parlà con Okta, non oktava", Vocab.applyFixes("Apri PARLA PIANO con okta, non oktava", fixes))
    }

    @Test
    fun reloadsTheFile() {
        val f = File.createTempFile("vocab", ".txt")
        val v = Vocab(f)
        v.write("jamf => Jamf\n")
        assertEquals("uso Jamf", v.apply("uso jamf"))
        f.delete()
    }
}
