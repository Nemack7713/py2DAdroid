package dev.docroute.app.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** Mirrors src/docroute/catalog.py. Both are tested against catalog/plan_vectors.json. */
@Serializable
data class CatalogModel(
    val id: String,
    val display: String,
    @SerialName("served_as") val servedAs: String,
    @SerialName("params_b") val paramsB: Double,
    @SerialName("bits_per_weight") val bitsPerWeight: Double,
    val url: String,
    val filename: String,
    @SerialName("size_bytes") val sizeBytes: Long,
    val sha256: String,
    val auto: Boolean = true,
) {
    val weightsGb get() = paramsB * bitsPerWeight / 8
    val needsRamGb get() = weightsGb * OVERHEAD_FACTOR + OVERHEAD_FIXED_GB
    val pinned get() = listOf(url, sha256, filename).none { "REPLACE_" in it } && sizeBytes > 0

    companion object {
        const val OVERHEAD_FACTOR = 1.10
        const val OVERHEAD_FIXED_GB = 4.0
        const val DISK_MARGIN = 1.05
    }
}

@Serializable
data class Catalog(val schema: Int, val models: List<CatalogModel>) {
    companion object {
        private val json = Json { ignoreUnknownKeys = true }
        fun parse(text: String): Catalog =
            json.decodeFromString<Catalog>(text).also { require(it.schema == 1) { "unsupported catalog schema ${it.schema}" } }
    }
}

enum class Verdict { Unpinned, TooLittleRam, NoSpace, Ok }

fun plan(model: CatalogModel, ramGb: Double, freeBytes: Long, partialBytes: Long = 0): Verdict {
    if (!model.pinned) return Verdict.Unpinned
    if (ramGb < model.needsRamGb) return Verdict.TooLittleRam
    val remaining = maxOf(model.sizeBytes - partialBytes, 0L)
    if (freeBytes < remaining * CatalogModel.DISK_MARGIN) return Verdict.NoSpace
    return Verdict.Ok
}

/** Device check only; mirrors catalog.fits. Size is pinned from Hugging Face at download time, so it may still be 0 here. */
fun fits(model: CatalogModel, ramGb: Double, freeBytes: Long, partialBytes: Long = 0): Verdict {
    if (ramGb < model.needsRamGb) return Verdict.TooLittleRam
    val size = if (model.sizeBytes > 0) model.sizeBytes else (model.weightsGb * 1e9).toLong()
    if (freeBytes < maxOf(size - partialBytes, 0L) * CatalogModel.DISK_MARGIN) return Verdict.NoSpace
    return Verdict.Ok
}

/** Mirrors catalog.best_fit: first auto-eligible model (best -> smallest) that passes; else the smallest, with the reason. */
fun bestFit(models: List<CatalogModel>, ramGb: Double, freeBytes: Long, partial: (CatalogModel) -> Long = { 0L }): Pair<CatalogModel, Verdict> {
    val cands = models.filter { it.auto }
    cands.firstOrNull { fits(it, ramGb, freeBytes, partial(it)) == Verdict.Ok }?.let { return it to Verdict.Ok }
    val last = cands.last()
    return last to fits(last, ramGb, freeBytes, partial(last))
}
