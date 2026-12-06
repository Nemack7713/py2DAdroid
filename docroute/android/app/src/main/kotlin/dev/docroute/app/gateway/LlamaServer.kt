package dev.docroute.app.gateway

import android.content.Context
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Runs llama.cpp's llama-server as a child process. The binary is NOT in this repository: build it
 * with scripts/build_llama_server.sh and it is packaged as lib/arm64-v8a/libllama-server.so, which is
 * the one place a non-root app may exec from on current Android (see docs/ANDROID_APP.md).
 */
class LlamaServer(private val ctx: Context) {
    private var proc: Process? = null

    fun binary() = File(ctx.applicationInfo.nativeLibraryDir, "libllama-server.so")
    val running get() = proc?.isAlive == true

    /** Returns null on success, otherwise a message for the UI. */
    fun start(model: File, port: Int, contextTokens: Int): String? {
        if (running) return null
        val bin = binary()
        if (!bin.exists()) return "libllama-server.so is not bundled in this build (run scripts/build_llama_server.sh, then rebuild)"
        if (!model.exists()) return "model file missing: ${model.name}"
        val cmd = listOf(bin.path, "-m", model.path, "--host", "127.0.0.1", "--port", port.toString(), "-c", contextTokens.toString())
        proc = ProcessBuilder(cmd).redirectErrorStream(true)
            .redirectOutput(File(ctx.filesDir, "llama-server.log"))
            .apply { environment()["LD_LIBRARY_PATH"] = ctx.applicationInfo.nativeLibraryDir }
            .start()
        return if (waitHealthy(port)) null else { stop(); "llama-server did not become healthy (see llama-server.log)" }
    }

    private fun waitHealthy(port: Int, seconds: Int = 120): Boolean {
        val c = OkHttpClient.Builder().callTimeout(2, TimeUnit.SECONDS).build()
        repeat(seconds) {
            if (proc?.isAlive != true) return false
            runCatching { c.newCall(Request.Builder().url("http://127.0.0.1:$port/health").build()).execute().use { if (it.isSuccessful) return true } }
            Thread.sleep(1000)
        }
        return false
    }

    fun stop() { proc?.destroy(); proc = null }
}
