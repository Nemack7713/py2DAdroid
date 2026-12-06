package dev.docroute.app.gateway

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import androidx.core.app.NotificationCompat
import dev.docroute.app.R
import dev.docroute.app.SettingsStore
import dev.docroute.app.model.Catalog
import dev.docroute.app.model.DownloadWorker
import dev.docroute.app.toGatewayJson
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.io.File

/** Keeps the gateway (and, in local mode, llama-server) alive while the user has it switched on. */
class GatewayService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val llama by lazy { LlamaServer(this) }

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) { shutdown(); return START_NOT_STICKY }
        startForeground(NOTIF_ID, notification("Starting…"), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        scope.launch {
            val s = SettingsStore(this@GatewayService).current()
            var served = "qwen3.5-4b"
            if (s.mode == "local") {
                val model = Catalog.parse(File(filesDir, "catalog/models.json").readText()).models
                    .let { all ->
                        val installed = all.filter { DownloadWorker.modelFile(this@GatewayService, it).exists() }
                        installed.firstOrNull { it.id == s.activeModelId } ?: installed.firstOrNull { it.auto }
                    }
                if (model == null) {
                    lastError = "No model installed: download one first, or switch to LAN/cloud mode"
                    note(lastError!!); return@launch   // refuse to start rather than run a gateway with nothing behind it
                }
                served = model.servedAs
                llama.start(DownloadWorker.modelFile(this@GatewayService, model), s.llamaPort, s.contextTokens)?.let {
                    lastError = it; note("Inference server failed: $it"); llama.stop(); return@launch
                }
            }
            val st = PythonHost.start(this@GatewayService, s.toGatewayJson(File(filesDir, "docs-site").path, served))
            note(st)
        }
        return START_NOT_STICKY // a user-visible service: do not silently restart after being killed
    }

    private fun shutdown() {
        PythonHost.stop(this); llama.stop(); scope.cancel()
        stopForeground(STOP_FOREGROUND_REMOVE); stopSelf()
    }

    override fun onDestroy() { llama.stop(); super.onDestroy() }

    private fun note(text: String) =
        getSystemService(NotificationManager::class.java).notify(NOTIF_ID, notification(text))

    private fun notification(text: String): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, getString(R.string.notif_channel_gateway), NotificationManager.IMPORTANCE_LOW))
        return NotificationCompat.Builder(this, CHANNEL).setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle("DocRoute gateway").setContentText(text).setOngoing(true).build()
    }

    companion object {
        const val ACTION_STOP = "dev.docroute.app.STOP"
        private const val CHANNEL = "gateway"
        private const val NOTIF_ID = 1002
        @Volatile var lastError: String? = null
        fun start(ctx: Context) = ctx.startForegroundService(Intent(ctx, GatewayService::class.java))
        fun stop(ctx: Context) { ctx.startService(Intent(ctx, GatewayService::class.java).setAction(ACTION_STOP)) }
    }
}
