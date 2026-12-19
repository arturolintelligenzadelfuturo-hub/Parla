package ca.arturo.parla

import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.os.Build
import org.json.JSONArray
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Updates from the GitHub releases of Parlà.
 *
 * Once a day (and from the ⋯ menu) the app asks GitHub for the newest release that carries
 * an APK named parla-android_<version>.apk. "Scarica" opens that file (only a file of this
 * repository's releases) in the browser; Android installs it after your tap, and only if it
 * is signed with the same key as the installed Parlà. Parlà itself has no permission to
 * install apps. The only data sent is the request for the release list (no voice, no text).
 */
object Updater {
    const val REPO = "arturolintelligenzadelfuturo-hub/Parla"
    /** SHA-256 of the Parlà release signing certificate. */
    const val SIGNER_SHA256 = "3eb35f9b82ecb739138ba82b0de446a2311327cedc5f94137c002e55c56d0edd"
    private const val API = "https://api.github.com/repos/$REPO/releases?per_page=10"
    private const val DOWNLOAD_PREFIX = "https://github.com/$REPO/releases/download/"
    private const val MAX_BYTES = 200L * 1024 * 1024
    private val ASSET = Regex("^parla-android_([0-9][0-9A-Za-z.\\-]*)\\.apk$")
    /** How often the automatic check runs: once a month (Giorgio's choice); ⋯ > Check for updates any time. */
    const val DAY_MS = 24L * 3600 * 1000
    const val CHECK_EVERY_MS = 30L * 24 * 3600 * 1000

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
}
