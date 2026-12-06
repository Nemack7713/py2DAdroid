package dev.docroute.app.gateway

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

/** Thin Kotlin face of docroute.android_host. All calls are JSON in, JSON out. */
object PythonHost {
    private fun mod(ctx: Context) = run {
        if (!Python.isStarted()) Python.start(AndroidPlatform(ctx.applicationContext))
        Python.getInstance().getModule("docroute.android_host")
    }

    fun start(ctx: Context, settingsJson: String): String = mod(ctx).callAttr("start", settingsJson).toString()
    fun stop(ctx: Context): String = mod(ctx).callAttr("stop").toString()
    fun status(ctx: Context): String = mod(ctx).callAttr("status").toString()
    fun exportNote(ctx: Context, metrics: String, url: String, key: String, path: String, cert: String, now: String): String =
        mod(ctx).callAttr("export_note", metrics, url, key, path, cert, now).toString()
}
