package dev.docroute.app

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

private val Context.store by preferencesDataStore("docroute_settings")

/**
 * The Hugging Face token, OpenRouter key and Obsidian key are encrypted with an Android Keystore key
 * (see SecretBox) before they reach DataStore. The plain values only exist in memory.
 */
data class Settings(
    val mode: String = "local",          // local | lan | cloud
    val lanHost: String = "",
    val openrouterSlug: String = "",
    val openrouterKey: String = "",
    val port: Int = 8080,
    val llamaPort: Int = 8081,
    val contextTokens: Int = 8192,
    val vaultTreeUri: String = "",
    val obsidianUrl: String = "",        // e.g. https://127.0.0.1:27124
    val obsidianKey: String = "",
    val obsidianCertPem: String = "",
    val obsidianPath: String = "DocRoute/Session.md",
    val hfToken: String = "",
    val activeModelId: String = "",     // which installed model the gateway serves; empty = best installed
)

class SettingsStore(private val ctx: Context) {
    private object K {
        val mode = stringPreferencesKey("mode"); val lanHost = stringPreferencesKey("lan_host")
        val slug = stringPreferencesKey("or_slug"); val orKey = stringPreferencesKey("or_key")
        val port = intPreferencesKey("port"); val llamaPort = intPreferencesKey("llama_port")
        val ctxTok = intPreferencesKey("ctx"); val tree = stringPreferencesKey("vault_tree")
        val oUrl = stringPreferencesKey("obs_url"); val oKey = stringPreferencesKey("obs_key")
        val oCert = stringPreferencesKey("obs_cert"); val oPath = stringPreferencesKey("obs_path")
        val hf = stringPreferencesKey("hf_token"); val active = stringPreferencesKey("active_model")
    }

    val flow: Flow<Settings> = ctx.store.data.map { p ->
        val d = Settings()
        Settings(
            p[K.mode] ?: d.mode, p[K.lanHost] ?: d.lanHost, p[K.slug] ?: d.openrouterSlug, SecretBox.open(p[K.orKey] ?: ""),
            p[K.port] ?: d.port, p[K.llamaPort] ?: d.llamaPort, p[K.ctxTok] ?: d.contextTokens,
            p[K.tree] ?: d.vaultTreeUri, p[K.oUrl] ?: d.obsidianUrl, SecretBox.open(p[K.oKey] ?: ""),
            p[K.oCert] ?: d.obsidianCertPem, p[K.oPath] ?: d.obsidianPath,
            SecretBox.open(p[K.hf] ?: ""), p[K.active] ?: d.activeModelId,
        )
    }

    suspend fun current() = flow.first()

    suspend fun update(s: Settings) = ctx.store.edit {
        it[K.mode] = s.mode; it[K.lanHost] = s.lanHost.trim(); it[K.slug] = s.openrouterSlug.trim(); it[K.orKey] = SecretBox.seal(s.openrouterKey.trim())
        it[K.port] = s.port.coerceIn(1024, 65535); it[K.llamaPort] = s.llamaPort.coerceIn(1024, 65535)
        it[K.ctxTok] = s.contextTokens.coerceIn(512, 1_048_576); it[K.tree] = s.vaultTreeUri
        it[K.oUrl] = s.obsidianUrl.trim(); it[K.oKey] = SecretBox.seal(s.obsidianKey.trim()); it[K.oCert] = s.obsidianCertPem; it[K.oPath] = s.obsidianPath.trim()
        it[K.hf] = SecretBox.seal(s.hfToken.trim()); it[K.active] = s.activeModelId
    }
}

/** The JSON docroute.android_host.start() expects. */
fun Settings.toGatewayJson(docsDir: String, servedAs: String): String = buildJsonObject {
    put("mode", mode); put("lan_host", lanHost); put("served_as", servedAs)
    put("openrouter_slug", openrouterSlug); put("openrouter_key", openrouterKey)
    put("port", port); put("llama_port", llamaPort); put("docs_dir", docsDir)
}.toString()
