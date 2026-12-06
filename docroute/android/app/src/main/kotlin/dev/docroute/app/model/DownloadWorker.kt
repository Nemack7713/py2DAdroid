package dev.docroute.app.model

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.ServiceInfo
import androidx.core.app.NotificationCompat
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ForegroundInfo
import androidx.work.WorkerParameters
import dev.docroute.app.R
import dev.docroute.app.SettingsStore
import okhttp3.OkHttpClient
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Downloads the model after install. Runs as a dataSync foreground service, which Android 15
 * limits to 6 h per 24 h. That is survivable by design: the download resumes, so a timeout
 * stops the worker and "Resume" continues from the .part file.
 */
class DownloadWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result {
        val model = Catalog.parse(File(applicationContext.filesDir, "catalog/models.json").readText())
            .models.firstOrNull { it.id == inputData.getString(KEY_MODEL) }
            ?.withPin(Pins.load(applicationContext)[inputData.getString(KEY_MODEL)])
            ?: return Result.failure(msg("unknown model"))
        if (!model.pinned) return Result.failure(msg("size/checksum not verified with Hugging Face yet"))
        val token = SettingsStore(applicationContext).current().hfToken

        setForeground(foreground(model.display, 0))
        val client = OkHttpClient.Builder().readTimeout(60, TimeUnit.SECONDS).build()
        var lastPct = -1
        val r = Downloader(client).download(
            model.url, modelFile(applicationContext, model), model.sizeBytes, model.sha256,
            bearerToken = token,
            onProgress = { done, total ->
            val pct = (done * 100 / total).toInt()
            if (pct != lastPct) { lastPct = pct; setProgressAsync(Data.Builder().putLong("done", done).putLong("total", total).build()) }
            },
        )
        return when (r) {
            is DownloadResult.Done -> Result.success()
            is DownloadResult.Failed -> if (r.retryable) Result.retry() else Result.failure(msg(r.message))
        }
    }

    private fun msg(m: String) = Data.Builder().putString("error", m).build()

    private fun foreground(title: String, pct: Int): ForegroundInfo {
        val nm = applicationContext.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, applicationContext.getString(R.string.notif_channel_download), NotificationManager.IMPORTANCE_LOW))
        val n = NotificationCompat.Builder(applicationContext, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download).setContentTitle(title)
            .setContentText("Downloading model").setProgress(100, pct, pct == 0).setOngoing(true).build()
        return ForegroundInfo(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
    }

    companion object {
        const val KEY_MODEL = "model"
        const val TAG = "model-download"
        fun workName(id: String) = "model-download-$id"
        private const val CHANNEL = "download"
        private const val NOTIF_ID = 1001
        fun modelFile(ctx: Context, m: CatalogModel) = File(File(ctx.filesDir, "models"), m.filename)
    }
}
