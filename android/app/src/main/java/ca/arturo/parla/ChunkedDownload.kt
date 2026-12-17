package ca.arturo.parla

import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.RandomAccessFile
import java.util.concurrent.atomic.AtomicLong

/**
 * Downloads one big file in pieces, several at a time, into [part]. A reader can stream the file
 * in order while the rest is still arriving ([Stream] waits for the piece it needs), so the
 * model is unpacked during the download instead of after it.
 *
 * The finished pieces are listed in [map], so an interrupted download goes on where it stopped.
 * [open] must return exactly the bytes start..end (inclusive) of the file.
 * Nothing here trusts the content: the caller checks the SHA-256 of everything it read.
 */
class ChunkedDownload(
    private val part: File,
    private val map: File,
    val size: Long,
    private val open: (start: Long, end: Long) -> InputStream,
    private val cancelled: () -> Boolean,
    private val chunk: Long = 8L shl 20,
    private val parallel: Int = 4,
    private val retryPauseMs: Long = 1000,
) {
    val count = ((size + chunk - 1) / chunk).toInt()
    private val done = BooleanArray(count)
    private val lock = Object()
    private var next = 0
    @Volatile var error: Throwable? = null
        private set
    private val got = AtomicLong()
    @Volatile private var readPos = 0L

    /** Bytes on disk (pieces from an earlier run included). */
    val received get() = got.get()
    /** Bytes the reader has taken so far. */
    val consumed get() = readPos

    private fun start(i: Int) = i * chunk
    private fun length(i: Int) = minOf(chunk, size - start(i))

    /** Reads what an earlier run left, and makes [part] the full size. */
    fun prepare() {
        if (part.isFile && part.length() == size && map.isFile) {
            map.readLines().mapNotNull { it.trim().toIntOrNull() }.filter { it in 0 until count }.forEach { done[it] = true }
        } else if (part.isFile && part.length() in 1..size && !map.exists()) {
            // left by an older Parlà, which downloaded in one go: its beginning is good
            // (if not, the SHA-256 check at the end finds it and everything is downloaded again)
            val whole = if (part.length() == size) count else (part.length() / chunk).toInt()
            for (i in 0 until whole) done[i] = true
        } else {
            part.delete()
            map.delete()
        }
        part.parentFile?.mkdirs()
        RandomAccessFile(part, "rw").use { it.setLength(size) }
        map.writeText((0 until count).filter { done[it] }.joinToString("") { "$it\n" })
        got.set((0 until count).filter { done[it] }.sumOf { length(it) })
    }

    /** Bytes still to download. */
    fun missing() = size - received

    fun startWorkers(): List<Thread> = (0 until parallel).map { n ->
        Thread({ work() }, "parla-download-$n").apply { isDaemon = true; start() }
    }

    /** Stops every worker; the first reason is kept. */
    fun stop(why: Throwable) = synchronized(lock) {
        if (error == null) error = why
        lock.notifyAll()
    }

    private fun take(): Int? = synchronized(lock) {
        while (next < count && done[next]) next++
        if (next >= count) null else next++
    }

    private fun work() {
        try {
            RandomAccessFile(part, "rw").use { raf ->
                val buf = ByteArray(1 shl 16)
                while (error == null) {
                    val i = take() ?: return
                    var pos = start(i)
                    val end = pos + length(i)
                    var tries = 0
                    while (pos < end) {
                        if (error != null) return
                        if (cancelled()) throw Engine.Cancelled()
                        try {
                            open(pos, end - 1).use { input ->
                                while (pos < end) {
                                    if (error != null) return
                                    if (cancelled()) throw Engine.Cancelled()
                                    val n = input.read(buf, 0, minOf(buf.size.toLong(), end - pos).toInt())
                                    if (n < 0) throw IOException("the connection closed early")
                                    raf.seek(pos)
                                    raf.write(buf, 0, n)
                                    pos += n
                                    got.addAndGet(n.toLong())
                                    tries = 0                // it moves: only drops in a row count
                                }
                            }
                        } catch (e: Engine.Cancelled) {
                            throw e
                        } catch (e: IOException) {
                            // a short network hiccup: try the rest of this piece again, then give up
                            if (++tries >= 4) throw e
                            Thread.sleep(retryPauseMs * tries)
                        }
                    }
                    raf.fd.sync()
                    synchronized(lock) {
                        done[i] = true
                        map.appendText("$i\n")
                        lock.notifyAll()
                    }
                }
            }
        } catch (e: Throwable) {
            stop(e)
        }
    }

    /** The file in order; each read waits until its piece has arrived. */
    inner class Stream : InputStream() {
        private val raf = RandomAccessFile(part, "r")
        private var pos = 0L

        private fun waitFor(i: Int) = synchronized(lock) {
            while (!done[i]) {
                error?.let { throw it as? IOException ?: IOException(it) }
                if (cancelled()) throw Engine.Cancelled()
                lock.wait(500)
            }
        }

        override fun read(): Int {
            val one = ByteArray(1)
            return if (read(one, 0, 1) < 0) -1 else one[0].toInt() and 0xff
        }

        override fun read(b: ByteArray, off: Int, len: Int): Int {
            if (len == 0) return 0
            if (pos >= size) return -1
            val i = (pos / chunk).toInt()
            waitFor(i)
            val n = minOf(len.toLong(), start(i) + length(i) - pos).toInt()
            raf.seek(pos)
            val r = raf.read(b, off, n)
            if (r > 0) { pos += r; readPos = pos }
            return r
        }

        override fun close() = raf.close()
    }

    /** Forgets everything downloaded (after a failed checksum). */
    fun discard() {
        part.delete()
        map.delete()
    }
}
