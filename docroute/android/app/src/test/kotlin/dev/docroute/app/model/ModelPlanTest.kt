package dev.docroute.app.model

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

/** Same vectors as tests/test_catalog.py: the Kotlin and Python rules must give the same verdicts. */
class ModelPlanTest {
    private val v = Json.parseToJsonElement(File("../../catalog/plan_vectors.json").readText()).jsonObject

    private fun model(url: String? = null, sha: String? = null): CatalogModel {
        val m = v["model"]!!.jsonObject
        return CatalogModel("t", "t", "t", m["params_b"]!!.jsonPrimitive.content.toDouble(), m["bits_per_weight"]!!.jsonPrimitive.content.toDouble(),
            url ?: m["url"]!!.jsonPrimitive.content, "m.gguf", m["size_bytes"]!!.jsonPrimitive.content.toLong(), sha ?: m["sha256"]!!.jsonPrimitive.content)
    }

    private fun verdict(s: String) = when (s) {
        "ok" -> Verdict.Ok; "too_little_ram" -> Verdict.TooLittleRam; "no_space" -> Verdict.NoSpace; else -> Verdict.Unpinned
    }

    @Test fun sharedVectors() {
        for (c in v["cases"]!!.jsonArray.map { it.jsonObject }) {
            val got = plan(model(), c["ram_gb"]!!.jsonPrimitive.content.toDouble(), c["free_bytes"]!!.jsonPrimitive.content.toLong(), c["partial_bytes"]!!.jsonPrimitive.content.toLong())
            assertEquals(c["name"]!!.jsonPrimitive.content, verdict(c["verdict"]!!.jsonPrimitive.content), got)
        }
    }

    @Test fun unpinnedRefuses() {
        val u = v["unpinned"]!!.jsonObject
        assertEquals(Verdict.Unpinned, plan(model(u["url"]!!.jsonPrimitive.content, u["sha256"]!!.jsonPrimitive.content), 64.0, Long.MAX_VALUE))
    }

    @Test fun bestFitSharedVectors() {
        val bf = v["best_fit"]!!.jsonObject
        val models = bf["models"]!!.jsonArray.map { it.jsonObject }.map {
            CatalogModel(it["id"]!!.jsonPrimitive.content, "", "", it["params_b"]!!.jsonPrimitive.content.toDouble(), it["bits_per_weight"]!!.jsonPrimitive.content.toDouble(),
                it["url"]!!.jsonPrimitive.content, "f.gguf", it["size_bytes"]!!.jsonPrimitive.content.toLong(), it["sha256"]!!.jsonPrimitive.content, it["auto"]!!.jsonPrimitive.content.toBoolean())
        }
        for (c in bf["cases"]!!.jsonArray.map { it.jsonObject }) {
            val (m, vd) = bestFit(models, c["ram_gb"]!!.jsonPrimitive.content.toDouble(), c["free_bytes"]!!.jsonPrimitive.content.toLong())
            assertEquals(c["name"]!!.jsonPrimitive.content, c["id"]!!.jsonPrimitive.content to verdict(c["verdict"]!!.jsonPrimitive.content), m.id to vd)
        }
    }
}
