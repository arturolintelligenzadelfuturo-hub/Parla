package ca.arturo.parla

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

class SplitTest {
    @Test
    fun longAudioIsCutAtPauses() {
        val rate = 16000
        val x = FloatArray(rate * 130) { 0.1f * sin(2 * PI * 200 * it / rate).toFloat() }
        for (q in listOf(25.0, 52.0, 80.0, 111.0)) for (i in (q * rate).toInt() until ((q + 0.3) * rate).toInt()) x[i] = 0f
        val cuts = Engine.splitPoints(x)
        assertTrue(cuts.isNotEmpty())
        cuts.zip(listOf(25.0, 52.0, 80.0)).forEach { (c, q) -> assertTrue("$c", abs(c.toDouble() / rate - q - 0.15) < 0.2) }
    }

    @Test
    fun shortAudioIsOnePiece() {
        assertEquals(emptyList<Int>(), Engine.splitPoints(FloatArray(16000 * 45)))
    }
}
