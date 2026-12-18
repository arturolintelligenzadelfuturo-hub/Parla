package ca.arturo.parla

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.view.View

/**
 * The red "RELOAD" stamp after the word Parlà (Giorgio's choice, as reload_stamp() in
 * tools/make_reload.py): a rounded outline and the word, tilted 7°, nothing filled.
 */
class ReloadStamp(ctx: Context, private val h: Float = Ui.dp(ctx, 19f).toFloat()) : View(ctx) {
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Ui.REC
        typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
        textSize = h * 0.62f
        letterSpacing = 0.04f
    }
    private val outline = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Ui.REC
        style = Paint.Style.STROKE
        strokeWidth = maxOf(2f, h * 0.09f)
    }
    private val padX = h * 0.32f
    private val w = text.measureText("RELOAD") + 2 * padX
    private val box = RectF()

    init { importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO }   // decoration of the title

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        // room for the tilt: a 7° turn needs a little more height than the stamp itself
        setMeasuredDimension((w * 1.03f + outline.strokeWidth + 4).toInt(), (h + w * 0.13f + 4).toInt())
    }

    override fun onDraw(canvas: Canvas) {
        canvas.save()
        canvas.rotate(-7f, width / 2f, height / 2f)        // rising to the right, as on the desktop
        val left = (width - w) / 2
        val top = (height - h) / 2
        val sw = outline.strokeWidth / 2
        box.set(left + sw, top + sw, left + w - sw, top + h - sw)
        canvas.drawRoundRect(box, h * 0.2f, h * 0.2f, outline)
        val fm = text.fontMetrics
        canvas.drawText("RELOAD", left + padX, top + h / 2 - (fm.ascent + fm.descent) / 2, text)
        canvas.restore()
    }
}
