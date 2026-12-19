package ca.arturo.parla

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import java.io.File
import java.util.concurrent.atomic.AtomicLong
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Live state of the long jobs (model download, meeting), watched by the window. Main thread only. */
object Work {
    var downloading = false
    var downloadPct = 0
    /** "Scarico il modello: 8,2 MB/s · circa 2 min" while it downloads. */
    var downloadLine: String? = null
    var downloadError: String? = null

    var updateAvailable: Updater.Release? = null

    var meeting = false
    /** Meetings stopped whose last pieces are still being transcribed and saved. */
    var savingCount = 0
    val saving get() = savingCount > 0
    var meetingStart = 0L
    var meetingLevel = 0f
    val meetingMeter = Recorder.Meter()
    /** The running (or last) meeting's transcript; a new meeting gets a new one. */
    var transcript = StringBuilder()
    /** A dictation in progress that becomes the start of a meeting (set by the window). */
    var handover: Recorder? = null
    var handoverSince = 0L
    var lastNote: File? = null

    private val listeners = LinkedHashSet<() -> Unit>()
    fun listen(l: () -> Unit) { listeners.add(l) }
    fun unlisten(l: () -> Unit) { listeners.remove(l) }
    fun changed() = listeners.toList().forEach { it() }
}

/**
 * Keeps Parlà alive in the background with a notification while it downloads the model
 * or records a meeting (Android stops background apps otherwise).
 */
class WorkService : Service() {
    @Volatile private var cancelDownload = false
    private var recorder: Recorder? = null
    private var meetingLang = "it"

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_DOWNLOAD -> startDownload()
            ACTION_MEETING_START -> startMeeting()
            ACTION_MEETING_STOP -> stopMeeting()
            ACTION_CANCEL -> { cancelDownload = true }
        }
        return START_NOT_STICKY
    }

    // ------------------------------------------------------------- download --
    private fun startDownload() {
        if (Work.downloading) return
        goForeground(ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC, Parla.t(this, "downloading", "pct" to 0), 0)
        Work.downloading = true
        Work.downloadPct = 0
        Work.downloadLine = null
        Work.downloadError = null
        Work.changed()
        cancelDownload = false
        Thread({
            val err = runCatching {
                Engine.download(this, { p ->
                    Parla.main.post {
                        Work.downloadPct = p.pct
                        Work.downloadLine = progressLine(this, p)
                        Work.changed()
                        notifyProgress("${Work.downloadLine} · ${p.pct}%", p.pct)
                    }
                }, { cancelDownload })
            }.exceptionOrNull()
            Parla.main.post {
                Work.downloading = false
                Work.downloadLine = null
                Work.downloadError = when (err) {
                    null, is Engine.Cancelled -> null
                    is Engine.NoSpace -> Parla.t(this, "download_space")
                    is Engine.Damaged -> Parla.t(this, "download_damaged")
                    // no network, DNS, a captive portal or a filtering proxy: say it in plain words
                    is java.net.UnknownHostException, is java.net.ConnectException, is java.net.SocketTimeoutException,
                    is javax.net.ssl.SSLException -> Parla.t(this, "download_net")
                    else -> err.message ?: err.toString()
                }
                Work.changed()
                if (err == null) Parla.preload(this)
                done()
            }
        }, "parla-download").start()
    }

    // -------------------------------------------------------------- meeting --
    private fun startMeeting() {
        val handed = Work.handover.also { Work.handover = null }
        if (Work.meeting) {
            // a meeting is already on: the handed dictation's audio joins it at the end
            handed?.let { r ->
                val tr = Work.transcript
                val audio = r.stop()
                // it ends now: it started its own length earlier
                val end = (System.currentTimeMillis() - Work.meetingStart) * Engine.RATE / 1000
                transcribePieces(audio, maxOf(0L, end - audio.size), tr, Work.meetingStart, meetingLang)
            }
            return
        }
        if (handed == null && (!Parla.hasMic(this) || !Engine.isInstalled(this))) {
            // started with startForegroundService: go foreground once before stopping
            // (dataSync, as the microphone type needs the permission we may not have)
            if (!Work.downloading) {
                goForeground(ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC, Parla.t(this, "meeting"), -1)
                done()
            }
            return
        }
        goForeground(ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE, Parla.t(this, "meeting"), -1)
        val lang = Parla.lang(this)                  // each meeting keeps its own language
        // each meeting has its own transcript: a new one can start while the last is still saved
        val tr = StringBuilder()
        val start = if (handed != null && Work.handoverSince > 0) Work.handoverSince else System.currentTimeMillis()
        // where each piece starts, in samples since the start (for the [mm:ss] marks)
        val clock = AtomicLong(0)
        val level = { lvl: Float, peak: Float -> Parla.main.post { Work.meetingLevel = lvl; Work.meetingMeter.add(lvl, peak) }; Unit }
        val onPiece = { chunk: FloatArray -> transcribeChunk(chunk, secondsAt(clock.getAndAdd(chunk.size.toLong())), tr, start, lang) }
        val rec: Recorder
        if (handed != null) {
            // the dictation goes on as a meeting: what it already heard comes first
            rec = handed
            val before = rec.toChunks(MEET_PIECES, onPiece, level)
            clock.addAndGet(before.size.toLong())    // the live pieces come after it (first one needs >= 4 s)
            transcribePieces(before, 0, tr, start, lang)
        } else {
            rec = Recorder(onLevel = level, pieces = MEET_PIECES, onChunk = onPiece)
            try {
                rec.start()
            } catch (e: Exception) {
                done(); return
            }
        }
        recorder = rec
        meetingLang = lang
        Work.meetingMeter.reset()
        Work.meeting = true
        Work.meetingStart = start
        Work.transcript = tr
        Work.lastNote = null
        Work.changed()
        Parla.preload(this)
    }

    /** Audio recorded earlier, cut at pauses into meeting-sized pieces. */
    private fun transcribePieces(audio: FloatArray, from: Long, tr: StringBuilder, start: Long, lang: String) {
        val seg = Segmenter(MEET_PIECES.first, MEET_PIECES.second)
        var pos = from
        val each = { p: FloatArray -> transcribeChunk(p, secondsAt(pos), tr, start, lang); pos += p.size }
        var i = 0
        val block = Engine.RATE / 20
        while (i < audio.size) {
            val end = minOf(audio.size, i + block)
            seg.add(audio.copyOfRange(i, end)).forEach(each)
            i = end
        }
        seg.flush()?.let(each)
    }

    private fun secondsAt(sample: Long) = (sample / Engine.RATE).toInt()

    private var lastInterimSave = 0L                 // main thread

    private fun transcribeChunk(chunk: FloatArray, at: Int, tr: StringBuilder, start: Long, lang: String) {
        Parla.worker.execute {
            if (Recorder.isSilence(chunk)) return@execute
            val text = runCatching { Parla.finish(this, Engine.transcribe(this, chunk), lang) }.getOrDefault("")
            if (text.isBlank()) return@execute
            Parla.main.post {
                tr.append("[%02d:%02d] ".format(at / 60, at % 60)).append(text).append("\n\n")
                Work.changed()
                // Saved as it goes (as on the desktop): if Android closes Parlà in the middle of a
                // long meeting, what was already transcribed stays in the notes.
                val now = System.currentTimeMillis()
                // at most every 30 s (text comes every few seconds; the end of the meeting saves it all)
                if (Work.meeting && Work.transcript === tr && now - lastInterimSave >= 30_000) {
                    lastInterimSave = now
                    val snapshot = tr.toString()
                    // off the main thread; the single worker keeps the final save after this one
                    Parla.worker.execute { runCatching { saveNote(start, now, snapshot, lang) } }
                }
            }
        }
    }

    private fun stopMeeting() {
        val rec = recorder ?: run { done(); return }
        recorder = null
        rec.stop()                                   // hands over the last piece
        val start = Work.meetingStart
        val end = System.currentTimeMillis()
        val tr = Work.transcript
        val lang = meetingLang
        Work.meeting = false
        Work.savingCount++
        Work.changed()
        notifyProgress(Parla.t(this, "transcribing"), -1)
        Parla.worker.execute {                       // runs after every piece is transcribed
            Parla.main.post {
                val note = saveNote(start, end, tr.toString(), lang)
                // a newer meeting may have started meanwhile: its notes are the ones to show
                if (Work.transcript === tr) Work.lastNote = note
                Work.savingCount--
                Work.changed()
                done()
            }
        }
    }

    private fun saveNote(start: Long, end: Long, transcript: String, lang: String): File {
        val ui = lang
        val stamp = SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.ROOT).format(Date(start))
        val file = File(Parla.notesDir(this), "${I18n.t("meeting", ui)}_$stamp.md")
        val minutes = ((end - start) / 60000).toInt()
        val secs = (((end - start) / 1000) % 60).toInt()
        val langName = I18n.LANGUAGES.firstOrNull { it.first == lang }?.second ?: lang
        val text = buildString {
            append("# ").append(I18n.t("notes_title", ui)).append("\n\n")
            append("- **").append(I18n.t("date", ui)).append(":** ")
                .append(SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.ROOT).format(Date(start))).append("\n")
            append("- **").append(I18n.t("duration", ui)).append(":** ").append("%d:%02d".format(minutes, secs)).append("\n")
            append("- **").append(I18n.t("language", ui)).append(":** ").append(langName).append("\n\n")
            // Summary first, as on the desktop: the transcript lines without their [mm:ss] marks.
            val pieces = transcript.lines().map { it.replace(Regex("^\\[\\d+:\\d+\\] "), "") }.filter { it.isNotBlank() }
            val sum = Summary.extractive(pieces, lang)
            fun section(key: String, items: List<String>) {
                append("## ").append(I18n.t(key, ui)).append("\n\n")
                if (items.isEmpty()) append("_").append(I18n.t("none", ui)).append("_\n\n")
                else { items.forEach { append("- ").append(it).append("\n") }; append("\n") }
            }
            section("summary", sum.summary)
            append(I18n.t("auto_summary_note", ui)).append("\n\n")
            section("decisions", sum.decisions)
            section("actions", sum.actions)
            append("## ").append(I18n.t("transcript", ui).lowercase().replaceFirstChar { it.uppercase() }).append("\n\n")
            append(transcript.ifBlank { "—\n" })
        }
        // Written to a side file and then renamed: a note is never left half written.
        val tmp = File(file.path + ".tmp")
        tmp.writeText(text)
        if (!tmp.renameTo(file)) { file.writeText(text); tmp.delete() }
        return file
    }

    // ---------------------------------------------------------- notification --
    private fun goForeground(type: Int, text: String, pct: Int) {
        val n = notification(text, pct)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) startForeground(NOTE_ID, n, type)
        else startForeground(NOTE_ID, n)
    }

    private fun notifyProgress(text: String, pct: Int) {
        getSystemService(NotificationManager::class.java).notify(NOTE_ID, notification(text, pct))
    }

    private fun notification(text: String, pct: Int): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, APP_NAME, NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_parla)
            .setContentTitle(APP_NAME)
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .apply { if (pct >= 0) setProgress(100, pct, false) }
            .build()
    }

    /** One job ended: stop only when no other job still needs the service in the foreground. */
    private fun done() {
        when {
            Work.meeting -> goForeground(ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE, Parla.t(this, "meeting"), -1)
            Work.saving -> notifyProgress(Parla.t(this, "transcribing"), -1)   // still foreground, until saved
            Work.downloading -> goForeground(ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC,
                Parla.t(this, "downloading", "pct" to Work.downloadPct), Work.downloadPct)
            else -> { stopForeground(STOP_FOREGROUND_REMOVE); stopSelf() }
        }
    }

    companion object {
        const val ACTION_DOWNLOAD = "ca.arturo.parla.DOWNLOAD"
        const val ACTION_CANCEL = "ca.arturo.parla.CANCEL"
        const val ACTION_MEETING_START = "ca.arturo.parla.MEETING_START"
        const val ACTION_MEETING_STOP = "ca.arturo.parla.MEETING_STOP"
        /** Meeting text every 4-12 s, cut at pauses (it was a block every 30 s). */
        val MEET_PIECES = 4.0 to 12.0
        private const val CHANNEL = "work"
        private const val NOTE_ID = 7

        /** The words under the orange ring: speed and time left, or "preparing" at the end. */
        fun progressLine(ctx: Context, p: Engine.Progress): String {
            val eta = when {
                p.eta < 0 -> ""
                p.eta < 60 -> " · " + Parla.t(ctx, "eta_short")
                else -> " · " + Parla.t(ctx, "eta_min", "n" to (p.eta + 59) / 60)
            }
            return when {
                p.downloaded -> Parla.t(ctx, "unpacking") + eta
                p.speed > 0 -> Parla.t(ctx, "downloading_speed",
                    "speed" to String.format(Locale(Parla.ui(ctx)), "%.1f", p.speed / 1_000_000.0)) + eta
                else -> Parla.t(ctx, "downloading_plain")
            }
        }

        fun send(ctx: Context, action: String) {
            val i = Intent(ctx, WorkService::class.java).setAction(action)
            if (action == ACTION_DOWNLOAD || action == ACTION_MEETING_START) ctx.startForegroundService(i)
            else ctx.startService(i)
        }
    }
}
