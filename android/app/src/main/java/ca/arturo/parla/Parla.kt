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

/** The name people see (launcher, keyboard, notifications). The package stays ca.arturo.parla, so updates keep working. */
const val APP_NAME = "Parlà Reload"

/** What the app, the keyboard and the meeting recorder share. */
object Parla {
    /** Model loading and transcriptions, one at a time. */
    val worker: ExecutorService = Executors.newSingleThreadExecutor { r -> Thread(r, "parla-engine") }
    val main = Handler(Looper.getMainLooper())

    private fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences("parla", Context.MODE_PRIVATE)

    /** Dictation language: "it", "fr" or "qc" (cleanup rules; Parakeet hears the language by itself).
     *  English was offered before: a saved "en" falls back to the phone's language. */
    fun lang(ctx: Context): String = prefs(ctx).getString("lang", null)?.takeIf { it in CODES } ?: defaultLang()
    fun setLang(ctx: Context, code: String) = prefs(ctx).edit().putString("lang", code).apply()

    /** Language of the app's words: "it" or "fr". */
    fun ui(ctx: Context): String = prefs(ctx).getString("ui", null)?.takeIf { it == "it" || it == "fr" }
        ?: defaultLang().let { if (it == "qc") "fr" else it }

    private val CODES = setOf("it", "fr", "qc")
    fun setUi(ctx: Context, code: String) = prefs(ctx).edit().putString("ui", code).apply()

    /** Look for a new version on GitHub once a month (on by default). */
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
            l.language == "fr" -> "fr"
            else -> "it"                             // also on phones set to English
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
        /** [tag] is what was given to [start] for this recording (the keyboard's target field). */
        fun onText(text: String, tag: Any?)
        /** While talking: what was understood so far (replaced by [onText] at the end). */
        fun onPartial(text: String, tag: Any?) {}
        fun onMessage(message: String)
        /** False for a password or private field: the text is not kept as "last text". */
        fun keepsHistory(tag: Any?): Boolean = true
    }

    var state = State.IDLE
        private set
    private var recorder: Recorder? = null
    private val meter = Recorder.Meter()
    var startedAt = 0L
        private set
    private var tag: Any? = null
    private var live: Live? = null
    /** Recordings stopped and not transcribed yet: a new one can start meanwhile. */
    var pending = 0
        private set

    /** Starts or stops; a new recording can start while the previous one is still being transcribed. */
    fun toggle(tag: Any? = null) = if (recorder != null) stop() else start(tag)

    fun start(tag: Any? = null) {
        if (recorder != null) return
        if (!Parla.hasMic(ctx)) { listener.onMessage(Parla.t(ctx, "no_mic")); return }
        if (!Engine.isInstalled(ctx)) { listener.onMessage(Parla.t(ctx, "model_missing")); return }
        meter.reset()
        val lv = Live(tag, Parla.lang(ctx))
        val rec = Recorder(onLevel = { lvl, peak ->
            Parla.main.post { meter.add(lvl, peak); listener.onLevel(lvl, meter.mood) }
        }, pieces = LIVE_PIECES, keep = true, onChunk = { piece -> transcribePiece(lv, piece) })
        try {
            rec.start()
        } catch (e: Exception) {
            listener.onMessage(Parla.t(ctx, "mic_busy"))
            return
        }
        recorder = rec
        live = lv
        this.tag = tag
        startedAt = System.currentTimeMillis()
        Parla.preload(ctx)
        set(State.LISTENING)
    }

    /**
     * One recording, transcribed piece by piece while you talk (pieces end at pauses, 2-10 s):
     * the text so far goes to [Listener.onPartial]. It is only a preview: on Stop the whole
     * recording is transcribed again, so no word is lost where two pieces meet (as on the desktop).
     * Only the worker thread touches [raw].
     */
    private class Live(val tag: Any?, val lang: String) {
        val raw = ArrayList<String>()
        @Volatile var closed = false             // stopped, cancelled or handed over: no more preview
    }

    private fun transcribePiece(lv: Live, piece: FloatArray) {
        Parla.worker.execute {
            if (lv.closed || Recorder.isSilence(piece)) return@execute
            val heard = runCatching { Engine.transcribe(ctx, piece).trim() }.getOrDefault("")
            if (heard.isEmpty() || lv.closed) return@execute
            lv.raw += heard
            val sofar = runCatching { Parla.finish(ctx, lv.raw.joinToString(" "), lv.lang) }.getOrDefault("")
            if (sofar.isNotBlank()) Parla.main.post { if (!lv.closed) listener.onPartial(sofar, lv.tag) }
        }
    }

    fun stop() {
        val rec = recorder ?: return
        val lv = live ?: return
        recorder = null
        live = null
        lv.closed = true                         // pieces still waiting are skipped: the full text comes now
        val samples = rec.stop()
        val tag = this.tag
        pending++
        set(current())
        val lang = lv.lang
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
            Parla.main.post {                    // results come in the order of the recordings
                pending--
                set(current())
                result.onSuccess { text ->
                    if (listener.keepsHistory(tag)) Parla.setLastText(ctx, text)
                    listener.onText(text, tag)
                }.onFailure { listener.onMessage(it.message ?: "") }
            }
        }
    }

    /** Gives the running recording away (to become a meeting), without transcribing it. */
    fun handOver(): Recorder? {
        val rec = recorder ?: return null
        recorder = null
        live?.closed = true                      // the meeting transcribes it all again
        live = null
        set(current())
        return rec
    }

    /** Stops without transcribing (keyboard closed, app left). */
    fun cancel() {
        live?.closed = true
        live = null
        recorder?.stop()
        recorder = null
        if (state == State.LISTENING) set(current())
    }

    private fun current() = when {
        recorder != null -> State.LISTENING
        pending > 0 -> State.TRANSCRIBING
        else -> State.IDLE
    }

    private fun set(s: State) {
        state = s
        listener.onState(s)
    }

    companion object {
        /** Live text: a piece every 2-10 s, cut at pauses. */
        val LIVE_PIECES = 2.0 to 10.0
    }
}
