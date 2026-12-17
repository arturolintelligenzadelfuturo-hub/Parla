package ca.arturo.parla

import android.content.Context
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File

/** Reads signatures the way the updater does, on the device's own Android version. */
class UpdaterDeviceTest {
    private val ctx: Context = InstrumentationRegistry.getInstrumentation().targetContext

    @Test fun signatureOfADownloadedApkIsRead() {
        val apk = File(ctx.applicationInfo.sourceDir)
        val info = ctx.packageManager.getPackageArchiveInfo(apk.path, Updater.SIG_FLAGS)
        val signers = Updater.signers(info)
        assertTrue("no signer read from the APK file", signers.isNotEmpty())
        // the same certificate as the installed app
        val installed = Updater.signers(ctx.packageManager.getPackageInfo(ctx.packageName, Updater.SIG_FLAGS))
        assertEquals(installed, signers)
    }

    @Test fun releaseBuildPassesTheSignatureCheckButNotTheVersionCheck() {
        assumeTrue("only on the release-signed app (-PreleaseTests)", Updater.installedIsRelease(ctx))
        val copy = File(ctx.cacheDir, "same.apk")
        File(ctx.applicationInfo.sourceDir).copyTo(copy, overwrite = true)
        // same versionCode as installed: refused as not newer (the signature is checked after)
        assertEquals("update_not_newer", Updater.verify(ctx, copy))
        val info = ctx.packageManager.getPackageArchiveInfo(copy.path, Updater.SIG_FLAGS)
        assertEquals(listOf(Updater.SIGNER_SHA256), Updater.signers(info))
        copy.delete()
    }
}
