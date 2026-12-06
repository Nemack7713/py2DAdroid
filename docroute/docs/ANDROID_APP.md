# DocRoute Android app

The app is the vehicle for the whole project. You install it first; the model is downloaded afterwards, inside the app.

> **Status, read first.** The Python half (gateway, catalog rules, Obsidian export, thread host) is tested: 71 tests pass.
> The Kotlin/Gradle half has **never been compiled**: this environment has no Android SDK and no network for Gradle.
> Treat `android/` as a carefully written first draft. First action on your machine: `scripts/build_apk.sh`, then fix what the compiler finds.
> Nothing has run on a phone, against a real Qwen4-35B-A3B file, llama.cpp, or OpenRouter.

## Shape

```
Android app (Kotlin, Compose)                      repo root (single sources of truth)
 ├─ MainActivity / AppScreen / AppViewModel        ├─ src/docroute/      Python gateway  ──► Chaquopy srcDir
 ├─ SettingsStore (DataStore)                      ├─ catalog/models.json  model catalog ──► assets
 ├─ model/  ModelPlan · Downloader · DownloadWorker├─ docs-site/        generated docs   ──► assets
 ├─ gateway/ GatewayService · LlamaServer · PythonHost
 └─ export/ ObsidianExporter                       plugins/analysis/   optional, not bundled
        │
        ▼ Chaquopy: docroute.android_host.start(json)
   uvicorn on 127.0.0.1:8080 ──► group "local"  → llama-server on 127.0.0.1:8081 (child process)
                              └► group "openrouter" (fallback, optional)
```

Nothing is copied between Kotlin and Python. Gradle points Chaquopy at `src/` and copies `catalog/` and `docs-site/` into assets at build time, so there is one gateway, one catalog, one docs site.

## First run (the order you asked for)

1. Install the APK. It contains no model.
2. The app reads the device (RAM, free storage, page size) and applies `plan()` to the catalog entry.
3. **Download** (Wi-Fi only) → resumable, SHA-256 verified, renamed into place only when it matches.
4. Pick where the model runs: `local` (this phone), `lan` (another machine's llama-server), `cloud` (OpenRouter only).
5. **Start** → foreground service launches llama-server (local mode) and the gateway. OpenAI-compatible endpoint: `http://127.0.0.1:8080/v1`, loopback only.

## Your Hugging Face account and downloading each model

Section 1 of the app takes **your own Hugging Face access token** (a read-only token is enough; create it under your Hugging Face account settings). *Save & verify* asks Hugging Face who the token belongs to, so a typo shows up before any download. The token is encrypted with an Android Keystore key before it is stored (`SecretBox.kt`), is only ever sent to `huggingface.co`, and is dropped by OkHttp if a redirect leaves that host. The OpenRouter and Obsidian keys get the same encryption. Caveat: the Keystore key is hardware-backed on most phones but that is not guaranteed, and an uninstall or a lock-screen reset loses the key, so you re-enter the token.

Section 2 lists **every recommended model with its own button**; nothing downloads until you tap one. A row shows its RAM need, whether it fits, and a ★ on the one the app recommends (the best that fits). Tapping *Download* does, in order: (1) asks Hugging Face for the file's real size and SHA-256 with a HEAD request (using your token, so gated repos work); (2) re-checks free storage against that exact size; (3) queues a Wi-Fi-only, resumable download that is verified against that SHA-256. *Use* picks which installed model the gateway serves, *Delete* frees the storage. This replaces the `pin_model.py` step for normal use; the script remains for pinning on a PC.

If a repo is gated you must accept its licence on its Hugging Face page first; the app reports "access denied" otherwise. Not implemented: split (multi-part) GGUFs, which only matters for models above Hugging Face's ~50 GB file limit.

## Model choice: the app picks, or rejects

You asked for the best model that works, and if none does, for the app to say so. `catalog/models.json` is ordered best to smallest: Qwen3.5-9B, 4B, 2B, 0.8B (Q4_K_M, Unsloth builds). On launch the app measures total RAM and free storage and picks the **first one whose check passes**. If none pass it shows "Rejected" with the reason, the download stays disabled, and you can uninstall (or use LAN/cloud mode). The 35B entry is `auto: false`: never auto-picked.

The check is: weights = params × bits ÷ 8; RAM needed = weights × 1.10 + 4.0 GB (1.5 GB runtime/KV cache + about 2.5 GB for Android and other apps). That puts the 9B at about 10 GB (a 12 GB phone), the 4B at about 7 GB (an 8 GB phone), the 2B at about 5.4 GB and the 0.8B at about 4.6 GB. These match the rule-of-thumb picks in a search summary you shared (8 GB → 4B, 12 GB+ → 9B), but they are heuristics. Note a "12 GB" phone reports under 12 GB of usable total memory, so a marginal phone may land one tier lower than you expect.

What "works" can mean here is only partly decided by the check: it guarantees the file fits, not that it is fast or that llama-server loads it. If llama-server fails to start (missing binary, unsupported architecture), the gateway refuses to start and the notification says why.

Avoid the 2B if you can: a Reddit report and the same summary say Qwen3.5-2B can be slower than its size suggests on phones, because of the hybrid attention layers. The app still lists it as a fallback for 6 GB phones.

Also mentioned in your summary: a "Qwen 3.8 Flash Next" at ultra-low bit. I could not confirm that model exists, so it is not in the catalog.

**Pinning (now automatic).** I could read the file's SHA-256 from its Hugging Face page (`00fe7986…ef11a4`, via a page summary, so re-check it) but not its exact byte size: this environment cannot reach that host. Only the 4B URL was seen on a real Hugging Face page; the 9B/2B/0.8B URLs follow the same naming and are unverified, so `pin_model.py all` reports and skips any that don't exist. The app does this itself at download time (above). To pin from a PC instead, run:

```
python3 scripts/pin_model.py all
```

It reads `X-Linked-Size` and `X-Linked-ETag` from Hugging Face's own response and writes both into `catalog/models.json`. Nothing is downloaded. A wrong pin fails safe: the app discards the file on checksum mismatch.

Thinking is switched off by default for the local group (`chat_template_kwargs.enable_thinking=false`), because reasoning tokens are slow on a phone. That field name comes from a third-party model card, not from llama.cpp docs; confirm on your build, or override `extra_body`.

On Snapdragon: llama.cpp has a Hexagon NPU backend, and a late-November merge reportedly sped it up, but whether Qwen3.5's DeltaNet layers run on a phone NPU is unclear. Expect CPU speeds (the sources I found report roughly 8–18 tokens/s for the 2B–4B class on various hardware) and treat NPU/GPU as upside after a rebuild with the right flags.

## What came from the uploaded suite, and what changed

| Original (MCP_Android_LocalSuite_App) | Here | Why it changed |
|---|---|---|
| Obsidian export: raw folder path | `export/ObsidianExporter` via SAF folder picker (persisted URI) | Raw paths are blocked by scoped storage |
| Obsidian REST `PUT /vault/{path}`, no auth | `obsidian.py` with Bearer token + pinned PEM | Plugin requires `Authorization: Bearer`; its HTTPS port (27124) uses a self-signed cert, so verification is pinned, never disabled |
| "REST unreachable → file export" | Kept, but only for *unreachable/5xx*; a 401 is reported, not hidden | A silent fallback would mask a wrong key |
| Markdown report builder (Kotlin) | `obsidian.build_note` (Python) | Testable without a phone |
| Chaquopy embedding | Kept; `android_host.py` is the single entry | JSON in/out, no object marshalling |
| Resilient JSON parsing / clamped inputs | Clamped in `SettingsStore.update`; errors surfaced as text | The original's `parseJson` swallowed exceptions and returned null |
| Build/sign/install in PowerShell calling bash | `scripts/build_apk.sh`, `install_apk.sh` | One portable shell script; adds `zipalign -P 16` |
| `analysis.py` lottery scorer | `plugins/analysis/` (not bundled) | Unrelated to routing |
| Groovy, AGP 8.6, Kotlin 1.9.24, Compose BOM 2024.06 | Kotlin DSL, version catalog, AGP 9.2.1, Kotlin 2.3.10, BOM 2026.08.00 | See pins below |
| Serialization plugin never applied | Applied | `@Serializable` would not have compiled |
| Chaquopy plugin without a version | Pinned 17.2.0 in the catalog | Likely build break in the original |
| Main-thread work, state in `remember` | ViewModel + StateFlow + coroutines | |
| No notification channel, no foreground service | `GatewayService` (specialUse), `DownloadWorker` (dataSync) | Android 15 rules, below |

Dropped on purpose: the hard-coded vault path field and the in-activity networking.

## Android 15 and later: what the code does about it

- **Edge-to-edge** is enforced for apps targeting 35: `enableEdgeToEdge()` + `safeDrawingPadding()`.
- **dataSync foreground services** may run 6 h per 24 h, then `onTimeout` is called ([docs](https://developer.android.com/develop/background-work/services/fgs/timeout)). The downloader resumes from `.part` with a Range request, so a timeout pauses the download rather than losing it. How WorkManager reschedules after that timeout is not verified here; test with `adb shell am compat enable FGS_INTRODUCE_TIME_LIMITS dev.docroute.app`.
- **Gateway service** uses `specialUse` (needs the manifest `PROPERTY_SPECIAL_USE_FGS_SUBTYPE` text, included) because no predefined type fits. Play review may ask you to justify it.
- **16 KB pages**: Chaquopy 17.0+ supports them; prefer Python 3.13+ (set). Wheels built before October 2024 can fail to load. llama-server is linked with `max-page-size=16384`; verify with `llvm-readelf`.
- **Cleartext**: only `127.0.0.1`/`localhost` ([network_security_config.xml](../android/app/src/main/res/xml/network_security_config.xml)).
- Targeting API 35 is what you asked for. Newer platform releases exist (Android 17 is out); raising `targetSdk` is a separate, deliberate change.

## Version pins (checked 2026-12-05)

Confirmed from vendor pages: AGP 9.2 (April 2026, max API 37.0, built-in Kotlin, needs Gradle 9.1+); Kotlin 2.4.x is current stable and 2.3.10 is what AGP 9.2 depends on; Chaquopy 17.2.0 (October 2026; 17.0 supports AGP 9.0–9.4); Compose BOM 2026.08.00 (the 2026.11.01 BOM needs compileSdk 37.1, which AGP 9.2 doesn't support).
**Not confirmed** (marked `UNVERIFIED pin` in `libs.versions.toml`): activity-compose, lifecycle, WorkManager, DataStore, OkHttp, serialization-json, coroutines, documentfile. Bump to latest stable.
Open risk: whether Chaquopy 17.2.0 works with AGP 9's built-in Kotlin and new DSL is not something I could confirm. If sync fails, check Chaquopy's AGP 9 notes and, as a fallback, set `android.builtInKotlin=false` / `android.newDsl=false` and re-add the `kotlin-android` plugin (another project reports doing exactly that).

## llama-server on the phone

`scripts/build_llama_server.sh` cross-compiles it with the NDK; the result is packaged as `libllama-server.so` and started from `nativeLibraryDir`, the location a non-root app can still execute from. This is the common approach but is untested here. Alternatives that avoid bundling a binary: Termux (see [ANDROID.md](ANDROID.md)), or `lan` mode.
Not verified: that llama.cpp supports Qwen4's hybrid architecture, that prefix reuse works on it, and the reasoning-effort field name (`extra_body` in config stays empty until you know it).

## Security notes

The gateway binds loopback, so only apps on the same phone can reach it, and any of them can. Set `DOCROUTE_API_KEYS` if that matters. API keys and the Hugging Face token are Keystore-encrypted in DataStore (see above). `allowBackup` is off.

## Testing

`python -m pytest` (71 tests: gateway, catalog rules, thread host, Obsidian client against a fake vault). Kotlin unit tests (`ModelPlanTest`, `DownloaderTest`) are written, share vectors with Python, and have **not** been run: `cd android && ./gradlew :app:testDebugUnitTest`.
