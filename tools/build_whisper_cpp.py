"""Build a pinned native CLI for distribution; never compile on the user's first launch."""
from __future__ import annotations
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "build" / "whisper-source"
COMMIT = "96ec4d9823e9d0211944172da35f9f29134af990"


def run(*args):
    subprocess.run([str(arg) for arg in args], check=True, cwd=ROOT)


def main():
    if not SOURCE.exists():
        run("git", "clone", "--depth", "1", "--branch", "v1.9.6",
            "https://github.com/ggml-org/whisper.cpp.git", SOURCE)
    actual = subprocess.check_output(["git", "-C", str(SOURCE), "rev-parse", "HEAD"], text=True).strip()
    if actual != COMMIT:
        raise SystemExit("Unexpected whisper.cpp source revision")
    variants = ["vulkan", "cpu"] if sys.platform == "win32" else ["metal"] if os.uname().machine == "arm64" else ["cpu"]
    for flavor in variants:
        build = ROOT / "build" / ("whisper-build-"+flavor)
        config = ["cmake", "-S", SOURCE, "-B", build, "-DCMAKE_BUILD_TYPE=Release",
                  "-DBUILD_SHARED_LIBS=OFF", "-DWHISPER_BUILD_TESTS=OFF", "-DWHISPER_BUILD_EXAMPLES=ON",
                  "-DGGML_NATIVE=OFF", "-DGGML_OPENMP=OFF", "-DGGML_VULKAN="+("ON" if flavor=="vulkan" else "OFF"),
                  "-DGGML_METAL="+("ON" if flavor=="metal" else "OFF"), "-DGGML_METAL_EMBED_LIBRARY=ON"]
        if sys.platform == "win32":
            config += ["-A", "x64", "-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded",
                       "-DGGML_AVX=OFF", "-DGGML_AVX2=OFF", "-DGGML_FMA=OFF", "-DGGML_F16C=OFF"]
        elif sys.platform == "darwin":
            config += ["-DCMAKE_OSX_DEPLOYMENT_TARGET=13.0"]
        run(*config)
        run("cmake", "--build", build, "--config", "Release", "--target", "whisper-cli", "--parallel", "3")
        name = "whisper-cli.exe" if sys.platform == "win32" else "whisper-cli"
        matches = list((build/"bin").rglob(name))
        if len(matches) != 1:
            raise SystemExit("Native CLI not found: " + flavor)
        destination = ROOT / "build" / "whisper-bundle" / flavor
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(matches[0], destination/name)
        for dll in matches[0].parent.glob("*.dll"):
            shutil.copy2(dll, destination/dll.name)
        if sys.platform == "darwin":
            run("codesign", "--force", "--sign", "-", destination/name)
    shutil.copy2(SOURCE/"LICENSE", ROOT/"build"/"whisper-bundle"/"LICENSE")
    sys.path.insert(0,str(ROOT))
    from kadrflow.whisper_cpp import download_model
    download_model("small", ROOT/"build"/"ggml-models")


if __name__ == "__main__":
    main()
