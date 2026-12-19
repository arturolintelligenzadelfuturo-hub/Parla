package ca.arturo.parla

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.ScrollView
import android.widget.TextView
import java.io.File

/** The Parlà window: night blue, raised rounded surfaces, the logo as the big button. */
class MainActivity : Activity(), Dictation.Listener {
    private lateinit var dictation: Dictation
    private var meetingMode = false

    private lateinit var langButton: TextView
    private lateinit var tabDictation: TextView
    private lateinit var tabMeeting: TextView
    private lateinit var logo: WaveLogoView
    private lateinit var status: TextView
    private lateinit var hint: TextView
    private lateinit var downloadCard: LinearLayout
    private lateinit var updateCard: LinearLayout
    private lateinit var updateText: TextView
    private lateinit var updateButton: TextView
    private lateinit var downloadText: TextView
    private lateinit var downloadButton: TextView
    private lateinit var progress: ProgressRing
    private lateinit var keyboardCard: LinearLayout
    private lateinit var keyboardText: TextView
    private lateinit var keyboardButton: TextView
    private lateinit var boxLabel: TextView
    private lateinit var box: EditText
    private lateinit var copyBtn: TextView
    private lateinit var shareBtn: TextView
    private lateinit var notesBtn: TextView
    private lateinit var meetingNote: TextView
    private val workListener: () -> Unit = { refresh() }
    private var meetingTicker: Runnable? = null
    private var flash: String? = null
    private var shownNote: File? = null

    private fun dp(v: Float) = Ui.dp(this, v)
    private fun t(id: String, vararg a: Pair<String, Any>) = Parla.t(this, id, *a)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        dictation = Dictation(this, this)
        meetingMode = Work.meeting
        @Suppress("DEPRECATION")
        window.statusBarColor = Ui.BG
        @Suppress("DEPRECATION")
        window.navigationBarColor = Ui.BG
        setContentView(build())
        relabel()
        Parla.preload(this)
    }

    // ------------------------------------------------------------------ layout --
    private fun build(): View {
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22f), dp(18f), dp(22f), dp(24f))
        }
        // Title row
        val head = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        head.addView(Ui.text(this, "Parlà", 34f, bold = true).apply { contentDescription = APP_NAME })   // + the RELOAD stamp
        val stamp = ReloadStamp(this)
        head.addView(stamp, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(6f); topMargin = dp(4f) })
        // very narrow screens or big system fonts: the stamp gives way to the buttons
        head.addOnLayoutChangeListener { v, _, _, _, _, _, _, _, _ ->
            val need = (0 until (v as LinearLayout).childCount).map { v.getChildAt(it) }
                .filter { it !== stamp && it.visibility == View.VISIBLE && (it.layoutParams as LinearLayout.LayoutParams).weight == 0f }
                .sumOf { it.measuredWidth + (it.layoutParams as LinearLayout.LayoutParams).let { lp -> lp.leftMargin + lp.rightMargin } } +
                stamp.measuredWidth + dp(6f)
            val show = need <= v.width
            if ((stamp.visibility == View.VISIBLE) != show) v.post { stamp.visibility = if (show) View.VISIBLE else View.GONE }
        }
        head.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        val langBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        langButton = Ui.buttonText(this, "") { showLanguageMenu() }.apply {
            setPadding(dp(13f), dp(10f), dp(13f), dp(12f))
        }
        langBox.addView(langButton)
        head.addView(langBox)
        val more = Ui.buttonText(this, "⋯") { showMenu(moreButton!!) }.apply {
            setPadding(dp(14f), dp(8f), dp(14f), dp(12f))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 20f)
        }
        moreButton = more
        head.addView(more, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(10f); bottomMargin = dp(8f) })
        col.addView(head)

        // Dettatura | Riunione
        val tabs = LinearLayout(this).apply {
            background = Ui.raised(this@MainActivity, 18f, sunk = true)
            setPadding(dp(5f), dp(6f), dp(5f), dp(5f))
        }
        tabDictation = tab { choose(false) }
        tabMeeting = tab { choose(true) }
        tabs.addView(tabDictation, LinearLayout.LayoutParams(0, -2, 1f))
        tabs.addView(tabMeeting, LinearLayout.LayoutParams(0, -2, 1f).apply { leftMargin = dp(6f) })
        col.addView(tabs, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(18f) })

        // The logo button
        logo = WaveLogoView(this).apply { setOnClickListener { pressLogo() } }
        val logoSize = (resources.displayMetrics.widthPixels * 0.52f).toInt().coerceAtMost(dp(260f))
        // as wide as the window (past the page margins), so the wave can spread edge to edge;
        // the logo stays a square in the middle and only it answers to taps
        col.addView(logo, LinearLayout.LayoutParams(-1, logoSize).apply {
            topMargin = dp(22f); leftMargin = -dp(22f); rightMargin = -dp(22f)
        })
        status = Ui.text(this, "", 22f, bold = true).apply { gravity = Gravity.CENTER }
        col.addView(status, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12f) })
        hint = Ui.text(this, "", 14f, Ui.MUTED).apply { gravity = Gravity.CENTER }
        col.addView(hint, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(4f) })
        meetingNote = Ui.text(this, "", 12.5f, Ui.WEAK).apply { gravity = Gravity.CENTER }
        col.addView(meetingNote, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(6f) })

        // Model download card
        downloadCard = card()
        downloadText = Ui.text(this, "", 14.5f)
        downloadCard.addView(downloadText)
        progress = ProgressRing(this)
        downloadCard.addView(progress, LinearLayout.LayoutParams(dp(130f), dp(130f)).apply {
            gravity = Gravity.CENTER_HORIZONTAL; topMargin = dp(14f)
        })
        downloadButton = Ui.buttonText(this, "", accent = true) { startDownload() }
        downloadCard.addView(downloadButton, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12f) })
        col.addView(downloadCard, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(18f) })

        // Update card: a new version on GitHub
        updateCard = card()
        updateText = Ui.text(this, "", 14.5f)
        updateCard.addView(updateText)
        updateButton = Ui.buttonText(this, "", accent = true) { startUpdate() }
        updateCard.addView(updateButton, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12f) })
        col.addView(updateCard, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(18f) })

        // Last text
        boxLabel = Ui.text(this, "", 12f, Ui.MUTED, bold = true).apply { letterSpacing = 0.08f }
        col.addView(boxLabel, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(22f) })
        box = EditText(this).apply {
            background = Ui.raised(this@MainActivity, 18f, sunk = true)
            setTextColor(Ui.INK)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
            gravity = Gravity.TOP or Gravity.START
            minHeight = dp(150f)
            setPadding(dp(16f), dp(14f), dp(16f), dp(14f))
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            highlightColor = 0x6640d2e3
        }
        col.addView(box, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(8f) })

        // Buttons, two by two
        val row1 = LinearLayout(this)
        copyBtn = Ui.buttonText(this, "") { copyBox() }
        // Share in front (Giorgio's choice); the vocabulary moved to the ⋯ menu
        shareBtn = Ui.buttonText(this, "", accent = true) { shareCurrent() }
        row1.addView(copyBtn, LinearLayout.LayoutParams(0, -2, 1f))
        row1.addView(shareBtn, LinearLayout.LayoutParams(0, -2, 1f).apply { leftMargin = dp(12f) })
        col.addView(row1, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14f) })
        val row2 = LinearLayout(this)
        notesBtn = Ui.buttonText(this, "") { showNotes() }
        row2.addView(notesBtn, LinearLayout.LayoutParams(0, -2, 1f))
        col.addView(row2, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12f) })

        // Keyboard card
        keyboardCard = card()
        keyboardText = Ui.text(this, "", 14f, Ui.MUTED)
        keyboardCard.addView(keyboardText)
        keyboardButton = Ui.buttonText(this, "") {
            startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
        }
        keyboardCard.addView(keyboardButton, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12f) })
        col.addView(keyboardCard, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(20f) })

        // Footer
        val foot = LinearLayout(this).apply { gravity = Gravity.CENTER }
        foot.addView(ImageView(this).apply { setImageResource(R.drawable.badge_arturo) }, LinearLayout.LayoutParams(dp(30f), dp(30f)))
        foot.addView(Ui.text(this, "Powered by ARTURO Project Studio", 12.5f, Ui.GOLD, bold = true),
            LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(10f) })
        col.addView(foot, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(26f) })

        val scroll = ScrollView(this).apply {
            isFillViewport = true
            addView(col)
        }
        val root = FrameLayout(this).apply { background = Ui.night(); addView(scroll) }
        root.setOnApplyWindowInsetsListener { v, insets ->
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                val b = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                v.setPadding(b.left, b.top, b.right, b.bottom)
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop,
                    insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            }
            insets
        }
        return root
    }

    private var moreButton: TextView? = null

    private fun tab(onClick: () -> Unit) = Ui.text(this, "", 15.5f, bold = true).apply {
        gravity = Gravity.CENTER
        setPadding(0, dp(11f), 0, dp(13f))
        isClickable = true
        setOnClickListener { onClick() }
    }

    private fun card() = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        background = Ui.raised(this@MainActivity, 20f)
        setPadding(dp(18f), dp(16f), dp(18f), dp(18f))
    }

    // -------------------------------------------------------------- behaviour --
    override fun onResume() {
        super.onResume()
        Work.listen(workListener)
        meetingMode = meetingMode || Work.meeting
        if (box.text.isEmpty() && !meetingMode) box.setText(Parla.lastText(this))
        refresh()
        // Monthly check. A found version lives only in memory, so after Android closed Parlà
        // the next start asks again (the check time is saved only when nothing new was found).
        if (Parla.autoUpdate(this) && Work.updateAvailable == null &&
            (System.currentTimeMillis() - Parla.lastUpdateCheck(this)).let { it < 0 || it > Updater.CHECK_EVERY_MS }) {   // < 0: clock was wrong
            checkUpdates(quiet = true)
        }
    }

    // ----------------------------------------------------------------- updates --
    private var checking = false

    /** Asks GitHub for a newer version; [quiet] = the monthly check, which says nothing when all is fine. */
    private fun checkUpdates(quiet: Boolean) {
        if (checking) return
        checking = true
        val app = applicationContext
        Thread({
            val result = runCatching { Updater.check(app) }
            Parla.main.post {
                checking = false
                result.onSuccess { rel ->
                    if (rel == null) Parla.setLastUpdateCheck(app, System.currentTimeMillis())
                    Work.updateAvailable = rel
                    if (rel == null && !quiet) {
                        flash = t("update_none", "ver" to Updater.currentVersion(this)); refresh()
                    }
                    Work.changed()
                }.onFailure {
                    // offline: the quiet check tries again in an hour, not at every return to the app
                    Parla.setLastUpdateCheck(app, System.currentTimeMillis() - Updater.CHECK_EVERY_MS + 3_600_000L)
                    if (!quiet) { flash = t("download_net"); refresh() }
                }
            }
        }, "parla-update-check").start()
    }

    /** Set once the APK link was opened: the card then says how to finish, and can be closed. */
    private var updateOpened = false

    /**
     * The download goes through the browser, which asks Android to install it: Parlà needs no
     * permission to install apps (one of the reasons Play Protect flags unknown apps), and
     * Android itself refuses an update that is not signed with the same key as Parlà.
     */
    private fun startUpdate() {
        val rel = Work.updateAvailable
        if (rel == null || updateOpened) {          // "Close"
            // closed after opening the link: ask again tomorrow, in case the install did not happen
            if (rel != null) Parla.setLastUpdateCheck(this, System.currentTimeMillis() - Updater.CHECK_EVERY_MS + Updater.DAY_MS)
            Work.updateAvailable = null
            updateOpened = false
            refresh()
            return
        }
        if (Work.meeting || Work.saving) {
            dialog().setMessage(t("update_busy")).setPositiveButton(t("close"), null).show()
            return
        }
        if (!Updater.installedIsRelease(this)) {
            dialog().setMessage(t("update_test_build")).setPositiveButton(t("close"), null).show()
            return
        }
        // only a file of this repository's releases (checked in Updater.pick)
        if (runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(rel.url))) }.isSuccess) {
            updateOpened = true
            refresh()
        }
    }

    private fun refreshUpdate() {
        val rel = Work.updateAvailable
        updateCard.visibility = if (rel != null) View.VISIBLE else View.GONE
        if (rel == null) return
        updateText.text = if (updateOpened) t("update_open_file") else t("update_available", "ver" to rel.version)
        updateButton.text = if (updateOpened) t("close") else t("update_button")
        updateButton.alpha = if (!updateOpened && (Work.meeting || Work.saving)) 0.45f else 1f
    }

    override fun onPause() {
        super.onPause()
        Work.unlisten(workListener)
        Parla.main.removeCallbacks(startDictation)
        if (dictation.state == Dictation.State.LISTENING) slots.removeLastOrNull()   // its text will not come
        dictation.cancel()
        stopTicker()
    }

    private fun relabel() {
        tabDictation.text = t("dictation")
        tabMeeting.text = t("meeting")
        copyBtn.text = t("copy")
        shareBtn.text = t("share")
        notesBtn.text = t("notes")
        downloadButton.text = t("download")
        keyboardText.text = t("keyboard_setup")
        keyboardButton.text = t("keyboard_open")
        meetingNote.text = t("meeting_note")
        refresh()
    }

    private fun refresh() {
        status.setTextColor(Ui.INK)

        val lang = Parla.lang(this)
        langButton.text = (I18n.LANGUAGES.firstOrNull { it.first == lang }?.second ?: lang) + "  ▾"
        val f = dp(22f)
        langButton.setCompoundDrawablesRelative(FlagDrawable(lang, f, f * 2 / 3).apply { setBounds(0, 0, f, f * 2 / 3) }, null, null, null)
        langButton.compoundDrawablePadding = dp(8f)
        styleTab(tabDictation, !meetingMode)
        styleTab(tabMeeting, meetingMode)
        boxLabel.text = t(if (meetingMode) "transcript" else "last_text")
        meetingNote.visibility = if (meetingMode) View.VISIBLE else View.GONE

        val installed = Engine.isInstalled(this)
        downloadCard.visibility = if (installed) View.GONE else View.VISIBLE
        if (!installed) {
            downloadText.text = when {
                Work.downloading -> Work.downloadLine ?: t("downloading_plain")
                Work.downloadError == t("download_net") -> t("download_net")
                Work.downloadError != null -> t("download_failed", "err" to Work.downloadError!!)
                else -> t("model_missing")
            }
            progress.visibility = if (Work.downloading) View.VISIBLE else View.GONE
            progress.percent = Work.downloadPct
            downloadButton.visibility = if (Work.downloading) View.GONE else View.VISIBLE
        }
        keyboardCard.visibility = if (keyboardEnabled()) View.GONE else View.VISIBLE
        refreshUpdate()

        when {
            Work.meeting -> {
                logo.mode = WaveLogoView.Mode.MEETING
                logo.ringColor = Ui.REC
                status.text = t("meeting_rec", "time" to elapsed())
                status.setTextColor(Ui.ACCENT)
                hint.text = t("tap_to_stop")
                box.setText(Work.transcript)
                box.setSelection(box.text.length)
                startTicker()
            }
            dictation.state == Dictation.State.LISTENING -> {
                logo.mode = WaveLogoView.Mode.LISTENING
                logo.ringColor = Ui.ACCENT
                status.text = t("listening")
                status.setTextColor(Ui.ACCENT)
                hint.text = listeningHint(dictation.startedAt, logo.mood)
                startTicker()
            }
            dictation.state == Dictation.State.TRANSCRIBING -> {
                logo.mode = WaveLogoView.Mode.BUSY
                logo.ringColor = Ui.MUTED
                status.text = t("transcribing")
            }
            else -> {
                logo.mode = WaveLogoView.Mode.IDLE
                stopTicker()
                status.text = flash ?: t("ready")
                hint.text = t(if (meetingMode) "hint_meeting" else "hint_dictation")
                if (meetingMode) {
                    Work.lastNote?.let {
                        status.text = t("meeting_saved", "name" to it.nameWithoutExtension)
                        if (it != shownNote && hasWindowFocus()) { shownNote = it; showNote(it) }   // open the notes once, when ready
                    }
                    if (Work.transcript.isNotEmpty()) box.setText(Work.transcript)
                }
            }
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) refresh()        // back from the keyboard settings
    }

    private fun styleTab(v: TextView, on: Boolean) {
        v.background = if (on) Ui.raised(this, 14f, top = Ui.ACCENT, bottom = Ui.ACCENT_DARK) else null
        v.setTextColor(if (on) Ui.ACCENT_INK else Ui.MUTED)
    }

    /**
     * Switching while recording keeps the audio: a dictation becomes the start of a meeting
     * (same microphone, no gap); a meeting ends with its notes saved and a dictation starts.
     */
    private fun choose(meeting: Boolean, confirmed: Boolean = false) {
        if (meeting == meetingMode) return
        if (!meeting && Work.meeting && !confirmed) {       // one tap must not end a meeting by mistake
            dialog().setMessage(t("meeting_end_ask"))
                .setPositiveButton(t("meeting_end")) { _, _ -> choose(false, confirmed = true) }
                .setNegativeButton(t("cancel"), null).show()
            return
        }
        if (meeting && dictation.state == Dictation.State.LISTENING) {
            val since = dictation.startedAt
            val rec = dictation.handOver() ?: return
            Work.handover = rec
            Work.handoverSince = since
            askNotifications()
            WorkService.send(this, WorkService.ACTION_MEETING_START)
        } else if (!meeting && Work.meeting) {
            WorkService.send(this, WorkService.ACTION_MEETING_STOP)
            // once the meeting has let the microphone go (removed in onPause)
            Parla.main.postDelayed(startDictation, 400)
        }
        meetingMode = meeting
        flash = null
        slots.clear()                                       // texts still on their way go to the clipboard only
        box.setText(if (meeting) Work.transcript.toString() else Parla.lastText(this))
        refresh()
    }

    private val startDictation = Runnable {
        if (!meetingMode && dictation.state != Dictation.State.LISTENING && !Work.meeting) startDictating()
    }

    /**
     * The texts of recordings made one after the other (a new one can start while the last is
     * still transcribing): each has its place in the box, filled live while you talk.
     */
    private class Slot { var text = ""; var done = false }
    private val slots = ArrayList<Slot>()

    private fun startDictating() {
        if (dictation.state == Dictation.State.IDLE) slots.clear()
        val slot = Slot()
        dictation.start(slot)
        if (dictation.state == Dictation.State.LISTENING) slots += slot
    }

    /** Shows the slots in the box; false when [tag] is not one of them (old, or a meeting now). */
    private fun showSlot(tag: Any?, text: String): Boolean {
        val slot = tag as? Slot ?: return false
        if (meetingMode || slot !in slots) return false
        slot.text = text
        box.setText(slots.map { it.text }.filter { it.isNotBlank() }.joinToString("\n\n"))
        box.setSelection(box.length())
        return true
    }

    private fun moodColour(mood: Recorder.Meter.Mood) = when (mood) {
        Recorder.Meter.Mood.GOOD -> Ui.ACCENT
        Recorder.Meter.Mood.WEAK -> Ui.WEAK
        else -> Ui.REC
    }

    /** "0:07 · premi per fermare", plus a word when the voice is low or distorted. */
    private fun listeningHint(since: Long, mood: Recorder.Meter.Mood): String {
        val tip = when (mood) {
            Recorder.Meter.Mood.WEAK -> " · " + t("voice_weak")
            Recorder.Meter.Mood.SILENT -> " · " + t("voice_silent")
            Recorder.Meter.Mood.LOUD -> " · " + t("voice_loud")
            else -> ""
        }
        val queued = if (!Work.meeting && dictation.pending > 0) " · " + t("still_transcribing") else ""
        return elapsed(since) + " · " + t("tap_to_stop") + tip + queued
    }

    private fun elapsed(since: Long = Work.meetingStart): String {
        val s = ((System.currentTimeMillis() - since) / 1000).toInt()
        return if (s >= 3600) "%d:%02d:%02d".format(s / 3600, s / 60 % 60, s % 60) else "%d:%02d".format(s / 60, s % 60)
    }

    private fun startTicker() {
        if (meetingTicker != null) return
        val r = object : Runnable {
            override fun run() {
                when {
                    Work.meeting -> {
                        status.text = t("meeting_rec", "time" to elapsed())
                        val mood = Work.meetingMeter.mood
                        hint.text = listeningHint(Work.meetingStart, mood).substringAfter(" · ")
                        logo.level = Work.meetingLevel
                        logo.mood = mood
                        status.setTextColor(moodColour(mood))
                        Parla.main.postDelayed(this, 50)
                    }
                    dictation.state == Dictation.State.LISTENING -> {
                        hint.text = listeningHint(dictation.startedAt, logo.mood)
                        Parla.main.postDelayed(this, 250)
                    }
                    else -> meetingTicker = null
                }
            }
        }
        meetingTicker = r
        Parla.main.post(r)
    }

    private fun stopTicker() {
        meetingTicker?.let { Parla.main.removeCallbacks(it) }
        meetingTicker = null
    }

    private fun pressLogo() {
        flash = null
        if (!Parla.hasMic(this)) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQ_MIC)
            return
        }
        if (!Engine.isInstalled(this)) {
            onMessage(t("model_missing"))
            return
        }
        if (meetingMode) {
            askNotifications()
            WorkService.send(this, if (Work.meeting) WorkService.ACTION_MEETING_STOP else WorkService.ACTION_MEETING_START)
        } else if (dictation.state == Dictation.State.LISTENING) {
            dictation.toggle()
        } else {
            startDictating()
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_MIC) {
            if (grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED) pressLogo()
            else onMessage(t("no_mic"))
        }
    }

    private fun askNotifications() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTE)
        }
    }

    private fun startDownload() {
        askNotifications()
        WorkService.send(this, WorkService.ACTION_DOWNLOAD)
    }

    // Dictation.Listener
    override fun onState(state: Dictation.State) = refresh()
    override fun onLevel(level: Float, mood: Recorder.Meter.Mood) {
        logo.level = level
        logo.mood = mood
        if (dictation.state == Dictation.State.LISTENING) status.setTextColor(moodColour(mood))
    }
    override fun onPartial(text: String, tag: Any?) {
        showSlot(tag, text)
    }
    override fun onText(text: String, tag: Any?) {
        // in a meeting the box shows the transcript; queued dictations add up instead of replacing
        (tag as? Slot)?.done = true
        val shown = showSlot(tag, text)
        // the clipboard gets the finished texts only, never one still being spoken
        clipboard(if (shown) slots.filter { it.done && it.text.isNotBlank() }.joinToString("\n\n") { it.text } else text)
        flash = t("copied")
        refresh()
    }
    override fun onMessage(message: String) {
        flash = message
        refresh()
    }

    private fun clipboard(text: String) {
        getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText(APP_NAME, text))
    }

    private fun copyBox() {
        val text = box.text.toString()
        if (text.isBlank()) return
        clipboard(text)
        flash = t("copied")
        refresh()
    }

    /** In a meeting: the saved notes with their summary; in dictation: the text in the box. */
    private fun shareCurrent() {
        val note = Work.lastNote
        if (meetingMode && !Work.meeting && note != null && note.isFile) share(note.readText(), note.nameWithoutExtension)
        else share(box.text.toString())
    }

    private fun share(text: String, subject: String? = null) {
        if (text.isBlank()) return
        val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
        subject?.let { send.putExtra(Intent.EXTRA_SUBJECT, it) }
        startActivity(Intent.createChooser(send, APP_NAME))
    }

    private fun keyboardEnabled(): Boolean =
        getSystemService(InputMethodManager::class.java).enabledInputMethodList.any { it.packageName == packageName }

    // ---------------------------------------------------------------- dialogs --
    private fun dialog() = AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)

    private fun showLanguageMenu() {
        val menu = PopupMenu(this, langButton)
        I18n.LANGUAGES.forEachIndexed { i, (code, name) -> menu.menu.add(0, i, i, FlagDrawable.label(code, name, dp(14f))) }
        menu.setOnMenuItemClickListener { item ->
            Parla.setLang(this, I18n.LANGUAGES[item.itemId].first)
            refresh(); true
        }
        menu.show()
    }

    private fun showMenu(anchor: View) {
        val menu = PopupMenu(this, anchor)
        val sub = menu.menu.addSubMenu(t("ui_language"))
        listOf("it" to "Italiano", "fr" to "Français").forEachIndexed { i, (code, name) ->
            sub.add(1, 100 + i, i, FlagDrawable.label(code, name, dp(14f))).setOnMenuItemClickListener { Parla.setUi(this, code); relabel(); true }
        }
        menu.menu.add(t("vocabulary")).setOnMenuItemClickListener { editVocab(); true }
        menu.menu.add(t("notes")).setOnMenuItemClickListener { showNotes(); true }
        menu.menu.add(t("keyboard_switch")).setOnMenuItemClickListener {
            getSystemService(InputMethodManager::class.java).showInputMethodPicker(); true
        }
        menu.menu.add(t("update_check")).setOnMenuItemClickListener { checkUpdates(quiet = false); true }
        menu.menu.add(t("update_auto")).apply {
            isCheckable = true
            isChecked = Parla.autoUpdate(this@MainActivity)
            setOnMenuItemClickListener { Parla.setAutoUpdate(this@MainActivity, !it.isChecked); true }
        }
        menu.menu.add(t("donate")).setOnMenuItemClickListener {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(DONATE_URL))); true
        }
        menu.menu.add(t("credits")).setOnMenuItemClickListener { showCredits(); true }
        menu.show()
    }

    /** Credits: Arturo Project Studio with its banner, then the engine and its licences. */
    private fun showCredits() {
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20f), dp(18f), dp(20f), dp(8f))
        }
        val art = ImageView(this).apply {
            setImageResource(R.drawable.crediti)
            adjustViewBounds = true
            clipToOutline = true
            outlineProvider = object : android.view.ViewOutlineProvider() {
                override fun getOutline(v: View, o: android.graphics.Outline) =
                    o.setRoundRect(0, 0, v.width, v.height, dp(16f).toFloat())
            }
        }
        col.addView(art, LinearLayout.LayoutParams(-1, -2))
        col.addView(Ui.text(this, "Arturo Project Studio", 20f, Ui.GOLD, bold = true).apply { gravity = Gravity.CENTER },
            LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14f) })
        col.addView(Ui.text(this, t("about_text", "ver" to versionName()), 14f, Ui.MUTED).apply { gravity = Gravity.CENTER },
            LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(10f) })
        val bg = Ui.raised(this, 22f)
        val d = dialog().setView(ScrollView(this).apply { addView(col) })
            .setPositiveButton(t("close"), null).create()
        d.window?.setBackgroundDrawable(bg)
        d.show()
    }

    private fun versionName(): String = packageManager.getPackageInfo(packageName, 0).versionName ?: ""

    private fun editVocab() {
        val vocab = Parla.vocab(this)
        val edit = EditText(this).apply {
            setText(vocab.read())
            setTextColor(Ui.INK)
            typeface = Typeface.MONOSPACE
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            gravity = Gravity.TOP or Gravity.START
            minLines = 10
            background = Ui.raised(this@MainActivity, 14f, sunk = true)
            setPadding(dp(12f), dp(12f), dp(12f), dp(12f))
        }
        val wrap = FrameLayout(this).apply {
            setPadding(dp(18f), dp(8f), dp(18f), 0)
            addView(edit, ViewGroup.LayoutParams(-1, -2))
        }
        dialog().setTitle(t("vocabulary")).setView(wrap)
            .setPositiveButton(t("save")) { _, _ -> vocab.write(edit.text.toString()) }
            .setNegativeButton(t("cancel"), null).show()
    }

    private fun showNotes() {
        val files = Parla.notesDir(this).listFiles { f -> f.name.endsWith(".md") }?.sortedByDescending { it.name } ?: emptyList()
        if (files.isEmpty()) {
            dialog().setTitle(t("notes")).setMessage(t("no_notes")).setPositiveButton(t("close"), null).show()
            return
        }
        dialog().setTitle(t("notes"))
            .setItems(files.map { it.nameWithoutExtension.replace('_', ' ') }.toTypedArray()) { _, i -> showNote(files[i]) }
            .setNegativeButton(t("close"), null).show()
    }

    private fun showNote(file: File) {
        val text = file.readText()
        val view = TextView(this).apply {
            this.text = text
            setTextColor(Ui.INK)
            setTextIsSelectable(true)
            setPadding(dp(22f), dp(12f), dp(22f), dp(12f))
        }
        dialog().setTitle(file.nameWithoutExtension.replace('_', ' '))
            .setView(ScrollView(this).apply { addView(view) })
            .setPositiveButton(t("share")) { _, _ -> share(text, file.nameWithoutExtension) }
            .setNeutralButton(t("copy")) { _, _ -> clipboard(text) }
            .setNegativeButton(t("close"), null).show()
    }

    companion object {
        private const val REQ_MIC = 1
        private const val REQ_NOTE = 2
        const val DONATE_URL = "https://paypal.me/ArturoDelFuturo"
    }
}
