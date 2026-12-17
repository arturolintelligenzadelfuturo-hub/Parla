package ca.arturo.parla

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.os.Build
import org.json.JSONArray
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Updates from the GitHub releases of Parlà.
 *
 * Once a day (and from the ⋯ menu) the app asks GitHub for the newest release that carries
 * an APK named parla-android_<version>.apk. A newer one is downloaded only when you tap
 * "Aggiorna", then checked before Android is asked to install it:
 *  - SHA-256 of the file = the digest GitHub publishes for that release file;
 *  - same app (package name), higher version code;
 *  - signed by the Parlà release key (its certificate is pinned below), like the installed app.
 * Android then shows its own confirmation; nothing is installed without your tap.
 * The only data sent is the request for the release list (no voice, no text).
 */
object Updater {
    const val REPO = "arturolintelligenzadelfuturo-hub/Parla"
    /** SHA-256 of the Parlà release signing certificate. */
    const val SIGNER_SHA256 = "3eb35f9b82ecb739138ba82b0de446a2311327cedc5f94137c002e55c56d0edd"
    private const val API = "https://api.github.com/repos/$REPO/releases?per_page=10"
    private const val DOWNLOAD_PREFIX = "https://github.com/$REPO/releases/download/"
    private const val MAX_BYTES = 200L * 1024 * 1024
    private val ASSET = Regex("^parla-android_([0-9][0-9A-Za-z.\\-]*)\\.apk$")
    const val DAY_MS = 24L * 3600 * 1000

    data class Asset(val tag: String, val name: String, val url: String, val sha256: String, val size: Long,
                     val draft: Boolean = false, val prerelease: Boolean = false)
    data class Release(val version: String, val tag: String, val url: String, val sha256: String, val size: Long)

    /** "0.15.0-android2" -> [0, 15, 0, 2]: numbers compared one by one. */
    fun versionKey(v: String): List<Int> =
        Regex("\\d+").findAll(v).map { it.value.toBigInteger().min(Int.MAX_VALUE.toBigInteger()).toInt() }.toList()

    fun isNewer(remote: String, local: String): Boolean {
        val a = versionKey(remote)
        val b = versionKey(local)
        for (i in 0 until maxOf(a.size, b.size)) {
            val x = a.getOrElse(i) { 0 }
            val y = b.getOrElse(i) { 0 }
            if (x != y) return x > y
        }
        return false
    }

    /** The newest usable APK among the release files, if newer than [current]. */
    fun pick(assets: List<Asset>, current: String): Release? = assets
        .filter { !it.draft && !it.prerelease }
        .mapNotNull { a ->
            val v = ASSET.matchEntire(a.name)?.groupValues?.get(1) ?: return@mapNotNull null
            if (!a.url.startsWith(DOWNLOAD_PREFIX) || !Regex("^[0-9a-f]{64}$").matches(a.sha256) ||
                a.size <= 0 || a.size > MAX_BYTES) return@mapNotNull null
            Release(v, a.tag, a.url, a.sha256, a.size)
        }
        .filter { isNewer(it.version, current) }
        .maxWithOrNull { x, y -> if (isNewer(x.version, y.version)) 1 else if (isNewer(y.version, x.version)) -1 else 0 }

    fun currentVersion(ctx: Context): String =
        ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionName ?: "0"

    /** Asks GitHub for the release list (network: call it off the main thread). */
    fun check(ctx: Context): Release? {
        val conn = URL(API).openConnection() as HttpURLConnection
        conn.connectTimeout = 15_000
        conn.readTimeout = 20_000
        conn.setRequestProperty("Accept", "application/vnd.github+json")
        conn.setRequestProperty("User-Agent", "Parla-Android")
        try {
            if (conn.responseCode != 200) throw IOException("HTTP ${conn.responseCode}")
            val text = conn.inputStream.bufferedReader().use { it.readText() }
            val releases = JSONArray(text)
            val assets = ArrayList<Asset>()
            for (i in 0 until releases.length()) {
                val r = releases.getJSONObject(i)
                val list = r.optJSONArray("assets") ?: continue
                for (j in 0 until list.length()) {
                    val a = list.getJSONObject(j)
                    val digest = a.optString("digest", "")
                    assets += Asset(
                        tag = r.optString("tag_name"),
                        name = a.optString("name"),
                        url = a.optString("browser_download_url"),
                        sha256 = if (digest.startsWith("sha256:")) digest.removePrefix("sha256:").lowercase() else "",
                        size = a.optLong("size"),
                        draft = r.optBoolean("draft"),
                        prerelease = r.optBoolean("prerelease"),
                    )
                }
            }
            return pick(assets, currentVersion(ctx))
        } finally {
            conn.disconnect()
        }
    }

    fun updateFile(ctx: Context) = File(ctx.cacheDir, "update/parla-update.apk")

    /** Downloads the APK and checks its SHA-256 against GitHub's digest. Progress 0..100. */
    fun download(ctx: Context, rel: Release, onProgress: (Int) -> Unit, cancelled: () -> Boolean): File {
        val file = updateFile(ctx)
        file.parentFile?.mkdirs()
        file.delete()
        val conn = URL(rel.url).openConnection() as HttpURLConnection
        conn.connectTimeout = 30_000
        conn.readTimeout = 60_000
        val md = MessageDigest.getInstance("SHA-256")
        var done = 0L
        try {
            if (conn.responseCode != 200) throw Refused("update_server")
            // Redirects must stay on https (GitHub's release storage).
            if (conn.url.protocol != "https") throw Refused("update_bad_file")
            conn.inputStream.use { input ->
                file.outputStream().use { out ->
                    val buf = ByteArray(1 shl 16)
                    var last = -1
                    while (true) {
                        if (cancelled()) throw Engine.Cancelled()
                        val n = input.read(buf)
                        if (n < 0) break
                        done += n
                        if (done > MAX_BYTES || done > rel.size) throw Refused("update_bad_hash")
                        out.write(buf, 0, n)
                        md.update(buf, 0, n)
                        val pct = (100 * done / rel.size).toInt()
                        if (pct != last) { onProgress(pct); last = pct }
                    }
                }
            }
        } catch (e: Exception) {
            file.delete()
            throw e
        } finally {
            conn.disconnect()
        }
        val got = md.digest().joinToString("") { "%02x".format(it) }
        if (done != rel.size || got != rel.sha256) {
            file.delete()
            throw Refused("update_bad_hash")
        }
        return file
    }

    @Suppress("DEPRECATION")
    internal fun signers(info: PackageInfo?): List<String> {
        if (info == null) return emptyList()
        val sigs = if (Build.VERSION.SDK_INT >= 28 && info.signingInfo != null) {
            info.signingInfo!!.apkContentsSigners
        } else info.signatures
        return sigs.orEmpty().map { s ->
            MessageDigest.getInstance("SHA-256").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }
        }
    }

    @Suppress("DEPRECATION")
    internal val SIG_FLAGS = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES

    /** True when the installed app carries the release key (a test build cannot be updated). */
    fun installedIsRelease(ctx: Context): Boolean =
        SIGNER_SHA256 in signers(ctx.packageManager.getPackageInfo(ctx.packageName, SIG_FLAGS))

    /** null when [file] may be installed over this app, otherwise why not (an I18n key). */
    fun verify(ctx: Context, file: File): String? {
        val pm = ctx.packageManager
        val info = pm.getPackageArchiveInfo(file.path, SIG_FLAGS) ?: return "update_bad_file"
        if (info.packageName != ctx.packageName) return "update_bad_file"
        val installed = pm.getPackageInfo(ctx.packageName, 0)
        @Suppress("DEPRECATION")
        val newCode = if (Build.VERSION.SDK_INT >= 28) info.longVersionCode else info.versionCode.toLong()
        @Suppress("DEPRECATION")
        val oldCode = if (Build.VERSION.SDK_INT >= 28) installed.longVersionCode else installed.versionCode.toLong()
        if (newCode <= oldCode) return "update_not_newer"
        val s = signers(info)
        if (s.isEmpty() || s.any { it != SIGNER_SHA256 }) return "update_bad_sig"
        return null
    }

    /** An update refused by a check; [key] is the I18n text that says why. */
    class Refused(val key: String) : IOException(key)

    /** Refusals that trying again won't fix. */
    val FINAL = setOf("update_bad_file", "update_not_newer", "update_bad_sig")

    /** Hands the checked APK to Android, which asks for confirmation. */
    fun install(ctx: Context, file: File) {
        val installer = ctx.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
        params.setAppPackageName(ctx.packageName)
        if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
        val id = installer.createSession(params)
        try {
            installer.openSession(id).use { session ->
                session.openWrite("parla.apk", 0, file.length()).use { out ->
                    file.inputStream().use { it.copyTo(out) }
                    session.fsync(out)
                }
                val intent = Intent(ctx, UpdateReceiver::class.java).setPackage(ctx.packageName)
                val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                    (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
                session.commit(PendingIntent.getBroadcast(ctx, id, intent, flags).intentSender)
            }
        } catch (e: Exception) {
            runCatching { installer.abandonSession(id) }    // no half-written session left behind
            throw e
        }
    }
}

/** Android's answers about the install: shows its confirmation, or reports the result. */
class UpdateReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = if (Build.VERSION.SDK_INT >= 33)
                    intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                else intent.getParcelableExtra(Intent.EXTRA_INTENT)
                Work.installIntent = confirm
                Work.changed()                        // opens Android's window if Parlà is in front
                // otherwise (or during a meeting) a notification brings the user back to confirm
                if (!Work.confirmShown) WorkService.notifyConfirm(ctx)
            }
            PackageInstaller.STATUS_SUCCESS -> {
                WorkService.cancelConfirm(ctx)
                Updater.updateFile(ctx).delete()
            }
            PackageInstaller.STATUS_FAILURE_ABORTED -> {      // the user said no in Android's window
                Work.updateConfirm = false
                Work.installIntent = null
                WorkService.cancelConfirm(ctx)
                Work.changed()
            }
            else -> {
                Work.updateConfirm = false
                Work.installIntent = null
                WorkService.cancelConfirm(ctx)
                Work.updateError = Parla.t(ctx, "update_install_failed")
                Work.changed()
            }
        }
    }
}
