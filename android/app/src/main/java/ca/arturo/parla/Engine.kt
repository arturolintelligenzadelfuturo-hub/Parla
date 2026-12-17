package ca.arturo.parla

import android.content.Context
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineTransducerModelConfig
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream
import java.io.BufferedInputStream
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Parakeet TDT 0.6B v3 (NVIDIA, CC-BY-4.0) through sherpa-onnx, fully on the phone.
 * The same int8 model as the desktop (src/parla/stt.py): downloaded once, pinned by SHA-256.
 */
object Engine {
    const val DIR = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
    const val URL_MODEL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$DIR.tar.bz2"
    const val SHA256 = "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1"
    const val BYTES = 488_251_891L
    val FILES = listOf("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
    const val RATE = 16000

    class Cancelled : IOException("cancelled")

    private val lock = Object()
    @Volatile private var recognizer: OfflineRecognizer? = null

    fun modelsDir(ctx: Context) = File(ctx.filesDir, "models")
    fun modelDir(ctx: Context) = File(modelsDir(ctx), DIR)
    fun isInstalled(ctx: Context) = FILES.all { File(modelDir(ctx), it).isFile }
    val isLoaded get() = recognizer != null

    /** Loads the model in memory (a few seconds, about 1 GB of RAM). */
    fun load(ctx: Context): OfflineRecognizer = synchronized(lock) {
        recognizer?.let { return it }
        val dir = modelDir(ctx)
        val threads = Runtime.getRuntime().availableProcessors().coerceIn(1, 4)
        val config = OfflineRecognizerConfig(
            featConfig = FeatureConfig(sampleRate = RATE, featureDim = 80),
            modelConfig = OfflineModelConfig(
                transducer = OfflineTransducerModelConfig(
                    encoder = File(dir, "encoder.int8.onnx").path,
                    decoder = File(dir, "decoder.int8.onnx").path,
                    joiner = File(dir, "joiner.int8.onnx").path,
                ),
                tokens = File(dir, "tokens.txt").path,
                modelType = "nemo_transducer",
                numThreads = threads,
                provider = "cpu",
            ),
            decodingMethod = "greedy_search",
        )
        OfflineRecognizer(null, config).also { recognizer = it }
    }

    /**
     * Raw text of a 16 kHz mono recording. Parakeet recognises the language by itself.
     * Recordings over ~50 s are decoded in pieces of 20-30 s, the last up to 40 s (see [splitPoints]): in one go,
     * memory and time grow much faster than the length (5 minutes took 4 GB on the desktop).
     */
    fun transcribe(ctx: Context, samples: FloatArray): String {
        if (samples.isEmpty()) return ""
        val rec = load(ctx)
        val bounds = listOf(0) + splitPoints(samples) + listOf(samples.size)
        return bounds.zipWithNext().joinToString(" ") { (a, b) ->
            synchronized(lock) {                  // one stream at a time per recognizer
                val stream = rec.createStream()
                try {
                    stream.acceptWaveform(samples.copyOfRange(a, b), RATE)
                    rec.decode(stream)
                    rec.getResult(stream).text
                } finally {
                    stream.release()
                }
            }
        }.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")
    }

    /**
     * Where long audio is cut (as stt.split_points on the desktop): the quietest 0.1 s between
     * 20 and 30 s after the previous cut. Empty when the audio fits in one piece (up to ~50 s).
     */
    fun splitPoints(samples: FloatArray, rate: Int = RATE, piece: Double = 30.0, shortest: Double = 20.0): List<Int> {
        val n = samples.size
        val size = (piece * rate).toInt()
        val low = (shortest * rate).toInt()
        val win = rate / 10
        require(win > 0 && piece > shortest) { "rate >= 10 and piece > shortest" }
        if (n <= size + low) return emptyList()
        val cuts = ArrayList<Int>()
        var start = 0
        while (n - start > size + low / 2) {
            var best = start + low
            var bestEnergy = Double.MAX_VALUE
            var pos = start + low
            while (pos + win <= start + size) {
                var e = 0.0
                for (j in pos until pos + win) e += samples[j] * samples[j]
                if (e < bestEnergy) { bestEnergy = e; best = pos + win / 2 }
                pos += win
            }
            cuts.add(best)
            start = best
        }
        return cuts
    }

    /**
     * Downloads and unpacks the model. Progress 0..100: download 0..90, unpack 90..100.
     * An interrupted download resumes where it stopped.
     */
    fun download(ctx: Context, onProgress: (Int) -> Unit, cancelled: () -> Boolean) {
        val root = modelsDir(ctx).apply { mkdirs() }
        val part = File(root, "$DIR.tar.bz2.part")
        val digest = MessageDigest.getInstance("SHA-256")
        var done = 0L
        if (part.isFile && part.length() in 1 until BYTES) {
            part.inputStream().use { input -> done = feed(input, digest, null) }
        } else {
            part.delete()
        }
        var conn = URL(URL_MODEL).openConnection() as HttpURLConnection
        conn.connectTimeout = 30_000
        conn.readTimeout = 60_000
        if (done > 0) conn.setRequestProperty("Range", "bytes=$done-")
        conn.connect()
        if (done > 0 && conn.responseCode != HttpURLConnection.HTTP_PARTIAL) {   // no resume: start again
            conn.disconnect()
            part.delete(); digest.reset(); done = 0
            conn = URL(URL_MODEL).openConnection() as HttpURLConnection
            conn.connectTimeout = 30_000
            conn.readTimeout = 60_000
        }
        if (conn.responseCode !in 200..299) throw IOException("HTTP ${conn.responseCode}")
        try {
            FileOutputStream(part, done > 0).use { out ->
                conn.inputStream.use { input ->
                    val buf = ByteArray(1 shl 16)
                    var last = -1
                    while (true) {
                        if (cancelled()) throw Cancelled()
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        digest.update(buf, 0, n)
                        done += n
                        val pct = (90 * done / BYTES).toInt().coerceAtMost(90)
                        if (pct != last) { onProgress(pct); last = pct }
                    }
                }
            }
        } finally {
            conn.disconnect()
        }
        val got = digest.digest().joinToString("") { "%02x".format(it) }
        if (got != SHA256) {
            part.delete()
            throw IOException("checksum mismatch: the download is damaged, try again")
        }
        onProgress(91)
        unpack(part, root, cancelled)
        part.delete()
        if (!isInstalled(ctx)) throw IOException("the model archive is incomplete")
        onProgress(100)
    }

    private fun feed(input: java.io.InputStream, md: MessageDigest, out: java.io.OutputStream?): Long {
        val buf = ByteArray(1 shl 16)
        var total = 0L
        while (true) {
            val n = input.read(buf)
            if (n < 0) return total
            md.update(buf, 0, n)
            out?.write(buf, 0, n)
            total += n
        }
    }

    /** Only the model files: no test recordings, nothing outside the model folder. */
    private fun unpack(archive: File, root: File, cancelled: () -> Boolean) {
        val tmp = File(root, "$DIR.tmp").apply { deleteRecursively(); mkdirs() }
        TarArchiveInputStream(BZip2CompressorInputStream(BufferedInputStream(archive.inputStream(), 1 shl 16))).use { tar ->
            while (true) {
                val entry = tar.nextEntry ?: break
                if (cancelled()) throw Cancelled()
                val name = entry.name
                if (!entry.isFile || !name.startsWith("$DIR/") || "/test_wavs/" in name ||
                    name.split('/').any { it == ".." }) continue
                val dest = File(tmp, name.removePrefix("$DIR/"))
                if (!dest.canonicalPath.startsWith(tmp.canonicalPath + File.separator)) continue
                dest.parentFile?.mkdirs()
                dest.outputStream().use { tar.copyTo(it, 1 shl 16) }
            }
        }
        val dir = File(root, DIR)
        dir.deleteRecursively()
        if (!tmp.renameTo(dir)) throw IOException("cannot move the model into place")
    }
}
