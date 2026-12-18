package ca.arturo.parla

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import kotlin.math.sqrt

/**
 * Microphone at 16 kHz mono, as the speech model wants it.
 *
 * [onLevel] gets the loudness (RMS and peak, 0..1) about 20 times a second, for the wave and the colour.
 * With [pieces] (min to max seconds) the audio is cut at pauses and each piece is handed to
 * [onChunk] as soon as it ends (live text, meetings). With [keep], [stop] returns the whole recording.
 */
class Recorder(
    @Volatile private var onLevel: (rms: Float, peak: Float) -> Unit = { _, _ -> },
    pieces: Pair<Double, Double>? = null,
    private var onChunk: (FloatArray) -> Unit = {},
    private var keep: Boolean = pieces == null,
) {
    private val lock = Object()
    private var segmenter = pieces?.let { Segmenter(it.first, it.second) }   // guarded by lock
    private var record: AudioRecord? = null
    private var thread: Thread? = null
    @Volatile private var running = false
    private val kept = FloatBuffer()

    class MicError(message: String) : Exception(message)

    @SuppressLint("MissingPermission")    // callers check RECORD_AUDIO first
    fun start() {
        val rate = Engine.RATE
        val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (min <= 0) throw MicError("no microphone")
        val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, rate,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(min, rate))
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            throw MicError("microphone not available")
        }
        rec.startRecording()
        if (rec.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
            rec.release()
            throw MicError("microphone busy")
        }
        record = rec
        running = true
        thread = Thread({ loop(rec) }, "parla-mic").apply { start() }
    }

    /**
     * A dictation becomes a meeting without stopping the microphone: returns what was recorded
     * so far, and from now on hands [seconds]-long blocks to [cb] (and levels to [level]).
     */
    fun toChunks(pieces: Pair<Double, Double>, cb: (FloatArray) -> Unit, level: (Float, Float) -> Unit): FloatArray = synchronized(lock) {
        onChunk = cb
        onLevel = level
        segmenter = Segmenter(pieces.first, pieces.second)   // what the old one held is in kept
        keep = false
        kept.take()
    }

    private fun loop(rec: AudioRecord) {
        val block = ShortArray(Engine.RATE / 20)            // 50 ms
        while (running) {
            val n = rec.read(block, 0, block.size)
            if (n <= 0) continue
            var sum = 0.0
            var peak = 0f
            val f = FloatArray(n)
            for (i in 0 until n) {
                val v = block[i] / 32768f
                f[i] = v
                sum += v * v
                if (kotlin.math.abs(v) > peak) peak = kotlin.math.abs(v)
            }
            onLevel(sqrt(sum / n).toFloat(), peak)
            synchronized(lock) {
                if (keep) kept.add(f)
                segmenter?.add(f)?.forEach(onChunk)
            }
        }
    }

    /** Stops the microphone; returns the recording (empty for meetings). */
    fun stop(): FloatArray {
        running = false
        thread?.join(2000)
        thread = null
        record?.let {
            try { it.stop() } catch (_: IllegalStateException) {}
            it.release()
        }
        record = null
        return synchronized(lock) {
            // the last piece is handed over here, before stop() returns (even if the mic thread is slow)
            segmenter?.flush()?.let(onChunk)
            segmenter = null
            kept.take()
        }
    }

    val isRecording get() = running

    /** A growing float array. */
    private class FloatBuffer {
        private var data = FloatArray(Engine.RATE * 10)
        var size = 0
            private set

        fun add(f: FloatArray) {
            if (size + f.size > data.size) data = data.copyOf(maxOf(data.size * 2, size + f.size))
            System.arraycopy(f, 0, data, size, f.size)
            size += f.size
        }

        fun take(): FloatArray = data.copyOf(size).also { size = 0 }
    }

    /**
     * How the voice arrives, over the last second (as face.classify_voice on the desktop):
     * GOOD = blue, WEAK = yellow (a bit low), SILENT or LOUD = red (nothing heard / distorted).
     */
    class Meter {
        enum class Mood { GOOD, WEAK, SILENT, LOUD }
        private val rms = FloatArray(20)
        private val peaks = FloatArray(20)
        private var n = 0

        fun add(r: Float, p: Float) {
            rms[n % 20] = r; peaks[n % 20] = p; n++
        }

        fun reset() { n = 0; rms.fill(0f); peaks.fill(0f) }

        val mood: Mood
            get() {
                val count = minOf(n, 20)
                if (count < 12) return Mood.GOOD          // the first half second: no verdict yet
                if ((0 until count).count { peaks[it] >= 0.98f } >= 2) return Mood.LOUD
                val best = (0 until count).maxOf { rms[it] }
                return when {
                    best < 0.006f -> Mood.SILENT
                    best < 0.02f -> Mood.WEAK
                    else -> Mood.GOOD
                }
            }
    }

    companion object {
        /**
         * Same rule as the desktop (audio.is_silence): judged on short frames (~0.13 s), not on
         * the average of the whole piece, so a few seconds of soft voice in a 30 s meeting
         * chunk are not thrown away. About 0.4 s in a row above the threshold counts as speech
         * (a few clicks or a cough do not).
         */
        fun isSilence(samples: FloatArray, threshold: Float = 0.006f, frame: Int = 2048, minFrames: Int = 3): Boolean {
            if (samples.isEmpty()) return true
            val need = minOf(minFrames, (samples.size + frame - 1) / frame)
            var run = 0
            var i = 0
            while (i < samples.size) {
                val end = minOf(samples.size, i + frame)
                var sum = 0.0
                for (j in i until end) sum += samples[j] * samples[j]
                run = if (sqrt(sum / (end - i)) >= threshold) run + 1 else 0
                if (run >= need) return false
                i = end
            }
            return true
        }
    }
}
