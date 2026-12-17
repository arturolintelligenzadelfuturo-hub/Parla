package ca.arturo.parla

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.view.View

/** Bars under "Ti ascolto…" that follow the rhythm of the voice, newest on the right. */
class VoiceBars(ctx: Context) : View(ctx) {
    private val count = 29
    private val levels = FloatArray(count)
    private var head = 0
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND }
    var colour = Ui.ACCENT
        set(v) { field = v; invalidate() }

    /** One microphone block (RMS 0..1), about 20 a second. */
    fun push(level: Float) {
        // Speech sits around 0.02-0.15 RMS: a gentle curve keeps quiet voices visible.
        levels[head] = Math.sqrt((level / 0.15f).coerceIn(0f, 1f).toDouble()).toFloat()
        head = (head + 1) % count
        invalidate()
    }

    fun clear() { levels.fill(0f); invalidate() }

    override fun onDraw(canvas: Canvas) {
        val step = width / count.toFloat()
        val bar = step * 0.42f
        val mid = height / 2f
        paint.strokeWidth = bar
        paint.color = colour
        for (i in 0 until count) {
            val v = levels[(head + i) % count]
            // bars in the middle a little taller, like the mockup
            val shape = 0.55f + 0.45f * (1f - Math.abs(i - count / 2f) / (count / 2f))
            val h = (bar + (height - bar) * v * shape) / 2f
            val x = step * (i + 0.5f)
            canvas.drawLine(x, mid - h + bar / 2, x, mid + h - bar / 2, paint)
        }
    }
}
