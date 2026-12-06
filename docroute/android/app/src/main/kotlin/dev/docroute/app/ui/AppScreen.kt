package dev.docroute.app.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import dev.docroute.app.AppViewModel
import dev.docroute.app.Settings
import dev.docroute.app.model.Verdict
import kotlinx.coroutines.delay

private fun Verdict.text() = when (this) {
    Verdict.Ok -> "fits this phone"
    Verdict.Unpinned -> "no verified download yet"
    Verdict.TooLittleRam -> "too big for this phone's RAM"
    Verdict.NoSpace -> "not enough free storage"
}

@Composable
fun AppScreen(vm: AppViewModel) {
    val ui by vm.ui.collectAsState()
    var draft by remember(ui.settings) { mutableStateOf(ui.settings) }
    val ctx = LocalContext.current
    val pickVault = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            ctx.contentResolver.takePersistableUriPermission(uri, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION or android.content.Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            draft = draft.copy(vaultTreeUri = uri.toString())
        }
    }
    LaunchedEffect(Unit) { while (true) { vm.pollGateway(); vm.rebuild(); delay(3000) } }

    MaterialTheme(colorScheme = darkColorScheme()) {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.safeDrawingPadding().padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("DocRoute", style = MaterialTheme.typography.headlineMedium)

                Text("1 · Hugging Face account", style = MaterialTheme.typography.titleMedium)
                Text("Your own access token (read permission). It is encrypted on this phone and sent only to huggingface.co.")
                OutlinedTextField(
                    value = draft.hfToken, onValueChange = { draft = draft.copy(hfToken = it) }, label = { Text("Access token (hf_…)") },
                    singleLine = true, visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.saveSettings(draft); vm.verifyToken(draft.hfToken) }) { Text("Save & verify") }
                }
                if (ui.hfStatus.isNotBlank()) Text(ui.hfStatus)

                Text("2 · Models", style = MaterialTheme.typography.titleMedium)
                val d = ui.device
                if (d != null) Text("This phone: RAM %.1f GB · free %.1f GB · page size %d KB · %s".format(d.ramGb, d.freeBytes / 1e9, d.pageSizeBytes / 1024, d.abi))
                if (!ui.anyFits) Text("Rejected: none of the models fit this phone. Uninstall, or use LAN/cloud mode below.")
                ui.rows.forEach { row ->
                    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(row.model.display + if (row.recommended) "  ★ recommended" else "", style = MaterialTheme.typography.titleSmall)
                        Text("needs about %.1f GB RAM · %s".format(row.model.needsRamGb, row.verdict.text()))
                        if (row.note.isNotBlank()) Text(row.note)
                        when {
                            row.downloadPct != null -> {
                                LinearProgressIndicator(progress = { row.downloadPct / 100f }, modifier = Modifier.fillMaxWidth())
                                OutlinedButton(onClick = { vm.pause(row.model.id) }) { Text("Pause") }
                            }
                            row.installed -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                if (row.active) Button(onClick = {}) { Text("In use") } else OutlinedButton(onClick = { vm.use(row.model.id) }) { Text("Use") }
                                OutlinedButton(onClick = { vm.delete(row.model.id) }) { Text("Delete") }
                            }
                            else -> Button(onClick = { vm.download(row.model.id) }, enabled = row.verdict == Verdict.Ok) { Text("Download (Wi-Fi only)") }
                        }
                    }
                }

                Text("3 · Where the model runs", style = MaterialTheme.typography.titleMedium)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("local", "lan", "cloud").forEach { m ->
                        if (draft.mode == m) Button(onClick = {}) { Text(m) } else OutlinedButton(onClick = { draft = draft.copy(mode = m) }) { Text(m) }
                    }
                }
                if (draft.mode == "lan") Field("LAN host (IP or name)", draft.lanHost) { draft = draft.copy(lanHost = it) }
                Field("OpenRouter model id (fallback; optional)", draft.openrouterSlug) { draft = draft.copy(openrouterSlug = it) }
                Field("OpenRouter API key", draft.openrouterKey) { draft = draft.copy(openrouterKey = it) }

                Text("4 · Gateway", style = MaterialTheme.typography.titleMedium)
                Text(ui.gatewayJson.ifBlank { "not running" })
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.saveSettings(draft); vm.startGateway() }) { Text("Start") }
                    OutlinedButton(onClick = vm::stopGateway) { Text("Stop") }
                }
                Text("OpenAI-compatible at http://127.0.0.1:${draft.port}/v1 — loopback only.")

                Text("5 · Export to Obsidian", style = MaterialTheme.typography.titleMedium)
                Field("REST URL (https://127.0.0.1:27124)", draft.obsidianUrl) { draft = draft.copy(obsidianUrl = it) }
                Field("REST API key", draft.obsidianKey) { draft = draft.copy(obsidianKey = it) }
                Field("Plugin certificate (PEM)", draft.obsidianCertPem) { draft = draft.copy(obsidianCertPem = it) }
                Field("Note path in vault", draft.obsidianPath) { draft = draft.copy(obsidianPath = it) }
                OutlinedButton(onClick = { pickVault.launch(null) }) { Text(if (draft.vaultTreeUri.isBlank()) "Choose fallback vault folder" else "Vault folder chosen") }
                Button(onClick = { vm.saveSettings(draft); vm.exportReport() }) { Text("Export report") }
                if (ui.message.isNotBlank()) Text(ui.message)
            }
        }
    }
}

@Composable
private fun Field(label: String, value: String, onChange: (String) -> Unit) =
    OutlinedTextField(value = value, onValueChange = onChange, label = { Text(label) }, singleLine = true, modifier = Modifier.fillMaxWidth())
