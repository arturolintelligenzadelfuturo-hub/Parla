package ca.arturo.parla

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.LayerDrawable
import android.graphics.drawable.RippleDrawable
import android.graphics.drawable.StateListDrawable
import android.util.TypedValue
import android.view.Gravity
import android.widget.TextView

/** Colours and "raised" rounded surfaces of the app: night blue, soft relief on every edge. */
object Ui {
    val BG = Color.parseColor("#0b1426")          // night blue
    val BG_DEEP = Color.parseColor("#070d1a")
    val PANEL_TOP = Color.parseColor("#1d2c4b")
    val PANEL = Color.parseColor("#15213a")
    val PANEL_BOTTOM = Color.parseColor("#101a30")
    val HIGHLIGHT = Color.parseColor("#33466e")   // light catching the top edge
    val SHADOW = Color.parseColor("#04080f")      // shade under each surface
    val LINE = Color.parseColor("#2a3a5c")
    val INK = Color.parseColor("#f4f4f5")
    val MUTED = Color.parseColor("#9aa7bd")
    val ACCENT = Color.parseColor("#40d2e3")
    val ACCENT_DARK = Color.parseColor("#2aa9b8")
    val ACCENT_INK = Color.parseColor("#0b1426")
    val REC = Color.parseColor("#ff4d5e")
    val WEAK = Color.parseColor("#f5a524")
    val GOLD = Color.parseColor("#e0b04a")

    val FLAGS = mapOf(
        "it" to listOf(Color.parseColor("#009246") to 1f, Color.WHITE to 1f, Color.parseColor("#ce2b37") to 1f),
        "fr" to listOf(Color.parseColor("#0055a4") to 1f, Color.WHITE to 1f, Color.parseColor("#ef4135") to 1f),
        "qc" to listOf(Color.parseColor("#003da5") to 0.45f, Color.WHITE to 0.10f, Color.parseColor("#003da5") to 0.45f),
        "en" to listOf(Color.parseColor("#012169") to 1f, Color.WHITE to 0.4f, Color.parseColor("#c8102e") to 1f),
    )

    /** Window background: night blue, a little lighter at the top. */
    fun night(): Drawable = GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
        intArrayOf(Color.parseColor("#162447"), BG, Color.parseColor("#08101f")))

    fun dp(ctx: Context, v: Float): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.resources.displayMetrics).toInt()

    private fun shape(radius: Float, colors: IntArray, stroke: Int = 0, strokeColor: Int = 0) =
        GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, colors).apply {
            cornerRadius = radius
            if (stroke > 0) setStroke(stroke, strokeColor)
        }

    /**
     * A rounded surface in relief: dark shade below, light edge on top, gentle gradient body.
     * [sunk] gives the pressed / hollow look (text boxes, the chosen tab).
     */
    fun raised(ctx: Context, radiusDp: Float = 16f, sunk: Boolean = false,
               top: Int = PANEL_TOP, bottom: Int = PANEL_BOTTOM): Drawable {
        val r = dp(ctx, radiusDp).toFloat()
        val d = dp(ctx, 2f)
        val shade = shape(r, intArrayOf(SHADOW, SHADOW))
        val light = shape(r, intArrayOf(HIGHLIGHT, PANEL))
        val body = if (sunk) shape(r, intArrayOf(BG_DEEP, PANEL_BOTTOM), 1, LINE)
                   else shape(r, intArrayOf(top, bottom))
        return LayerDrawable(arrayOf(shade, light, body)).apply {
            if (sunk) {
                setLayerInset(0, 0, 0, 0, 0)       // shade at the top edge: looks pressed in
                setLayerInset(1, 0, d, 0, 0)
                setLayerInset(2, 0, d, 0, 0)
            } else {
                setLayerInset(0, 0, d, 0, 0)       // shade below
                setLayerInset(1, 0, 0, 0, d)       // light top edge
                setLayerInset(2, 0, 1, 0, d)
            }
        }
    }

    /** Button background: raised, sinks in when pressed, with a soft ripple. */
    fun button(ctx: Context, radiusDp: Float = 14f, accent: Boolean = false): Drawable {
        val (t, b) = if (accent) ACCENT to ACCENT_DARK else PANEL_TOP to PANEL_BOTTOM
        val states = StateListDrawable().apply {
            addState(intArrayOf(android.R.attr.state_pressed), raised(ctx, radiusDp, sunk = true))
            addState(intArrayOf(), raised(ctx, radiusDp, top = t, bottom = b))
        }
        val mask = shape(dp(ctx, radiusDp).toFloat(), intArrayOf(Color.WHITE, Color.WHITE))
        return RippleDrawable(ColorStateList.valueOf(0x3340d2e3), states, mask)
    }

    fun text(ctx: Context, s: String = "", sizeSp: Float = 15f, color: Int = INK, bold: Boolean = false) =
        TextView(ctx).apply {
            text = s
            setTextColor(color)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
            if (bold) typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
        }

    fun buttonText(ctx: Context, s: String, accent: Boolean = false, onClick: () -> Unit) =
        text(ctx, s, 15f, if (accent) ACCENT_INK else INK, bold = true).apply {
            gravity = Gravity.CENTER
            background = button(ctx, accent = accent)
            val p = dp(ctx, 12f)
            setPadding(p, p, p, p + dp(ctx, 2f))
            isClickable = true
            isFocusable = true
            setOnClickListener { onClick() }
        }
}
