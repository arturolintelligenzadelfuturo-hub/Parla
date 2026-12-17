package ca.arturo.parla

import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Test
import java.io.File

/** Draws the download ring at a few percentages into files/ring-*.png, to look at it. */
class ProgressRingPreview {
    @Test
    fun draw() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            for (pct in listOf(0, 37, 100)) {
                val ring = ProgressRing(ctx).apply { percent = pct }
                val px = Ui.dp(ctx, 130f)
                ring.measure(View.MeasureSpec.makeMeasureSpec(px, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(px, View.MeasureSpec.EXACTLY))
                ring.layout(0, 0, px, px)
                val bmp = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
                val c = Canvas(bmp)
                c.drawColor(Ui.PANEL)
                ring.draw(c)
                File(ctx.filesDir, "ring-$pct.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            }
        }
    }
}
