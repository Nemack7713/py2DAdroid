package dev.docroute.app.model

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.security.MessageDigest
import kotlin.coroutines.coroutineContext

sealed interface DownloadResult {
    data class Done(val file: File) : DownloadResult
    /** retryable = network trouble worth another attempt; false = the bytes are wrong or the server said no. */
    data class Failed(val message: String, val retryable: Boolean) : DownloadResult
}

/**
 * Resumable, verified download. Bytes go to `<dest>.part`; a restart continues from its length
 * with an HTTP Range request. The file is only renamed into place after size and SHA-256 match,
 * so a half-written or tampered model can never be handed to llama-server.
 */
class Downloader(private val client: OkHttpClient) {

    suspend fun download(
        url: String, dest: File, expectedSize: Long, expectedSha256: String,
        onProgress: (done: Long, total: Long) -> Unit = { _, _ -> },
        bearerToken: String? = null,
    ): DownloadResult = withContext(Dispatchers.IO) {
        if (dest.exists() && dest.length() == expectedSize && sha256(dest).equals(expectedSha256, true)) {
            return@withContext DownloadResult.Done(dest)
        }
        val part = File(dest.path + ".part")
        part.parentFile?.mkdirs()
        var have = if (part.exists()) part.length() else 0L
        if (have > expectedSize) { part.delete(); have = 0 }

        if (have < expectedSize) {
            val req = Request.Builder().url(url).apply {
                if (have > 0) header("Range", "bytes=$have-")
                // Only Hugging Face itself ever sees the token (OkHttp also drops it on cross-host redirects).
                if (!bearerToken.isNullOrBlank() && url.startsWith("https://huggingface.co/")) header("Authorization", "Bearer $bearerToken")
            }.build()
            try {
                client.newCall(req).execute().use { resp ->
                    when {
                        resp.code == 206 -> Unit                                   // resuming
                        resp.code == 200 -> { have = 0; part.delete() }            // server ignored Range: start over
                        resp.code in 400..499 -> return@withContext DownloadResult.Failed("HTTP ${resp.code}", retryable = resp.code == 429 || resp.code == 408)
                        else -> return@withContext DownloadResult.Failed("HTTP ${resp.code}", retryable = true)
                    }
                    RandomAccessFile(part, "rw").use { out ->
                        out.seek(have)
                        val buf = ByteArray(256 * 1024)
                        resp.body.byteStream().use { input ->
                            while (true) {
                                coroutineContext.ensureActive()                    // cancellation leaves a valid .part to resume from
                                val n = input.read(buf)
                                if (n < 0) break
                                out.write(buf, 0, n)
                                have += n
                                onProgress(have, expectedSize)
                            }
                        }
                    }
                }
            } catch (e: IOException) {
                return@withContext DownloadResult.Failed("network: ${e.message}", retryable = true)
            }
        }

        if (part.length() != expectedSize) {
            // Short read: keep the .part so the next attempt resumes.
            return@withContext DownloadResult.Failed("incomplete: ${part.length()} of $expectedSize bytes", retryable = true)
        }
        if (!sha256(part).equals(expectedSha256, ignoreCase = true)) {
            part.delete()
            return@withContext DownloadResult.Failed("checksum mismatch; partial file discarded", retryable = false)
        }
        if (!part.renameTo(dest)) return@withContext DownloadResult.Failed("could not move file into place", retryable = false)
        DownloadResult.Done(dest)
    }

    companion object {
        fun sha256(f: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            f.inputStream().use { s -> val b = ByteArray(1 shl 20); while (true) { val n = s.read(b); if (n < 0) break; md.update(b, 0, n) } }
            return md.digest().joinToString("") { "%02x".format(it) }
        }
    }
}
