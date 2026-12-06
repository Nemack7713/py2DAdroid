package dev.docroute.app.export

import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import dev.docroute.app.Settings
import dev.docroute.app.gateway.PythonHost
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.OkHttpClient
import okhttp3.Request
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/**
 * Session report -> Obsidian. Order of attempts (carried over from the original suite's fallback idea):
 *   1. Obsidian Local REST API with a Bearer token and a pinned certificate;
 *   2. a Markdown file in the vault folder the user picked via the system folder picker (SAF),
 *      because raw vault paths are blocked by scoped storage.
 * Failures come back as text for the UI; nothing is swallowed.
 */
class ObsidianExporter(private val ctx: Context, private val http: OkHttpClient = OkHttpClient()) {

    fun export(s: Settings, gatewayBase: String): String {
        val metrics = runCatching {
            http.newCall(Request.Builder().url("$gatewayBase/metrics").build()).execute().use { it.body.string() }
        }.getOrElse { return "Could not read gateway metrics: ${it.message}" }

        val now = LocalDateTime.now().format(DateTimeFormatter.ISO_LOCAL_DATE_TIME)
        val r = Json.parseToJsonElement(
            PythonHost.exportNote(ctx, metrics, s.obsidianUrl, s.obsidianKey, s.obsidianPath, s.obsidianCertPem, now),
        ).jsonObject
        if (r["ok"]!!.jsonPrimitive.boolean) return "Saved to Obsidian (${r["detail"]!!.jsonPrimitive.content})"
        val why = r["detail"]!!.jsonPrimitive.content
        if (!r["fallback"]!!.jsonPrimitive.boolean) return "Obsidian rejected the note: $why"   // e.g. 401: fix the key, don't hide it

        if (s.vaultTreeUri.isBlank()) return "Obsidian REST failed ($why) and no vault folder is chosen."
        val dir = DocumentFile.fromTreeUri(ctx, Uri.parse(s.vaultTreeUri)) ?: return "Chosen vault folder is no longer accessible."
        val name = "DocRoute-" + now.replace(":", "-").take(19)
        val f = dir.createFile("text/markdown", name) ?: return "Could not create a file in the vault folder."
        ctx.contentResolver.openOutputStream(f.uri)?.use { it.write(r["markdown"]!!.jsonPrimitive.content.toByteArray()) }
            ?: return "Could not open the new file for writing."
        return "REST unavailable ($why); wrote ${f.name} to the vault folder."
    }
}
