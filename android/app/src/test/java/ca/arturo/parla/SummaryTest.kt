package ca.arturo.parla

import org.junit.Assert.assertEquals
import org.junit.Test

/** Same result as the desktop's meeting.extractive_summary on the same pieces (max_points=3). */
class SummaryTest {
    @Test
    fun sameAsDesktop() {
        val texts = listOf(
            "Buongiorno a tutti, oggi parliamo del budget del progetto Parlà per il prossimo trimestre.",
            "Abbiamo deciso di rilasciare la versione Android entro la fine di gennaio con il modello Parakeet.",
            "Marco si occupa di preparare il pacchetto Debian e di mandare le note di rilascio.",
            "Il budget del progetto resta uguale, ma il progetto Android richiede più prove sui telefoni.",
            "Va bene? Sì sì, ok va bene.",
            "Dobbiamo provare il microfono su tre telefoni diversi prima del rilascio del progetto. Poi vediamo il resto della lista dei telefoni nuovi.",
        )
        val r = Summary.extractive(texts, "it", maxPoints = 3)
        assertEquals(listOf(texts[0], texts[3], "Dobbiamo provare il microfono su tre telefoni diversi prima del rilascio del progetto."), r.summary)
        assertEquals(emptyList<String>(), r.decisions)
        assertEquals(listOf(texts[1], texts[2], "Dobbiamo provare il microfono su tre telefoni diversi prima del rilascio del progetto."), r.actions)
    }

    @Test
    fun emptyMeeting() {
        val r = Summary.extractive(emptyList(), "fr")
        assertEquals(0, r.summary.size + r.decisions.size + r.actions.size)
    }
}
