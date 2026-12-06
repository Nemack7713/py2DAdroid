package dev.docroute.app

import android.content.Context
import java.io.File

/** Unpacks assets/catalog and assets/docs-site into filesDir (Python reads real files, not APK assets). */
object Assets {
    fun sync(ctx: Context) {
        val marker = File(ctx.filesDir, ".assets-version")
        val version = ctx.packageManager.getPackageInfo(ctx.packageName, 0).longVersionCode.toString()
        if (marker.exists() && marker.readText() == version) return
        for (dir in listOf("catalog", "docs-site")) copyDir(ctx, dir, File(ctx.filesDir, dir))
        marker.writeText(version)
    }

    private fun copyDir(ctx: Context, asset: String, out: File) {
        val kids = ctx.assets.list(asset).orEmpty()
        if (kids.isEmpty()) { // a file
            out.parentFile?.mkdirs()
            ctx.assets.open(asset).use { i -> out.outputStream().use { i.copyTo(it) } }
            return
        }
        out.mkdirs()
        kids.forEach { copyDir(ctx, "$asset/$it", File(out, it)) }
    }
}
