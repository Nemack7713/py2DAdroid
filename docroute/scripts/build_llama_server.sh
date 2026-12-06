#!/usr/bin/env bash
# Cross-compile llama.cpp's llama-server for Android arm64 and drop it where Gradle packages it
# as lib/arm64-v8a/libllama-server.so. Needs: Android NDK (ANDROID_NDK), cmake, git, ninja.
# UNTESTED in the authoring environment (no NDK there). Flags follow llama.cpp's docs/android.md
# and its Android CI job; check that file for your llama.cpp revision before relying on them.
set -euo pipefail
: "${ANDROID_NDK:?set ANDROID_NDK to your NDK directory}"
SRC="${LLAMA_SRC:-$(pwd)/build/llama.cpp}"
OUT="$(cd "$(dirname "$0")/.." && pwd)/android/app/src/main/jniLibs/arm64-v8a"
[ -d "$SRC/.git" ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp "$SRC"
cmake -S "$SRC" -B "$SRC/build-android" -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 \
  -DGGML_NATIVE=OFF -DGGML_CPU_ARM_ARCH=armv8.5-a+fp16+i8mm \
  -DGGML_OPENMP=OFF -DLLAMA_OPENSSL=OFF -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_EXE_LINKER_FLAGS="-Wl,-z,max-page-size=16384"   # 16 KB-page devices (Android 15+)
cmake --build "$SRC/build-android" --target llama-server -j"$(nproc)"
mkdir -p "$OUT"
cp "$SRC/build-android/bin/llama-server" "$OUT/libllama-server.so"
# Shared libs the server links against (libllama, libggml*) must sit next to it.
find "$SRC/build-android/bin" -name '*.so' -exec cp {} "$OUT/" \;
echo "wrote $OUT/libllama-server.so"
echo "verify alignment:  llvm-readelf -lW $OUT/libllama-server.so | grep LOAD   (Align should be 0x4000)"
