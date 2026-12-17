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
 * still while idle, moving with the voice while listening, calm while transcribing.
 */
class WaveLogoView(ctx: Context) : View(ctx) {
    enum class Mode { IDLE, LISTENING, BUSY, MEETING }

    var mode = Mode.IDLE
        set(value) { field = value; postInvalidateOnAnimation() }
    @Volatile var level = 0f
    var ringColor = Ui.ACCENT
    /** Colour of the listening disc: blue = voice fine, yellow = a bit low, red = nothing heard / distorted. */
    var mood = Recorder.Meter.Mood.GOOD

    private val discPaint = Paint(Paint.ANTI_ALIAS_FLAG)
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
        contentDescription = "Parlà"
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val w = MeasureSpec.getSize(widthMeasureSpec)
        val h = MeasureSpec.getSize(heightMeasureSpec)
        val s = if (MeasureSpec.getMode(heightMeasureSpec) == MeasureSpec.UNSPECIFIED) w else min(w, h)
        setMeasuredDimension(s, s)
    }

    override fun onDraw(canvas: Canvas) {
        val size = min(width, height).toFloat()
        val left = (width - size) / 2
        val top = (height - size) / 2
        val k = size / 512f
        val live = mode != Mode.IDLE
        val listening = mode == Mode.LISTENING || mode == Mode.MEETING
        if (listening) drawRadial(canvas, left + size / 2, top + size / 2, size)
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
        if (listening) box.inset(size * LOGO_INSET, size * LOGO_INSET)   // the P stays, smaller, inside the bars
        if (isPressed) box.inset(6 * k, 6 * k)
        canvas.drawBitmap(logo, null, box, paint)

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

    /**
     * While listening: bars all around the logo, like a round equaliser, in the voice's colour
     * (the desktop's "radiale" view). They grow with the voice; quick up, slower down.
     */
    private fun drawRadial(canvas: Canvas, cx: Float, cy: Float, size: Float) {
        val colour = when (mood) {
            Recorder.Meter.Mood.GOOD -> Ui.ACCENT
            Recorder.Meter.Mood.WEAK -> Ui.WEAK
            else -> Ui.REC
        }
        val target = (level / 0.12f).coerceIn(0f, 1f)
        shownLevel += (target - shownLevel) * (if (target > shownLevel) 0.6f else 0.3f)
        val v = shownLevel
        val r0 = size * 0.33f
        discPaint.style = Paint.Style.STROKE
        discPaint.strokeCap = Paint.Cap.ROUND
        discPaint.strokeWidth = size * 0.016f
        for (i in 0 until RADIAL_BARS) {
            val a = (2 * PI * i / RADIAL_BARS).toFloat()
            val wobble = 0.5f + 0.5f * sin(3 * a + phase * 1.7f) * sin(5 * a - phase)
            val ln = r0 * (0.09f + 0.40f * v * (0.35f + 0.65f * kotlin.math.abs(wobble)) * (0.9f + 0.1f * random.nextFloat()))
            discPaint.color = colour
            discPaint.alpha = if (ln > r0 * 0.2f) 255 else 120
            val c = cos(a)
            val s = sin(a)
            canvas.drawLine(cx + r0 * c, cy + r0 * s, cx + (r0 + ln) * c, cy + (r0 + ln) * s, discPaint)
        }
    }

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
        private const val RADIAL_BARS = 56
        private const val LOGO_INSET = 0.2f      // the logo takes the middle 60 % while listening
        private val random = java.util.Random()
        private val LAYERS = listOf(
            13f to Color.argb(110, 64, 210, 227),
            7f to Color.parseColor("#33b5c6"),
            3.5f to Color.parseColor("#c9f8ff"),
        )

        fun levelAmplitude(level: Float) = 10f + 56f * (level / 0.12f).coerceIn(0f, 1f)
    }
}
