package ca.arturo.parla

import android.content.Intent
import android.inputmethodservice.InputMethodService
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.TextView

/**
 * The Parlà keyboard: dictate into any app. Tap the logo, speak, tap again: the text is typed
 * where the cursor is. Everything stays on the phone.
 */
class ParlaKeyboard : InputMethodService(), Dictation.Listener {
    private lateinit var dictation: Dictation
    private lateinit var logo: WaveLogoView
    private lateinit var status: TextView
    private lateinit var langBtn: TextView

    private fun dp(v: Float) = Ui.dp(this, v)
    private fun t(id: String) = Parla.t(this, id)

    override fun onCreate() {
        super.onCreate()
        dictation = Dictation(this, this)
    }

    override fun onCreateInputView(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = Ui.night()
            setPadding(dp(12f), dp(10f), dp(12f), dp(12f))
        }
        status = Ui.text(this, "", 13.5f, Ui.MUTED).apply { gravity = Gravity.CENTER; maxLines = 2 }
        root.addView(status, LinearLayout.LayoutParams(-1, -2))

        val row = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        val left = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        langBtn = key("") { languageMenu() }
        left.addView(langBtn, LinearLayout.LayoutParams(-1, dp(52f)))
        left.addView(key("🌐") { switchKeyboard() }, LinearLayout.LayoutParams(-1, dp(52f)).apply { topMargin = dp(8f) })
        row.addView(left, LinearLayout.LayoutParams(0, -2, 1f))

        logo = WaveLogoView(this).apply { setOnClickListener { toggle() } }
        row.addView(logo, LinearLayout.LayoutParams(dp(124f), dp(124f)).apply { leftMargin = dp(10f); rightMargin = dp(10f) })

        val right = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        right.addView(key("⌫", repeat = true) { backspace() }, LinearLayout.LayoutParams(-1, dp(52f)))
        right.addView(key("⏎") { enter() }, LinearLayout.LayoutParams(-1, dp(52f)).apply { topMargin = dp(8f) })
        row.addView(right, LinearLayout.LayoutParams(0, -2, 1f))
        root.addView(row, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(6f) })

        val space = key("␣") { currentInputConnection?.commitText(" ", 1) }
        root.addView(space, LinearLayout.LayoutParams(-1, dp(46f)).apply { topMargin = dp(10f) })
        refresh()
        return root
    }

    /** The field the dictation started in: the text goes there and nowhere else. */
    /** The field a recording was started in: its text goes there and nowhere else. */
    private class Target(val key: String?, val private: Boolean)

    /** Grows every time the keyboard is attached to a new field or leaves one: in a web page
     *  all the inputs can share one fieldId, so the id alone does not tell them apart. */
    private var session = 0

    private fun fieldKey(info: EditorInfo?): String? =
        info?.let { "$session/${it.packageName}/${it.fieldId}/${it.inputType}" }

    override fun onStartInput(attribute: EditorInfo?, restarting: Boolean) {
        super.onStartInput(attribute, restarting)
        if (!restarting) session++
    }

    override fun onFinishInput() {
        super.onFinishInput()
        session++
    }

    private fun toggle() {
        // each recording remembers its own field, also while an earlier one is still transcribing
        val target = Target(fieldKey(currentInputEditorInfo), isPrivate(currentInputEditorInfo))
        if (dictation.state != Dictation.State.LISTENING) { liveTarget = target; partial = "" }
        dictation.toggle(target)
    }

    /** What the recording in progress understood so far, shown above the keys (never for private fields). */
    private var liveTarget: Target? = null
    private var partial = ""

    override fun onPartial(text: String, tag: Any?) {
        val target = tag as? Target ?: return
        if (target !== liveTarget || target.private) return
        partial = if (text.length > 90) "…" + text.takeLast(89) else text
    }

    private fun key(label: String, repeat: Boolean = false, action: () -> Unit): TextView =
        Ui.buttonText(this, label) { if (!repeat) action() }.apply {
            textSize = 17f
            setPadding(0, 0, 0, dp(2f))
            if (repeat) {
                val again = object : Runnable {
                    override fun run() { action(); Parla.main.postDelayed(this, 70) }
                }
                setOnTouchListener { v, e ->
                    when (e.actionMasked) {
                        android.view.MotionEvent.ACTION_DOWN -> { v.isPressed = true; action(); Parla.main.postDelayed(again, 450) }
                        android.view.MotionEvent.ACTION_UP, android.view.MotionEvent.ACTION_CANCEL -> {
                            v.isPressed = false; Parla.main.removeCallbacks(again)
                        }
                    }
                    true
                }
            }
        }

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        Parla.preload(this)
        refresh()
    }

    override fun onFinishInputView(finishingInput: Boolean) {
        super.onFinishInputView(finishingInput)
        dictation.cancel()
    }

    private fun refresh() {
        if (!::logo.isInitialized) return
        val lang = Parla.lang(this)
        // the flag inline, so it stays centred next to the letters on the wide key
        langBtn.text = FlagDrawable.label(lang, lang.uppercase(), dp(13f))
        langBtn.contentDescription = I18n.LANGUAGES.firstOrNull { it.first == lang }?.second
        when (dictation.state) {
            Dictation.State.LISTENING -> { logo.mode = WaveLogoView.Mode.LISTENING; status.text = t("listening") }
            Dictation.State.TRANSCRIBING -> { logo.mode = WaveLogoView.Mode.BUSY; status.text = t("transcribing") }
            Dictation.State.IDLE -> {
                logo.mode = WaveLogoView.Mode.IDLE
                status.text = if (!Parla.hasMic(this) || !Engine.isInstalled(this)) t("keyboard_open_app") else t("keyboard_hint")
            }
        }
    }

    private fun languageMenu() {
        val menu = PopupMenu(this, langBtn)
        I18n.LANGUAGES.forEachIndexed { i, (code, name) -> menu.menu.add(0, i, i, FlagDrawable.label(code, name, dp(14f))) }
        menu.setOnMenuItemClickListener { Parla.setLang(this, I18n.LANGUAGES[it.itemId].first); refresh(); true }
        menu.show()
    }

    private fun switchKeyboard() {
        val switched = if (android.os.Build.VERSION.SDK_INT >= 28) switchToPreviousInputMethod() else false
        if (!switched) {
            getSystemService(InputMethodManager::class.java).showInputMethodPicker()
        }
    }

    private fun backspace() {
        val ic = currentInputConnection ?: return
        val selected = ic.getSelectedText(0)
        if (!selected.isNullOrEmpty()) ic.commitText("", 1)
        else ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DEL)).also {
            ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_DEL))
        }
    }

    private fun enter() {
        val ic = currentInputConnection ?: return
        val info = currentInputEditorInfo
        val action = (info?.imeOptions ?: 0) and EditorInfo.IME_MASK_ACTION
        val multiLine = ((info?.inputType ?: 0) and android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE) != 0
        if (!multiLine && action != EditorInfo.IME_ACTION_NONE && action != EditorInfo.IME_ACTION_UNSPECIFIED &&
            (info!!.imeOptions and EditorInfo.IME_FLAG_NO_ENTER_ACTION) == 0) {
            ic.performEditorAction(action)
        } else {
            ic.commitText("\n", 1)
        }
    }

    // Dictation.Listener
    override fun onState(state: Dictation.State) = refresh()
    override fun onLevel(level: Float, mood: Recorder.Meter.Mood) {
        logo.level = level
        logo.mood = mood
        if (dictation.state == Dictation.State.LISTENING && partial.isNotEmpty() && mood == Recorder.Meter.Mood.GOOD) {
            status.text = partial
            return
        }
        status.text = t("listening") + when (mood) {
            Recorder.Meter.Mood.WEAK -> " · " + t("voice_weak")
            Recorder.Meter.Mood.SILENT -> " · " + t("voice_silent")
            Recorder.Meter.Mood.LOUD -> " · " + t("voice_loud")
            else -> ""
        }
    }

    override fun keepsHistory(tag: Any?): Boolean = (tag as? Target)?.private == false

    private fun isPrivate(info: EditorInfo?): Boolean {
        if (info == null) return false
        val type = info.inputType
        val cls = type and android.text.InputType.TYPE_MASK_CLASS
        val variation = type and android.text.InputType.TYPE_MASK_VARIATION
        val password = (cls == android.text.InputType.TYPE_CLASS_TEXT && variation in setOf(
            android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD,
            android.text.InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD,
            android.text.InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD)) ||
            (cls == android.text.InputType.TYPE_CLASS_NUMBER &&
                variation == android.text.InputType.TYPE_NUMBER_VARIATION_PASSWORD)
        val incognito = (info.imeOptions and EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING) != 0
        return password || incognito
    }

    override fun onText(text: String, tag: Any?) {
        val target = tag as? Target
        // Closed the keyboard or moved to another field (or app) while transcribing:
        // never type the dictation somewhere else.
        if (target?.key == null || fieldKey(currentInputEditorInfo) != target.key) {
            if (::status.isInitialized) status.text = t(if (target?.private != false) "field_changed_private" else "field_changed")
            return
        }
        val ic = currentInputConnection ?: return
        // A space before, unless the text starts a line or already follows one (the desktop adds one after).
        val before = ic.getTextBeforeCursor(1, 0)?.toString() ?: ""
        val lead = if (before.isEmpty() || before.last().isWhitespace()) "" else " "
        ic.commitText(lead + text, 1)
    }

    override fun onMessage(message: String) {
        if (::status.isInitialized) status.text = message
        if (!Parla.hasMic(this) || !Engine.isInstalled(this)) {
            startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}
