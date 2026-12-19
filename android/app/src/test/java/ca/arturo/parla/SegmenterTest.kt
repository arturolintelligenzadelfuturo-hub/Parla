package ca.arturo.parla

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.sin

class SegmenterTest {
    private val rate = 16000

    private fun voice(sec: Double, amp: Float = 0.1f) = FloatArray((sec * rate).toInt()) { amp * sin(it * 0.06).toFloat() }
    private fun quiet(sec: Double) = FloatArray((sec * rate).toInt())

    /** Feeds 50 ms blocks, as the microphone does; returns the pieces and what is left. */
    private fun feed(seg: Segmenter, vararg parts: FloatArray): List<FloatArray> {
        val all = parts.fold(FloatArray(0)) { a, b -> a + b }
        val out = ArrayList<FloatArray>()
        var i = 0
        while (i < all.size) {
            val end = minOf(all.size, i + rate / 20)
            out += seg.add(all.copyOfRange(i, end))
            i = end
        }
        seg.flush()?.let { out += it }
        return out
    }

    @Test fun cutsAtPauseAfterMinimum() {
        val pieces = feed(Segmenter(2.0, 10.0, rate), voice(2.5), quiet(0.6), voice(1.0))
        assertEquals(2, pieces.size)
        // the first piece ends in the pause (2.5 s of voice + 0.3 s of quiet), not inside the words
        assertEquals(2.8, pieces[0].size / rate.toDouble(), 0.06)
        assertEquals(4.1 * rate, pieces.sumOf { it.size }.toDouble(), 1.0)
    }

    @Test fun shortPauseBeforeMinimumDoesNotCut() {
        val pieces = feed(Segmenter(4.0, 12.0, rate), voice(1.0), quiet(0.6), voice(1.0))
        assertEquals(1, pieces.size)
    }

    @Test fun neverLongerThanMaximum() {
        // talking without pauses: cut at the quietest spot, never past max
        val pieces = feed(Segmenter(2.0, 10.0, rate), voice(25.0))
        assertTrue(pieces.size >= 3)
        pieces.forEach { assertTrue(it.size <= 10 * rate) }
        assertEquals(25 * rate, pieces.sumOf { it.size })
    }

    @Test fun silenceAloneIsNotCutEarly() {
        val seg = Segmenter(2.0, 10.0, rate)
        val pieces = feed(seg, quiet(5.0))
        assertEquals(1, pieces.size)                  // only the flush at the end
        assertNull(seg.flush())
    }

    @Test fun softVoiceIsFollowed() {
        // a quiet speaker: the threshold learns the level, and the pause still cuts
        val pieces = feed(Segmenter(2.0, 10.0, rate), voice(3.0, 0.012f), quiet(0.6), voice(1.0, 0.012f))
        assertEquals(2, pieces.size)
    }

    @Test fun pauseOverNoiseStillCuts() {
        // a fan or a street behind: the pause is noise, not zero, and still ends the piece
        val rnd = java.util.Random(1)
        fun noisy(sec: Double, amp: Float) = FloatArray((sec * rate).toInt()) { (rnd.nextGaussian() * amp).toFloat() }
        val v1 = voice(2.5).also { a -> val n = noisy(2.5, 0.003f); for (i in a.indices) a[i] += n[i] }
        val pieces = feed(Segmenter(2.0, 10.0, rate), noisy(1.0, 0.003f), v1, noisy(0.5, 0.003f), voice(1.0))
        assertEquals(2, pieces.size)
    }
}
