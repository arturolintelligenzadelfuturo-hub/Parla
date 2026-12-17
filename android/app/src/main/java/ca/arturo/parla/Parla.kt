package ca.arturo.parla

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import java.io.File
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/** What the app, the keyboard and the meeting recorder share. */
object Parla {
    /** Model loading and transcriptions, one at a time. */
    val worker: ExecutorService = Executors.newSingleThreadExecutor { r -> Thread(r, "parla-engine") }
    val main = Handler(Looper.getMainLooper())

    private fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences("parla", Context.MODE_PRIVATE)

    /** Dictation language: "it", "fr", "qc" or "en" (cleanup rules; Parakeet hears the language by itself). */
    fun lang(ctx: Context): String = prefs(ctx).getString("lang", null) ?: defaultLang()
    fun setLang(ctx: Context, code: String) = prefs(ctx).edit().putString("lang", code).apply()

    /** Language of the app's words: "it", "fr" or "en". */
    fun ui(ctx: Context): String = prefs(ctx).getString("ui", null) ?: defaultLang().let { if (it == "qc") "fr" else it }
    fun setUi(ctx: Context, code: String) = prefs(ctx).edit().putString("ui", code).apply()

    /** Look for a new version on GitHub once a day (on by default). */
    fun autoUpdate(ctx: Context): Boolean = prefs(ctx).getBoolean("auto_update", true)
    fun setAutoUpdate(ctx: Context, on: Boolean) = prefs(ctx).edit().putBoolean("auto_update", on).apply()
    fun lastUpdateCheck(ctx: Context): Long = prefs(ctx).getLong("update_checked", 0)
    fun setLastUpdateCheck(ctx: Context, t: Long) = prefs(ctx).edit().putLong("update_checked", t).apply()

    fun lastText(ctx: Context): String = prefs(ctx).getString("last_text", "") ?: ""
    fun setLastText(ctx: Context, text: String) = prefs(ctx).edit().putString("last_text", text).apply()

    private fun defaultLang(): String {
        val l = Locale.getDefault()
        return when {
            l.language == "fr" && l.country == "CA" -> "qc"
            l.language in setOf("it", "fr", "en") -> l.language
            else -> "it"
        }
    }

    fun t(ctx: Context, id: String, vararg args: Pair<String, Any>) = I18n.t(id, ui(ctx), *args)

    fun vocab(ctx: Context) = Vocab(File(ctx.filesDir, Vocab.FILE_NAME))
    fun notesDir(ctx: Context) = File(ctx.filesDir, "notes").apply { mkdirs() }

    fun hasMic(ctx: Context) =
        ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    /** Cleanup rules, then the personal fixes: the desktop's order (daemon.py). */
    fun finish(ctx: Context, raw: String, lang: String = lang(ctx)): String =
        vocab(ctx).apply(Cleanup.clean(raw, lang))

    /** Loads the model in the background so the first dictation is quick. */
    fun preload(ctx: Context, done: (Throwable?) -> Unit = {}) {
        val app = ctx.applicationContext
        if (!Engine.isInstalled(app) || Engine.isLoaded) { main.post { done(null) }; return }
        worker.execute {
            val err = runCatching { Engine.load(app) }.exceptionOrNull()
            main.post { done(err) }
        }
    }
}

/**
 * One dictation: tap to listen, tap again to transcribe. Used by the app and by the keyboard.
 * Callbacks arrive on the main thread.
 */
class Dictation(private val ctx: Context, private val listener: Listener) {
    enum class State { IDLE, LISTENING, TRANSCRIBING }

    interface Listener {
        fun onState(state: State)
        fun onLevel(level: Float, mood: Recorder.Meter.Mood) {}
        fun onText(text: String)
        fun onMessage(message: String)
        /** False for a password or private field: the text is not kept as "last text". */
        fun keepsHistory(): Boolean = true
    }

    var state = State.IDLE
        private set
    private var recorder: Recorder? = null
    private val meter = Recorder.Meter()
    var startedAt = 0L
        private set

    fun toggle() = when (state) {
        State.IDLE -> start()
        State.LISTENING -> stop()
        State.TRANSCRIBING -> Unit
    }

    fun start() {
        if (!Parla.hasMic(ctx)) { listener.onMessage(Parla.t(ctx, "no_mic")); return }
        if (!Engine.isInstalled(ctx)) { listener.onMessage(Parla.t(ctx, "model_missing")); return }
        meter.reset()
        val rec = Recorder(onLevel = { lvl, peak ->
            Parla.main.post { meter.add(lvl, peak); listener.onLevel(lvl, meter.mood) }
        })
        try {
            rec.start()
        } catch (e: Exception) {
            listener.onMessage(Parla.t(ctx, "mic_busy"))
            return
        }
        recorder = rec
        startedAt = System.currentTimeMillis()
        Parla.preload(ctx)
        set(State.LISTENING)
    }

    fun stop() {
        val rec = recorder ?: return
        recorder = null
        val samples = rec.stop()
        set(State.TRANSCRIBING)
        val lang = Parla.lang(ctx)
        Parla.worker.execute {
            val result = runCatching {
                when {
                    samples.size < Engine.RATE * 0.4 -> Result.failure<String>(Exception(Parla.t(ctx, "too_short")))
                    Recorder.isSilence(samples) -> Result.failure(Exception(Parla.t(ctx, "nothing_heard")))
                    else -> {
                        val text = Parla.finish(ctx, Engine.transcribe(ctx, samples), lang)
                        if (text.isBlank()) Result.failure(Exception(Parla.t(ctx, "nothing_heard"))) else Result.success(text)
                    }
                }
            }.getOrElse { Result.failure(Exception(Parla.t(ctx, "engine_error", "err" to (it.message ?: it.toString())))) }
            Parla.main.post {
                set(State.IDLE)
                result.onSuccess { text ->
                    if (listener.keepsHistory()) Parla.setLastText(ctx, text)
                    listener.onText(text)
                }.onFailure { listener.onMessage(it.message ?: "") }
            }
        }
    }

    /** Stops without transcribing (keyboard closed, app left). */
    fun cancel() {
        recorder?.stop()
        recorder = null
        if (state == State.LISTENING) set(State.IDLE)
    }

    private fun set(s: State) {
        state = s
        listener.onState(s)
    }
}
