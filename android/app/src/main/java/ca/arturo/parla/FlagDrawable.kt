package ca.arturo.parla

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.drawable.Drawable

/**
 * A small flag, clear at a glance: Italy and France as vertical tricolours (green or blue
 * first), Québec as the fleurdelisé (blue, white cross, a white lily in each quarter).
 */
class FlagDrawable(private val code: String, private val w: Int, private val h: Int) : Drawable() {
    private val p = Paint(Paint.ANTI_ALIAS_FLAG)
    private val clip = Path()
    private val r = RectF()
    private val petal = Path()
    private var alpha = 255

    override fun getIntrinsicWidth() = w
    override fun getIntrinsicHeight() = h

    override fun draw(canvas: Canvas) {
        val b = bounds
        r.set(b)
        if (alpha < 255) canvas.saveLayerAlpha(r, alpha) else canvas.save()
        clip.reset()
        clip.addRoundRect(r, h * 0.14f, h * 0.14f, Path.Direction.CW)
        canvas.clipPath(clip)
        when (code) {
            "qc" -> quebec(canvas, r)
            else -> {
                val colours = if (code == "fr") listOf(FR_BLUE, Color.WHITE, FR_RED) else listOf(IT_GREEN, Color.WHITE, IT_RED)
                val third = r.width() / 3
                colours.forEachIndexed { i, c ->
                    p.color = c
                    canvas.drawRect(r.left + i * third, r.top, r.left + (i + 1) * third + 1, r.bottom, p)
                }
            }
        }
        canvas.restore()
        if (alpha < 255) canvas.saveLayerAlpha(r, alpha) else canvas.save()
        // a thin edge so the white parts stay visible on the dark buttons
        p.style = Paint.Style.STROKE
        p.strokeWidth = maxOf(1f, h / 16f)
        p.color = Color.argb(90, 255, 255, 255)
        canvas.drawRoundRect(r, h * 0.14f, h * 0.14f, p)
        p.style = Paint.Style.FILL
        canvas.restore()
    }

    private fun quebec(canvas: Canvas, r: RectF) {
        p.color = QC_BLUE
        canvas.drawRect(r, p)
        p.color = Color.WHITE
        val bar = r.height() * 0.2f
        val cx = r.centerX()
        val cy = r.centerY()
        canvas.drawRect(cx - bar / 2, r.top, cx + bar / 2, r.bottom, p)
        canvas.drawRect(r.left, cy - bar / 2, r.right, cy + bar / 2, p)
        // the four lilies, simplified to fit a few pixels: a petal on top of a small cross-piece
        val qx = (r.width() - bar) / 4
        val qy = (r.height() - bar) / 4
        for (x in listOf(r.left + qx, cx + bar / 2 + qx)) for (y in listOf(r.top + qy, cy + bar / 2 + qy)) lily(canvas, x, y, r.height() * 0.13f)
    }

    private fun lily(canvas: Canvas, x: Float, y: Float, s: Float) {
        val path = petal.apply { reset() }
        path.moveTo(x, y - s * 1.3f)                 // middle petal
        path.quadTo(x + s * 0.7f, y - s * 0.2f, x, y + s * 0.3f)
        path.quadTo(x - s * 0.7f, y - s * 0.2f, x, y - s * 1.3f)
        canvas.drawPath(path, p)
        canvas.drawCircle(x - s * 0.75f, y - s * 0.1f, s * 0.38f, p)   // side petals
        canvas.drawCircle(x + s * 0.75f, y - s * 0.1f, s * 0.38f, p)
        canvas.drawRect(x - s, y + s * 0.25f, x + s, y + s * 0.5f, p)  // band
        canvas.drawRect(x - s * 0.2f, y + s * 0.5f, x + s * 0.2f, y + s * 1.1f, p)
    }

    override fun setAlpha(alpha: Int) { this.alpha = alpha; invalidateSelf() }
    override fun setColorFilter(colorFilter: ColorFilter?) { p.colorFilter = colorFilter }
    @Deprecated("Deprecated in Java")
    override fun getOpacity() = PixelFormat.TRANSLUCENT

    companion object {
        val IT_GREEN = Color.parseColor("#009246")
        val IT_RED = Color.parseColor("#ce2b37")
        val FR_BLUE = Color.parseColor("#0055a4")
        val FR_RED = Color.parseColor("#ef4135")
        val QC_BLUE = Color.parseColor("#003da5")

        /** A menu line with its flag in front (spans work in PopupMenu on every Android version). */
        fun label(code: String, name: String, heightPx: Int): CharSequence {
            val w = heightPx * 3 / 2
            val flag = FlagDrawable(code, w, heightPx).apply { setBounds(0, 0, w, heightPx) }
            return android.text.SpannableString("\u00a0  $name").apply {
                setSpan(android.text.style.ImageSpan(flag, android.text.style.DynamicDrawableSpan.ALIGN_BASELINE),
                    0, 1, android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
        }
    }
}
