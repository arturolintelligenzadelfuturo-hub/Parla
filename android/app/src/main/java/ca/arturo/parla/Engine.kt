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

    /** Where a download stands: [pct] 0..100, [speed] in bytes/s (0 = unknown), [eta] in s (-1 = unknown). */
    class Progress(val pct: Int, val speed: Long, val eta: Int, val downloaded: Boolean)

    class NoSpace : IOException("not enough free space")
    /** The archive is damaged (checksum, bz2 or tar error): it is downloaded again from scratch. */
    class Damaged(why: String) : IOException(why)

    /** Room for the archive being downloaded plus the unpacked model (about 680 MB). */
    private const val UNPACKED = 680L * 1024 * 1024

    /**
     * Downloads the model in pieces, four at a time, and unpacks it while it arrives: the
     * slow part (bz2) no longer waits for the end of the download. An interrupted download
     * goes on where it stopped. Nothing is kept unless the SHA-256 of the whole archive matches.
     */
    fun download(ctx: Context, onProgress: (Progress) -> Unit, cancelled: () -> Boolean) {
        val root = modelsDir(ctx).apply { mkdirs() }
        val dl = ChunkedDownload(File(root, "$DIR.tar.bz2.part"), File(root, "$DIR.tar.bz2.pieces"), BYTES,
            ::openRange, cancelled)
        dl.prepare()
        if (root.usableSpace < dl.missing() + UNPACKED) throw NoSpace()
        val tmp = File(root, "$DIR.tmp").apply { deleteRecursively(); mkdirs() }
        val workers = dl.startWorkers()
        val reporting = java.util.concurrent.atomic.AtomicBoolean(true)
        val reporter = Thread({ report(dl, onProgress, reporting) }, "parla-download-progress").apply { isDaemon = true; start() }
        try {
            val md = MessageDigest.getInstance("SHA-256")
            dl.Stream().use { raw ->
                val hashed = java.security.DigestInputStream(raw, md)
                val tar = TarArchiveInputStream(BZip2CompressorInputStream(BufferedInputStream(hashed, 1 shl 16)))
                extract(tar, tmp, cancelled)
                val buf = ByteArray(1 shl 16)
                while (hashed.read(buf) >= 0) Unit          // the rest of the file counts for the checksum too
            }
            val sum = md.digest().joinToString("") { "%02x".format(it) }
            if (sum != SHA256) {
                dl.discard()
                throw Damaged("checksum mismatch")
            }
            val dir = File(root, DIR)
            dir.deleteRecursively()
            if (!tmp.renameTo(dir)) throw IOException("cannot move the model into place")
            dl.discard()
            if (!isInstalled(ctx)) throw IOException("the model archive is incomplete")
            onProgress(Progress(100, 0, 0, true))
        } catch (e: Throwable) {
            // not the network and not the user: the pieces on disk are bad (bz2 or tar error),
            // so they are thrown away, or every new try would fail the same way
            val damaged = dl.error == null && e !is Cancelled && !cancelled() && e !is NoSpace
            dl.stop(e)
            tmp.deleteRecursively()
            if (damaged || e is Damaged) {
                dl.discard()
                throw Damaged(e.message ?: e.toString())
            }
            throw e
        } finally {
            dl.stop(Cancelled())                             // no-op when it already ended
            reporting.set(false)
            workers.forEach { it.join(5000) }
            reporter.join(2000)
        }
    }

    /** Percentage, speed and time left, twice a second. */
    private fun report(dl: ChunkedDownload, onProgress: (Progress) -> Unit, on: java.util.concurrent.atomic.AtomicBoolean) {
        var lastGot = dl.received
        var lastRead = dl.consumed
        var lastT = System.nanoTime()
        var speed = 0.0                                      // download, bytes/s (smoothed)
        var unpack = 0.0                                     // unpacking when it is not waiting, bytes/s
        while (on.get()) {
            Thread.sleep(500)
            val now = System.nanoTime()
            val dt = (now - lastT) / 1e9
            val gotNow = dl.received
            val readNow = dl.consumed
            val s = (gotNow - lastGot) / dt
            speed = if (speed == 0.0) s else speed * 0.85 + s * 0.15
            // the unpacking rate tells how fast it can go only while data is waiting for it
            if (gotNow - readNow > 16L shl 20 || gotNow >= dl.size) {
                val u = (readNow - lastRead) / dt
                if (u > 0) unpack = if (unpack == 0.0) u else unpack * 0.85 + u * 0.15
            }
            lastGot = gotNow; lastRead = readNow; lastT = now
            val downloaded = gotNow >= dl.size
            val etaDl = if (downloaded) 0.0 else if (speed > 1) (dl.size - gotNow) / speed else -1.0
            val etaUn = if (unpack > 1) (dl.size - readNow) / unpack else -1.0
            val eta = when {
                etaDl < 0 -> -1
                etaUn < 0 -> if (downloaded) -1 else etaDl.toInt()
                else -> maxOf(etaDl, etaUn).toInt()
            }
            val pct = (100 * readNow / dl.size).toInt().coerceIn(0, 99)
            if (on.get()) onProgress(Progress(pct, if (downloaded) 0 else speed.toLong(), eta, downloaded))
        }
    }

    /** One piece of the archive over https, refused unless the server sends exactly that piece. */
    private fun openRange(start: Long, end: Long): java.io.InputStream {
        val conn = URL(URL_MODEL).openConnection() as HttpURLConnection
        conn.connectTimeout = 30_000
        conn.readTimeout = 60_000
        conn.setRequestProperty("Range", "bytes=$start-$end")
        try {
            val code = conn.responseCode
            if (conn.url.protocol != "https") throw IOException("insecure redirect")
            if (code != HttpURLConnection.HTTP_PARTIAL) throw IOException("HTTP $code")
            val range = conn.getHeaderField("Content-Range") ?: ""
            if (!range.startsWith("bytes $start-$end/")) throw IOException("unexpected piece: $range")
        } catch (e: IOException) {
            conn.disconnect()
            throw e
        }
        return object : java.io.FilterInputStream(conn.inputStream) {
            override fun close() { try { super.close() } finally { conn.disconnect() } }
        }
    }

    /** Only the model files: no test recordings, nothing outside the model folder. */
    private fun extract(tar: TarArchiveInputStream, tmp: File, cancelled: () -> Boolean) {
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
}
