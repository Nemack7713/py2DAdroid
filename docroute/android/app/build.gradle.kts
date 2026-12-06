plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.chaquopy)
}

// Shared single sources of truth live outside android/: the Python gateway, the model catalog,
// the generated docs site. They are wired in as Python sources / assets instead of being copied.
val repoRoot = rootDir.parentFile

android {
    namespace = "dev.docroute.app"
    compileSdk = 36                       // AGP 9.2 supports up to API 37.0
    defaultConfig {
        applicationId = "dev.docroute.app"
        minSdk = 26
        targetSdk = 35                    // Android 15, as requested. Play Store requires a newer target for new apps.
        versionCode = 1
        versionName = "0.2.0"
        ndk { abiFilters += "arm64-v8a" } // llama.cpp on phones is arm64; one ABI keeps the APK small
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    packaging {
        // llama-server is shipped as libllama-server.so and executed from nativeLibraryDir,
        // which requires the .so files to be extracted to disk rather than mmapped from the APK.
        jniLibs.useLegacyPackaging = true
    }
    sourceSets["main"].assets.srcDirs(
        layout.buildDirectory.dir("generated/docroute-assets"),
    )
    buildTypes {
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    testOptions { unitTests.isReturnDefaultValues = true }
}

chaquopy {
    defaultConfig {
        version = "3.13"                   // Chaquopy recommends 3.13+ for 16 KB-page devices
        pip {
            install("starlette")
            install("uvicorn")
            install("pyyaml")
        }
    }
    sourceSets { getByName("main") { srcDir(repoRoot.resolve("src")) } }
}

// Copy catalog + generated docs site into assets so the first launch can unpack them to filesDir.
val syncAssets by tasks.registering(Sync::class) {
    from(repoRoot.resolve("catalog")) { into("catalog") }
    from(repoRoot.resolve("docs-site")) { into("docs-site") }
    into(layout.buildDirectory.dir("generated/docroute-assets"))
}
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("Assets") }.configureEach { dependsOn(syncAssets) }

dependencies {
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.material3)
    implementation(libs.compose.tooling.preview)
    debugImplementation(libs.compose.tooling)
    implementation(libs.activity.compose)
    implementation(libs.lifecycle.runtime.compose)
    implementation(libs.lifecycle.viewmodel.compose)
    implementation(libs.work.runtime)
    implementation(libs.datastore)
    implementation(libs.documentfile)
    implementation(libs.okhttp)
    implementation(libs.serialization.json)
    implementation(libs.coroutines.android)

    testImplementation(libs.junit)
    testImplementation(libs.coroutines.test)
    testImplementation(libs.okhttp.mockwebserver)
}
