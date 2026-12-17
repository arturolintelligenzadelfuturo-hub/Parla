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
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Live state of the long jobs (model download, meeting), watched by the window. Main thread only. */
object Work {
    var downloading = false
    var downloadPct = 0
    var downloadError: String? = null

    var meeting = false
    var meetingStart = 0L
    var meetingLevel = 0f
    val meetingMeter = Recorder.Meter()
    val transcript = StringBuilder()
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
    private var chunkIndex = 0
    private var lang = "it"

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
        Work.downloadError = null
        Work.changed()
        cancelDownload = false
        Thread({
            val err = runCatching {
                Engine.download(this, { pct ->
                    Parla.main.post {
                        Work.downloadPct = pct
                        Work.changed()
                        notifyProgress(if (pct > 90) Parla.t(this, "unpacking") else Parla.t(this, "downloading", "pct" to pct), pct)
                    }
                }, { cancelDownload })
            }.exceptionOrNull()
            Parla.main.post {
                Work.downloading = false
                Work.downloadError = when (err) {
                    null, is Engine.Cancelled -> null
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
        if (Work.meeting) return
        if (!Parla.hasMic(this) || !Engine.isInstalled(this)) { stopSelf(); return }
        goForeground(ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE, Parla.t(this, "meeting"), -1)
        lang = Parla.lang(this)
        chunkIndex = 0
        val rec = Recorder(
            onLevel = { lvl, peak -> Parla.main.post { Work.meetingLevel = lvl; Work.meetingMeter.add(lvl, peak) } },
            chunkSeconds = CHUNK_SECONDS,
            onChunk = { chunk -> transcribeChunk(chunk, chunkIndex++) },
        )
        try {
            rec.start()
        } catch (e: Exception) {
            done(); return
        }
        recorder = rec
        Work.meetingMeter.reset()
        Work.meeting = true
        Work.meetingStart = System.currentTimeMillis()
        Work.transcript.setLength(0)
        Work.lastNote = null
        Work.changed()
        Parla.preload(this)
    }

    private fun transcribeChunk(chunk: FloatArray, index: Int) {
        Parla.worker.execute {
            if (Recorder.isSilence(chunk)) return@execute
            val text = runCatching { Parla.finish(this, Engine.transcribe(this, chunk), lang) }.getOrDefault("")
            if (text.isBlank()) return@execute
            val at = index * CHUNK_SECONDS
            Parla.main.post {
                Work.transcript.append("[%02d:%02d] ".format(at / 60, at % 60)).append(text).append("\n\n")
                Work.changed()
                // Saved as it goes (as on the desktop): if Android closes Parlà in the middle of a
                // long meeting, what was already transcribed stays in the notes.
                if (Work.meeting) {
                    val start = Work.meetingStart
                    val now = System.currentTimeMillis()
                    val snapshot = Work.transcript.toString()
                    // off the main thread; the single worker keeps the final save after this one
                    Parla.worker.execute { runCatching { saveNote(start, now, snapshot) } }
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
        Work.meeting = false
        Work.changed()
        notifyProgress(Parla.t(this, "transcribing"), -1)
        Parla.worker.execute {                       // runs after every piece is transcribed
            Parla.main.post {
                Work.lastNote = saveNote(start, end, Work.transcript.toString())
                Work.changed()
                done()
            }
        }
    }

    private fun saveNote(start: Long, end: Long, transcript: String): File {
        val ui = lang
        val stamp = SimpleDateFormat("yyyy-MM-dd_HH-mm", Locale.ROOT).format(Date(start))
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
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Parlà", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_parla)
            .setContentTitle("Parlà")
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .apply { if (pct >= 0) setProgress(100, pct, false) }
            .build()
    }

    private fun done() {
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    companion object {
        const val ACTION_DOWNLOAD = "ca.arturo.parla.DOWNLOAD"
        const val ACTION_CANCEL = "ca.arturo.parla.CANCEL"
        const val ACTION_MEETING_START = "ca.arturo.parla.MEETING_START"
        const val ACTION_MEETING_STOP = "ca.arturo.parla.MEETING_STOP"
        const val CHUNK_SECONDS = 30
        private const val CHANNEL = "work"
        private const val NOTE_ID = 7

        fun send(ctx: Context, action: String) {
            val i = Intent(ctx, WorkService::class.java).setAction(action)
            if (action == ACTION_DOWNLOAD || action == ACTION_MEETING_START) ctx.startForegroundService(i)
            else ctx.startService(i)
        }
    }
}
