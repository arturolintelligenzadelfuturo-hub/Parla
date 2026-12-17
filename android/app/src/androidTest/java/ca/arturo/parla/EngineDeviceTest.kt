package ca.arturo.parla

import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Runs on a phone or emulator that already has the model (download it in the app first, or
 * `adb push` it into the app's files/models folder). Put a 16 kHz mono 16-bit WAV at
 * files/test.wav and, if you like, the words it says in files/test.txt.
 *
 *     ./gradlew connectedDebugAndroidTest
 */
class EngineDeviceTest {
    private val ctx = InstrumentationRegistry.getInstrumentation().targetContext

    private fun readWav(f: File): FloatArray {
        val bytes = f.readBytes()
        var pos = 12
        while (pos + 8 <= bytes.size) {
            val id = String(bytes, pos, 4)
            val len = ByteBuffer.wrap(bytes, pos + 4, 4).order(ByteOrder.LITTLE_ENDIAN).int
            if (id == "data") {
                val sb = ByteBuffer.wrap(bytes, pos + 8, minOf(len, bytes.size - pos - 8)).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
                return FloatArray(sb.remaining()) { sb.get(it) / 32768f }
            }
            pos += 8 + len
        }
        error("no data chunk")
    }

    @Test
    fun transcribesARecording() {
        assumeTrue("model not installed", Engine.isInstalled(ctx))
        val wav = File(ctx.filesDir, "test.wav")
        assumeTrue("no files/test.wav", wav.isFile)
        val t0 = System.currentTimeMillis()
        Engine.load(ctx)
        val t1 = System.currentTimeMillis()
        val raw = Engine.transcribe(ctx, readWav(wav))
        val t2 = System.currentTimeMillis()
        val text = Parla.finish(ctx, raw, "it")
        android.util.Log.i("ParlaTest", "load ${t1 - t0} ms, transcribe ${t2 - t1} ms: $raw -> $text")
        assertTrue("empty transcription", raw.isNotBlank())
        File(ctx.filesDir, "test.txt").takeIf { it.isFile }?.let {
            assertEquals(it.readText().trim().lowercase(), raw.lowercase().replace(Regex("[^\\p{L}\\p{N} ']"), "").trim())
        }
    }

    @Test
    fun cleanupOnTheDeviceSameAsDesktop() {
        // Android's own regex engine (ICU), not the desktop JVM of the unit tests.
        val text = InstrumentationRegistry.getInstrumentation().context.assets.open("cleanup_cases.tsv").bufferedReader().readText()
        fun unesc(s: String) = s.replace("\\\\", "\u0000").replace("\\n", "\n").replace("\\t", "\t")
            .replace("\\r", "\r").replace("\u0000", "\\")
        val failures = ArrayList<String>()
        var count = 0
        for (line in text.lines()) {
            if (line.isEmpty()) continue
            val f = line.split('\t')
            val got = Cleanup.clean(unesc(f[3]), f[0], f[1] == "1", f[2] == "1")
            count++
            if (got != unesc(f[4])) failures += "[${f[0]}] «${f[3]}» want «${f[4]}» got «$got»"
        }
        assertTrue(count > 1000)
        assertEquals(failures.take(10).joinToString("\n"), 0, failures.size)
    }
}
