# analysis plugin (from MCP_Android_LocalSuite_App)

`analysis.py` is the only file carried over unchanged from the uploaded suite: a seeded candidate
generator and scorer (`sample_candidates`, `score`, `run_analysis`). It has nothing to do with
routing, so it is **not** bundled into the app and not part of the gateway. It is kept here as a
worked example of what a Chaquopy-run Python plugin looks like. To bundle it, add
`srcDir(rootDir.parentFile.resolve("plugins/analysis"))` to the `chaquopy.sourceSets` block in
`android/app/build.gradle.kts`.
