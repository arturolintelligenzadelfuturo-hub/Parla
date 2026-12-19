package ca.arturo.parla

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.view.View
import kotlin.math.min

/** Download progress: the percentage inside an orange ring that fills up (stands out on the night blue). */
class ProgressRing(ctx: Context) : View(ctx) {
    var percent = 0
        set(v) { field = v.coerceIn(0, 100); invalidate() }

    private val track = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; color = Ui.LINE }
    private val arc = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; color = ORANGE }
    private val glow = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; color = ORANGE }
    private val number = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = ORANGE; textAlign = Paint.Align.CENTER; typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
    }
    private val box = RectF()

    override fun onDraw(canvas: Canvas) {
        val size = min(width, height).toFloat()
        val w = size * 0.075f
        val cx = width / 2f
        val cy = height / 2f
        val r = size / 2f - w * 1.1f     // room for the glow
        box.set(cx - r, cy - r, cx + r, cy + r)
        track.strokeWidth = w
        canvas.drawCircle(cx, cy, r, track)
        val sweep = 360f * percent / 100f
        glow.strokeWidth = w * 2f
        glow.alpha = 45
        canvas.drawArc(box, -90f, sweep, false, glow)
        arc.strokeWidth = w
        canvas.drawArc(box, -90f, sweep, false, arc)
        number.textSize = size * if (percent >= 100) 0.2f else 0.23f
        canvas.drawText("$percent%", cx, cy - (number.descent() + number.ascent()) / 2, number)
    }

    companion object {
        val ORANGE = Color.parseColor("#ff9f1c")
    }
}
