package dev.docroute.app.model

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException

sealed interface PinResult {
    data class Ok(val pin: Pin) : PinResult
    /** 401/403: wrong/missing token, or a gated model whose licence you have not accepted on huggingface.co. */
    data object Denied : PinResult
    data object NotFound : PinResult
    data class Failed(val why: String) : PinResult
}

sealed interface TokenCheck {
    data class Valid(val user: String) : TokenCheck
    data object Invalid : TokenCheck
    data class Unreachable(val why: String) : TokenCheck
}

/**
 * Talks to huggingface.co with the user's own token. The token is sent only to huggingface.co hosts;
 * OkHttp additionally drops Authorization when a redirect leaves the original host (the signed CDN URL
 * needs no token).
 */
class HfClient(base: OkHttpClient = OkHttpClient()) {
    private val noRedirect = base.newBuilder().followRedirects(false).followSslRedirects(false).build()
    private val sha = Regex("[0-9a-f]{64}")

    private fun Request.Builder.auth(token: String, url: String) = apply {
        if (token.isNotBlank() && Regex("""^https://([a-z0-9-]+\.)*huggingface\.co/""").containsMatchIn(url)) header("Authorization", "Bearer $token")
    }

    suspend fun whoami(token: String): TokenCheck = withContext(Dispatchers.IO) {
        if (token.isBlank()) return@withContext TokenCheck.Invalid
        val url = "https://huggingface.co/api/whoami-v2"
        try {
            noRedirect.newCall(Request.Builder().url(url).auth(token, url).build()).execute().use { r ->
                when {
                    r.code == 401 || r.code == 403 -> TokenCheck.Invalid
                    r.isSuccessful -> TokenCheck.Valid(
                        runCatching { Json.parseToJsonElement(r.body.string()).jsonObject["name"]?.jsonPrimitive?.content }.getOrNull() ?: "(unknown name)",
                    )
                    else -> TokenCheck.Unreachable("HTTP ${r.code}")
                }
            }
        } catch (e: IOException) { TokenCheck.Unreachable(e.message ?: "network error") }
    }

    /** HEAD on the resolve URL: Hugging Face answers with X-Linked-Size and X-Linked-ETag (the file's SHA-256). Nothing is downloaded. */
    suspend fun pin(model: CatalogModel, token: String): PinResult = withContext(Dispatchers.IO) {
        try {
            noRedirect.newCall(Request.Builder().url(model.url).head().auth(token, model.url).build()).execute().use { r ->
                when {
                    r.code == 401 || r.code == 403 -> PinResult.Denied
                    r.code == 404 -> PinResult.NotFound
                    r.isSuccessful || r.code in 300..399 -> {
                        val size = r.header("x-linked-size")?.toLongOrNull()
                        val etag = r.header("x-linked-etag")?.trim('"')
                        if (size != null && size > 0 && etag != null && sha.matches(etag)) PinResult.Ok(Pin(size, etag))
                        else PinResult.Failed("Hugging Face did not report a size/checksum for this file")
                    }
                    else -> PinResult.Failed("HTTP ${r.code}")
                }
            }
        } catch (e: IOException) { PinResult.Failed(e.message ?: "network error") }
    }
}
