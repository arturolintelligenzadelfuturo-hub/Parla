package ca.arturo.parla

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UpdaterTest {
    private val sha = "a".repeat(64)
    private fun asset(name: String, tag: String = "v0.16.0", url: String? = null, digest: String = sha,
                      size: Long = 30_000_000, pre: Boolean = false, draft: Boolean = false) =
        Updater.Asset(tag, name, url ?: "https://github.com/${Updater.REPO}/releases/download/$tag/$name", digest, size, draft, pre)

    @Test
    fun versions() {
        assertTrue(Updater.isNewer("0.15.0-android2", "0.15.0-android1"))
        assertTrue(Updater.isNewer("0.16.0-android1", "0.15.0-android9"))
        assertTrue(Updater.isNewer("0.15.1", "0.15.0-android3"))
        assertFalse(Updater.isNewer("0.15.0-android1", "0.15.0-android1"))
        assertFalse(Updater.isNewer("0.14.9-android5", "0.15.0-android1"))
    }

    @Test
    fun picksTheNewestUsableApk() {
        val rel = Updater.pick(listOf(
            asset("parla_0.16.0_all.deb"),
            asset("parla-android_0.16.0-android1.apk"),
            asset("parla-android_0.17.0-android1.apk", tag = "v0.17.0", pre = true),        // pre-release: no
            asset("parla-android_0.18.0-android1.apk", tag = "v0.18.0", draft = true),      // draft: no
            asset("parla-android_0.19.0-android1.apk", url = "https://evil.example/p.apk"), // not from the repo
            asset("parla-android_0.20.0-android1.apk", digest = ""),                         // no digest
            asset("parla-android_0.21.0-android1.apk", size = 900_000_000),                  // too big
        ), "0.15.0-android2")
        assertEquals("0.16.0-android1", rel?.version)
        assertEquals(sha, rel?.sha256)
    }

    @Test
    fun nothingWhenUpToDate() {
        assertNull(Updater.pick(listOf(asset("parla-android_0.15.0-android2.apk")), "0.15.0-android2"))
        assertNull(Updater.pick(emptyList(), "0.15.0-android2"))
    }
}
