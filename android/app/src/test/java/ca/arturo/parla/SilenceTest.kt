package ca.arturo.parla

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

class SilenceTest {
    private fun tone(seconds: Double, amp: Float) =
        FloatArray((seconds * 16000).toInt()) { amp * sin(2 * PI * 220 * it / 16000).toFloat() }

    @Test
    fun softSpeechInA30sChunkIsNotSilence() {
        val chunk = FloatArray(16000 * 27) + tone(3.0, 0.015f)   // yellow light for 3 s of 30
        assertFalse(Recorder.isSilence(chunk))
    }

    @Test
    fun silenceAndASingleClickStaySilence() {
        assertTrue(Recorder.isSilence(FloatArray(0)))
        assertTrue(Recorder.isSilence(FloatArray(32000)))
        assertTrue(Recorder.isSilence(FloatArray(16000) + tone(0.05, 0.5f) + FloatArray(16000)))
    }

    @Test
    fun scatteredClicksAreSilence() {
        val gap = FloatArray(16000)
        assertTrue(Recorder.isSilence(gap + tone(0.1, 0.5f) + gap + tone(0.1, 0.5f) + gap + tone(0.1, 0.5f) + gap))
    }

    @Test
    fun shortLoudPieceIsNotSilence() {
        assertFalse(Recorder.isSilence(tone(0.2, 0.1f)))
    }
}
