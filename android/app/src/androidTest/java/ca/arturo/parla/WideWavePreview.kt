package ca.arturo.parla

import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Test
import java.io.File

/** Draws the listening view (wide wave) for a few voices into files/wave-*.png, to look at it. */
class WideWavePreview {
    @Test
    fun draw() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val cases = listOf(
            Triple("good", 0.12f, Recorder.Meter.Mood.GOOD),
            Triple("weak", 0.05f, Recorder.Meter.Mood.WEAK),
            Triple("silent", 0.0f, Recorder.Meter.Mood.SILENT),
        )
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            for ((name, level, mood) in cases) {
                val w = ctx.resources.displayMetrics.widthPixels
                val h = (w * 0.52f).toInt()
                val v = WaveLogoView(ctx).apply { mode = WaveLogoView.Mode.LISTENING; this.level = level; this.mood = mood }
                v.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY))
                v.layout(0, 0, w, h)
                val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                val c = Canvas(bmp)
                repeat(25) { Thread.sleep(40); c.drawColor(Ui.BG); v.draw(c) }   // let the level settle
                File(ctx.getExternalFilesDir(null), "wave-$name.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            }
        }
    }
}
