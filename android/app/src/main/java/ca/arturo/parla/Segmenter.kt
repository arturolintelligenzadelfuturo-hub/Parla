package ca.arturo.parla

import kotlin.math.sqrt

/**
 * Cuts live audio into pieces at pauses, so each piece can be transcribed while you go on
 * talking: a piece ends after [minSec] once 0.3 s of quiet follows the voice, and never grows
 * past [maxSec] (then it is cut at its quietest 0.1 s). Words are never cut in a pause.
 */
class Segmenter(private val minSec: Double, private val maxSec: Double, private val rate: Int = Engine.RATE) {
    private var data = FloatArray(rate * 4)
    var size = 0
        private set
    private var quietRun = 0
    private var loud = 0.02f          // typical voice level, learnt as you speak
    private var noise = 0.002f        // background level: follows the quietest blocks
    private var voice = false

    /** Adds a block of samples; returns the pieces that are complete. */
    fun add(block: FloatArray): List<FloatArray> {
        if (size + block.size > data.size) data = data.copyOf(maxOf(data.size * 2, size + block.size))
        System.arraycopy(block, 0, data, size, block.size)
        size += block.size
        var sum = 0.0
        for (v in block) sum += v * v
        val rms = if (block.isEmpty()) 0f else sqrt(sum / block.size).toFloat()
        noise = if (rms < noise) rms else noise + (rms - noise) * 0.005f
        // as on the desktop: above the background, below the voice, so a soft word is never a pause
        val quietBelow = maxOf(0.004f, minOf(noise * 3f, 0.3f * loud))
        if (rms >= quietBelow) {
            loud = loud * 0.95f + rms * 0.05f
            quietRun = 0
            voice = true
        } else {
            quietRun += block.size
        }
        val out = ArrayList<FloatArray>(1)
        if (size >= minSec * rate && voice && quietRun >= rate * 3 / 10) {
            out += take(size)                         // the pause is the end of the piece
        } else if (size >= maxSec * rate) {
            out += take(quietestCut())
        }
        return out
    }

    /** What is left at the end of the recording (null when nothing). */
    fun flush(): FloatArray? = if (size == 0) null else take(size)

    private fun quietestCut(): Int {
        val win = rate / 10
        var best = size
        var bestE = Double.MAX_VALUE
        var pos = (minSec * rate).toInt()
        while (pos + win <= size) {
            var e = 0.0
            for (j in pos until pos + win) e += data[j] * data[j]
            if (e < bestE) { bestE = e; best = pos + win / 2 }
            pos += win
        }
        return best
    }

    private fun take(n: Int): FloatArray {
        val head = data.copyOf(n)
        System.arraycopy(data, n, data, 0, size - n)
        size -= n
        quietRun = minOf(quietRun, size)
        voice = false
        return head
    }
}
