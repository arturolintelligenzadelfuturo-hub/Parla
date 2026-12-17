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

    @Test
    fun piecesStayBetween10And40Seconds() {
        val rate = 16000
        for (secs in listOf(50.0, 50.0 + 1.0 / rate, 51.0, 75.5, 300.0, 1200.0)) {
            val n = (secs * rate).toInt()
            val x = FloatArray(n) { 0.05f * sin(it * 0.37f + (it % 7919) * 0.001f) }   // no real pause
            val bounds = listOf(0) + Engine.splitPoints(x) + listOf(n)
            bounds.zipWithNext().forEach { (a, b) ->
                val len = (b - a).toDouble() / rate
                assertTrue("$secs s: piece of $len s", if (bounds.size == 2) len <= 50.0 else len in 10.0..40.0)
            }
        }
        // all silent: even cuts, still ending
        assertTrue(Engine.splitPoints(FloatArray(rate * 200)).zipWithNext().all { (a, b) -> b > a })
    }
}
