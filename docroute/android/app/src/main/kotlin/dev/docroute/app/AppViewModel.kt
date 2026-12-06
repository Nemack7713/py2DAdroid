package dev.docroute.app

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.workDataOf
import dev.docroute.app.export.ObsidianExporter
import dev.docroute.app.gateway.GatewayService
import dev.docroute.app.gateway.PythonHost
import dev.docroute.app.model.Catalog
import dev.docroute.app.model.CatalogModel
import dev.docroute.app.model.DeviceInfo
import dev.docroute.app.model.DeviceProbe
import dev.docroute.app.model.DownloadWorker
import dev.docroute.app.model.HfClient
import dev.docroute.app.model.PinResult
import dev.docroute.app.model.Pins
import dev.docroute.app.model.TokenCheck
import dev.docroute.app.model.Verdict
import dev.docroute.app.model.bestFit
import dev.docroute.app.model.fits
import dev.docroute.app.model.withPin
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File

/** One row per catalog model: what it needs, whether this phone can take it, and where its download stands. */
data class ModelRow(
    val model: CatalogModel,
    val verdict: Verdict,
    val installed: Boolean,
    val recommended: Boolean,
    val active: Boolean,
    val downloadPct: Int? = null,   // non-null while queued/running
    val note: String = "",          // last error / hint for this row
)

data class UiState(
    val device: DeviceInfo? = null,
    val rows: List<ModelRow> = emptyList(),
    val anyFits: Boolean = true,
    val hfStatus: String = "",
    val gatewayJson: String = "",
    val message: String = "",
    val settings: Settings = Settings(),
)

class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val ctx get() = getApplication<Application>()
    private val store = SettingsStore(ctx)
    private val hf = HfClient()
    private val _ui = MutableStateFlow(UiState())
    val ui: StateFlow<UiState> = _ui.asStateFlow()

    private var catalog: List<CatalogModel> = emptyList()
    private val rowNotes = java.util.concurrent.ConcurrentHashMap<String, String>()   // written from main + IO threads
    private val progress = java.util.concurrent.ConcurrentHashMap<String, Int>()

    init {
        viewModelScope.launch(Dispatchers.IO) {
            Assets.sync(ctx)
            catalog = Catalog.parse(File(ctx.filesDir, "catalog/models.json").readText()).models
            rebuild()
        }
        viewModelScope.launch { store.flow.collect { s -> _ui.update { it.copy(settings = s) }; rebuild() } }
        viewModelScope.launch {
            WorkManager.getInstance(ctx).getWorkInfosByTagFlow(DownloadWorker.TAG).collect { infos ->
                progress.clear()
                for (w in infos) {
                    val id = w.tags.firstOrNull { it.startsWith("model:") }?.removePrefix("model:") ?: continue
                    when (w.state) {
                        WorkInfo.State.RUNNING, WorkInfo.State.ENQUEUED -> {
                            val total = w.progress.getLong("total", 0)
                            progress[id] = if (total > 0) (w.progress.getLong("done", 0) * 100 / total).toInt() else 0
                            if (w.state == WorkInfo.State.ENQUEUED) rowNotes[id] = "Waiting for Wi-Fi / retrying"
                        }
                        WorkInfo.State.FAILED -> rowNotes[id] = "Failed: " + (w.outputData.getString("error") ?: "unknown")
                        WorkInfo.State.SUCCEEDED -> rowNotes.remove(id)
                        else -> Unit
                    }
                }
                rebuild()
            }
        }
    }

    /** Recompute every row from disk + device + settings. Cheap; called after anything changes. */
    fun rebuild() = viewModelScope.launch(Dispatchers.IO) {
        if (catalog.isEmpty()) return@launch
        val s = _ui.value.settings
        val dev = DeviceProbe.read(ctx)
        val pins = Pins.load(ctx)
        val models = catalog.map { it.withPin(pins[it.id]) }
        fun file(m: CatalogModel) = DownloadWorker.modelFile(ctx, m)
        fun partial(m: CatalogModel) = File(file(m).path + ".part").takeIf { it.exists() }?.length() ?: 0L
        val (best, bestVerdict) = bestFit(models, dev.ramGb, dev.freeBytes, ::partial)
        val installedIds = models.filter { file(it).exists() }.map { it.id }
        val activeId = s.activeModelId.takeIf { it in installedIds } ?: models.firstOrNull { it.auto && it.id in installedIds }?.id
        val rows = models.map { m ->
            ModelRow(
                model = m, verdict = fits(m, dev.ramGb, dev.freeBytes, partial(m)),
                installed = m.id in installedIds, recommended = bestVerdict == Verdict.Ok && m.id == best.id,
                active = m.id == activeId, downloadPct = progress[m.id], note = rowNotes[m.id].orEmpty(),
            )
        }
        _ui.update { it.copy(device = dev, rows = rows, anyFits = rows.any { r -> r.model.auto && r.verdict == Verdict.Ok } || installedIds.isNotEmpty()) }
    }

    fun saveSettings(s: Settings) = viewModelScope.launch { store.update(s) }

    /** Check the Hugging Face token now, so a typo shows up before a multi-GB download. */
    fun verifyToken(token: String) = viewModelScope.launch {
        _ui.update { it.copy(hfStatus = "Checking…") }
        val msg = when (val r = hf.whoami(token)) {
            is TokenCheck.Valid -> "Signed in to Hugging Face as ${r.user}"
            TokenCheck.Invalid -> "Hugging Face rejected this token (empty, mistyped, expired, or lacks read access)"
            is TokenCheck.Unreachable -> "Could not reach Hugging Face: ${r.why}"
        }
        _ui.update { it.copy(hfStatus = msg) }
    }

    /**
     * "Download" on one row: ask Hugging Face for the file's real size and checksum (with the user's token,
     * so gated repos work), remember them, then queue the download. Nothing is fetched until the user taps.
     */
    fun download(id: String) = viewModelScope.launch(Dispatchers.IO) {
        val row = _ui.value.rows.firstOrNull { it.model.id == id } ?: return@launch
        if (row.verdict != Verdict.Ok) return@launch               // the UI disables the button too; this is the real guard
        if (row.model.url.contains("REPLACE_")) { note(id, "No download URL for this model in the catalog"); return@launch }
        var m = row.model
        if (!m.pinned) {
            note(id, "Verifying with Hugging Face…")
            when (val r = hf.pin(m, _ui.value.settings.hfToken)) {
                is PinResult.Ok -> { Pins.put(ctx, m.id, r.pin); m = m.withPin(r.pin) }
                PinResult.Denied -> return@launch note(id, "Hugging Face denied access. Add a valid token above, and accept this model's licence on its Hugging Face page if it is gated.")
                PinResult.NotFound -> return@launch note(id, "Not found on Hugging Face (the catalog URL for this model is wrong)")
                is PinResult.Failed -> return@launch note(id, "Could not verify: ${r.why}")
            }
        }
        // Re-check storage against the now-exact size before queueing.
        val dev = DeviceProbe.read(ctx)
        if (fits(m, dev.ramGb, dev.freeBytes) != Verdict.Ok) { rebuild(); return@launch note(id, "Not enough space for ${m.sizeBytes / 1_000_000} MB") }
        note(id, "")
        val req = OneTimeWorkRequestBuilder<DownloadWorker>()
            .setInputData(workDataOf(DownloadWorker.KEY_MODEL to id))
            .addTag(DownloadWorker.TAG).addTag("model:$id")
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.UNMETERED).build()) // multi-GB: Wi-Fi only
            .build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(DownloadWorker.workName(id), ExistingWorkPolicy.KEEP, req)
    }

    fun pause(id: String) { WorkManager.getInstance(ctx).cancelUniqueWork(DownloadWorker.workName(id)); progress.remove(id); rebuild() }

    fun delete(id: String) = viewModelScope.launch(Dispatchers.IO) {
        val m = catalog.firstOrNull { it.id == id } ?: return@launch
        val f = DownloadWorker.modelFile(ctx, m)
        f.delete(); File(f.path + ".part").delete()
        if (_ui.value.settings.activeModelId == id) store.update(_ui.value.settings.copy(activeModelId = ""))
        rebuild()
    }

    fun use(id: String) = viewModelScope.launch { store.update(_ui.value.settings.copy(activeModelId = id)) }

    private fun note(id: String, text: String) { if (text.isEmpty()) rowNotes.remove(id) else rowNotes[id] = text; rebuild() }

    fun startGateway() = GatewayService.start(ctx)
    fun stopGateway() = GatewayService.stop(ctx)

    fun pollGateway() = viewModelScope.launch(Dispatchers.IO) {
        val j = runCatching { PythonHost.status(ctx) }.getOrDefault("")
        _ui.update { it.copy(gatewayJson = j) }
    }

    fun exportReport() = viewModelScope.launch(Dispatchers.IO) {
        val s = _ui.value.settings
        val msg = ObsidianExporter(ctx).export(s, "http://127.0.0.1:${s.port}")
        _ui.update { it.copy(message = msg) }
    }
}
