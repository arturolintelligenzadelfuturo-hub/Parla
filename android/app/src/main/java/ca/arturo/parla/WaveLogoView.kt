package ca.arturo.parla

import android.content.Context
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.view.View
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.min
import kotlin.math.sin

/**
 * The logo as the big button, with the logo's own wave drawn live (as gui.py on the desktop):
 * still while idle, calm while transcribing. While listening the wave grows with the voice
 * across the whole width ("onda larga", Giorgio's choice): blue = fine, yellow = low,
 * red = nothing heard; in pauses and with room noise it stays inside the P.
 */
class WaveLogoView(ctx: Context) : View(ctx) {
    enum class Mode { IDLE, LISTENING, BUSY, MEETING }

    var mode = Mode.IDLE
        set(value) {
            if (value != field && (value == Mode.LISTENING || value == Mode.MEETING)) shownLevel = 0f   // no flash of the last level
            field = value; postInvalidateOnAnimation()
        }
    @Volatile var level = 0f
    var ringColor = Ui.ACCENT
    /** Colour of the listening disc: blue = voice fine, yellow = a bit low, red = nothing heard / distorted. */
    var mood = Recorder.Meter.Mood.GOOD

    private var shownLevel = 0f

    private val logo = BitmapFactory.decodeResource(resources, R.drawable.logo_tasto)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val wavePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }
    private val ringPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val path = Path()
    private val box = RectF()
    private var amp = WAVE_IDLE
    private var phase = 0f
    private var lastFrame = 0L

    init {
        isClickable = true
        isFocusable = true
        contentDescription = APP_NAME
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val w = MeasureSpec.getSize(widthMeasureSpec)
        val h = MeasureSpec.getSize(heightMeasureSpec)
        if (MeasureSpec.getMode(widthMeasureSpec) == MeasureSpec.EXACTLY &&
            MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.EXACTLY) {
            setMeasuredDimension(w, h)               // a wide strip: the logo is drawn as a square in the middle
            return
        }
        val s = if (MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.UNSPECIFIED) w else min(w, h)
        setMeasuredDimension(s, s)
    }

    /** Only the logo square is the button, not the strip around it. */
    override fun onTouchEvent(event: android.view.MotionEvent): Boolean {
        val size = min(width, height).toFloat()
        val left = (width - size) / 2
        if (event.actionMasked == android.view.MotionEvent.ACTION_DOWN && (event.x < left || event.x > left + size)) return false
        return super.onTouchEvent(event)
    }

    override fun onDraw(canvas: Canvas) {
        val size = min(width, height).toFloat()
        val left = (width - size) / 2
        val top = (height - size) / 2
        val k = size / 512f
        val live = mode != Mode.IDLE
        val listening = mode == Mode.LISTENING || mode == Mode.MEETING
        if (mode == Mode.BUSY) {          // transcribing: a calm ring around the logo
            box.set(left + 22 * k, top + 22 * k, left + 490 * k, top + 490 * k)
            ringPaint.color = ringColor
            ringPaint.alpha = 90
            ringPaint.strokeWidth = 14 * k
            canvas.drawRoundRect(box, 110 * k, 110 * k, ringPaint)
            ringPaint.alpha = 255
            ringPaint.strokeWidth = 5 * k
            canvas.drawRoundRect(box, 110 * k, 110 * k, ringPaint)
        }
        box.set(left, top, left + size, top + size)
        if (isPressed) box.inset(6 * k, 6 * k)
        canvas.drawBitmap(logo, null, box, paint)
        if (listening) {
            drawWide(canvas)
            postInvalidateOnAnimation()
            return
        }

        // Animate the amplitude towards its target, like gui._animate.
        val (target, speed) = when (mode) {
            Mode.LISTENING -> levelAmplitude(level) to 0.55f
            Mode.MEETING -> (30f + 12f * sin(phase / 3)).coerceAtLeast(levelAmplitude(level) * 0.8f) to 0.55f
            Mode.BUSY -> 16f to 0.25f
            Mode.IDLE -> WAVE_IDLE to 0f
        }
        // The desktop steps every 40 ms; screens draw at 60-120 Hz, so step by elapsed time.
        val now = System.nanoTime()
        val steps = if (lastFrame == 0L) 1f else ((now - lastFrame) / 40_000_000f).coerceIn(0f, 3f)
        lastFrame = now
        amp += (target - amp) * (1f - Math.pow(0.65, steps.toDouble()).toFloat())
        phase = (phase + speed * steps) % (2 * PI.toFloat() * 1000)
        if (mode == Mode.IDLE && kotlin.math.abs(amp - WAVE_IDLE) < 0.5f) { amp = WAVE_IDLE; phase = 0f; lastFrame = 0L }

        val s = box.width() / 512f
        path.reset()
        var x = WAVE_X0
        var first = true
        while (x <= WAVE_X1) {
            val env = exp(-((x - WAVE_CENTRE) / WAVE_SPREAD).let { it * it })
            val wave = -cos(2 * PI.toFloat() * (x - WAVE_CENTRE) / WAVE_PERIOD + phase)
            val px = box.left + x * s
            val py = box.top + (WAVE_Y + amp * env * wave) * s
            if (first) path.moveTo(px, py) else path.lineTo(px, py)
            first = false
            x += 3f
        }
        for ((w, c) in LAYERS) {
            wavePaint.strokeWidth = w * s
            wavePaint.color = c
            canvas.drawPath(path, wavePaint)
        }
        if (live || kotlin.math.abs(amp - WAVE_IDLE) >= 0.5f) postInvalidateOnAnimation()
    }

    /** The wave grown by the voice, as wide_wave_points in gui.py (same numbers, in desktop px). */
    private fun drawWide(canvas: Canvas) {
        val colour = when (mood) {
            Recorder.Meter.Mood.GOOD -> Ui.ACCENT
            Recorder.Meter.Mood.WEAK -> Ui.WEAK
            else -> Ui.REC
        }
        val now = System.nanoTime()
        val steps = if (lastFrame == 0L) 1f else ((now - lastFrame) / 40_000_000f).coerceIn(0f, 3f)
        lastFrame = now
        phase = (phase + 0.55f * steps) % (2 * PI.toFloat() * 1000)
        val target = (level / 0.12f).coerceIn(0f, 1f)        // quick up, slower down
        val rate = if (target > shownLevel) 0.6f else 0.3f
        shownLevel += (target - shownLevel) * (1f - Math.pow((1 - rate).toDouble(), steps.toDouble()).toFloat())
        val v = ((shownLevel - 0.12f) / 0.88f).coerceIn(0f, 1f)   // room noise and pauses: inside the P

        val s = box.width() / 512f                 // logo px -> screen px
        val u = box.width() / DESKTOP_LOGO_PX      // desktop window px -> screen px
        val cx = box.left + WAVE_CENTRE * s
        val cy = box.top + WAVE_Y * s
        val w = width.toFloat()
        val spread = WAVE_SPREAD * s + (w / 2) * Math.pow(v.toDouble(), 0.8).toFloat()
        val amp = (6 + 38 * v) * u
        val period = WAVE_PERIOD * s * (1 + spread / (60 * u))
        val reach = maxOf((WAVE_X1 - WAVE_X0) / 2 * s, 2.2f * spread)
        val x0 = maxOf(0f, cx - reach)
        val x1 = minOf(w, cx + reach)
        path.reset()
        var x = x0
        val step = 3f * resources.displayMetrics.density
        while (true) {
            val px = minOf(x, x1)
            val env = exp(-((px - cx) / spread).let { it * it })
            val py = cy - amp * env * -cos(2 * PI.toFloat() * (px - cx) / period + phase)
            if (px == x0) path.moveTo(px, py) else path.lineTo(px, py)
            if (px >= x1) break
            x += step
        }
        // three strokes as on the desktop: a dim glow, the colour, a light core
        for ((width, shade) in listOf(9f to mix(colour, Ui.BG, 0.65f), 3.5f to colour, 1.5f to mix(colour, Color.WHITE, 0.75f))) {
            wavePaint.strokeWidth = width * u
            wavePaint.color = shade
            canvas.drawPath(path, wavePaint)
        }
    }

    private fun mix(a: Int, b: Int, share: Float): Int = Color.rgb(
        (Color.red(a) + (Color.red(b) - Color.red(a)) * share).toInt(),
        (Color.green(a) + (Color.green(b) - Color.green(a)) * share).toInt(),
        (Color.blue(a) + (Color.blue(b) - Color.blue(a)) * share).toInt(),
    )

    override fun drawableStateChanged() {
        super.drawableStateChanged()
        invalidate()
    }

    companion object {
        // The wave of assets/parla-logo.svg, in the logo's 512 px space (same numbers as gui.py).
        private const val WAVE_X0 = 150f
        private const val WAVE_X1 = 385f
        private const val WAVE_Y = 213f
        private const val WAVE_CENTRE = 262f
        private const val WAVE_SPREAD = 38f
        private const val WAVE_PERIOD = 32f
        private const val WAVE_IDLE = 57f
        private const val DESKTOP_LOGO_PX = 176f   // LOGO_PX in gui.py: the size its numbers are for
        private val LAYERS = listOf(
            13f to Color.argb(110, 64, 210, 227),
            7f to Color.parseColor("#33b5c6"),
            3.5f to Color.parseColor("#c9f8ff"),
        )

        fun levelAmplitude(level: Float) = 10f + 56f * (level / 0.12f).coerceIn(0f, 1f)
    }
}
