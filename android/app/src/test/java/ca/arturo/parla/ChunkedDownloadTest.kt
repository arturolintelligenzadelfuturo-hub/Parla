package ca.arturo.parla

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.util.concurrent.atomic.AtomicInteger
import kotlin.random.Random

class ChunkedDownloadTest {
    @get:Rule val dir = TemporaryFolder()

    private val data = Random(7).nextBytes(1_000_003)

    private fun source(failEvery: Int = 0, delayMs: Long = 0): (Long, Long) -> InputStream {
        val calls = AtomicInteger()
        return { start, end ->
            val n = calls.incrementAndGet()
            if (failEvery > 0 && n % failEvery == 0) throw IOException("network hiccup")
            if (delayMs > 0) Thread.sleep(delayMs)
            val bytes = data.copyOfRange(start.toInt(), end.toInt() + 1)
            // also cut some connections half way, to test the resume inside a piece
            if (failEvery > 0 && n % (failEvery + 1) == 0) object : InputStream() {
                var i = 0
                override fun read(): Int = if (i < bytes.size / 2) bytes[i++].toInt() and 0xff else throw IOException("cut")
            } else ByteArrayInputStream(bytes)
        }
    }

    private fun readAll(dl: ChunkedDownload): ByteArray = dl.Stream().use { it.readBytes() }

    @Test fun readsInOrderWhilePiecesArriveInParallel() {
        val dl = ChunkedDownload(dir.newFile("p"), dir.root.resolve("m"), data.size.toLong(), source(failEvery = 5, delayMs = 2),
            { false }, chunk = 65_536, parallel = 4, retryPauseMs = 1)
        dl.prepare()
        val workers = dl.startWorkers()
        assertArrayEquals(data, readAll(dl))
        workers.forEach { it.join(5000) }
        assertEquals(data.size.toLong(), dl.received)
    }

    @Test fun goesOnWhereItStopped() {
        val part = dir.root.resolve("p")
        val map = dir.root.resolve("m")
        val opened = AtomicInteger(0)
        val src0 = source()
        // the user cancels once 6 pieces have been asked for
        val first = ChunkedDownload(part, map, data.size.toLong(), { s, e -> opened.incrementAndGet(); src0(s, e) },
            { opened.get() >= 6 },
            chunk = 65_536, parallel = 2, retryPauseMs = 1)
        first.prepare()
        first.startWorkers().forEach { it.join(5000) }
        assertTrue(first.error is Engine.Cancelled)
        val kept = map.readLines().size
        assertTrue("some pieces kept: $kept", kept in 1 until first.count)

        val asked = AtomicInteger()
        val src = source()
        val second = ChunkedDownload(part, map, data.size.toLong(), { s, e -> asked.incrementAndGet(); src(s, e) }, { false },
            chunk = 65_536, parallel = 3, retryPauseMs = 1)
        second.prepare()
        val workers = second.startWorkers()
        assertArrayEquals(data, readAll(second))
        workers.forEach { it.join(5000) }
        assertEquals(second.count - kept, asked.get())       // only the missing pieces again
    }

    @Test fun anOldOneGoDownloadIsReused() {
        val part = dir.root.resolve("p")
        part.writeBytes(data.copyOfRange(0, 200_000))        // what the older Parlà left
        val asked = AtomicInteger()
        val src = source()
        val dl = ChunkedDownload(part, dir.root.resolve("m"), data.size.toLong(), { s, e -> asked.incrementAndGet(); src(s, e) },
            { false }, chunk = 65_536, parallel = 2, retryPauseMs = 1)
        dl.prepare()
        val workers = dl.startWorkers()
        assertArrayEquals(data, readAll(dl))
        workers.forEach { it.join(5000) }
        assertEquals(dl.count - 3, asked.get())               // 3 whole pieces were already there
    }

    @Test fun aBrokenNetworkStopsTheReader() {
        val dl = ChunkedDownload(dir.root.resolve("p"), dir.root.resolve("m"), data.size.toLong(),
            { _, _ -> throw java.net.UnknownHostException("github.com") }, { false },
            chunk = 65_536, parallel = 2, retryPauseMs = 1)
        dl.prepare()
        dl.startWorkers()
        try {
            readAll(dl)
            fail("should stop")
        } catch (e: java.net.UnknownHostException) {
            // the network error reaches the caller as it is, for a plain-words message
        }
    }
}
