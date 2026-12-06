package dev.docroute.app.model

import android.content.Context
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.Json
import java.io.File

@Serializable
data class Pin(@SerialName("size_bytes") val sizeBytes: Long, val sha256: String)

/** Size and checksum learned from Hugging Face, kept next to the unpacked catalog (survives app updates). */
object Pins {
    private val ser = MapSerializer(String.serializer(), Pin.serializer())
    private fun file(ctx: Context) = File(ctx.filesDir, "catalog/pins.json")

    fun load(ctx: Context): Map<String, Pin> =
        runCatching { Json.decodeFromString(ser, file(ctx).readText()) }.getOrDefault(emptyMap())

    fun put(ctx: Context, id: String, pin: Pin) {
        val f = file(ctx); f.parentFile?.mkdirs()
        f.writeText(Json.encodeToString(ser, load(ctx) + (id to pin)))
    }
}

/** A pin only fills gaps: values written in the catalog itself win. */
fun CatalogModel.withPin(pin: Pin?): CatalogModel =
    if (pin == null || pinned) this else copy(sizeBytes = pin.sizeBytes, sha256 = pin.sha256)
