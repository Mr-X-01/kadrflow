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


def vulkan_components(sdk: Path):
    """Recent SDK tool archives omit headers/import libs; build matching official components."""
    prefix = ROOT/"build"/"vulkan-components"
    for name, revision in (("Vulkan-Headers","6802bb4733b63ed5efd3adb308a6c885ef180ea1"),
                           ("SPIRV-Headers","496543121ce6419f23d6fa5d7194ba66c36212d2"),
                           ("Vulkan-Loader","fa218055ff4948b159f31d43f800c808a13d51df")):
        source = ROOT/"build"/name
        build = ROOT/"build"/(name+"-build")
        if not source.exists():
            run("git","clone","--depth","1","--branch","vulkan-sdk-1.4.363.0",
                f"https://github.com/KhronosGroup/{name}.git",source)
        actual = subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()
        if actual != revision:
            raise SystemExit("Unexpected Vulkan component revision: "+name)
        run("cmake","-S",source,"-B",build,"-A","x64",f"-DCMAKE_INSTALL_PREFIX={prefix}",
            f"-DCMAKE_PREFIX_PATH={prefix}","-DBUILD_TESTS=OFF","-DLOADER_CODEGEN=OFF","-DBUILD_WERROR=OFF")
        if name == "Vulkan-Loader":
            run("cmake","--build",build,"--config","Release","--target","vulkan","--parallel","3")
        run("cmake","--install",build,"--config","Release")
    return prefix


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
            if flavor == "vulkan":
                sdk = Path(os.environ.get("RUNNER_TEMP", str(ROOT/"build"))) / "vulkan-sdk"
                if not sdk.is_dir():
                    sdk = Path(os.environ["VULKAN_SDK"])
                headers = list(sdk.rglob("vulkan.h"))
                libraries = [path for path in sdk.rglob("vulkan-1.lib") if '32' not in path.parent.name and 'x86' not in str(path.parent).lower()]
                compilers = [path for path in sdk.rglob("glslc.exe") if '32' not in path.parent.name]
                if compilers:
                    components = vulkan_components(sdk)
                    headers = list(components.rglob("vulkan.h"))
                    libraries = list(components.rglob("vulkan-1.lib"))
                    config += [f"-DCMAKE_PREFIX_PATH={components}"]
                if not headers or not libraries or not compilers:
                    raise SystemExit(f"Incomplete Vulkan SDK: headers={headers}, libraries={libraries}, compilers={compilers}")
                config += [f"-DVulkan_INCLUDE_DIR={headers[0].parent.parent}",
                           f"-DVulkan_LIBRARY={libraries[0]}", f"-DVulkan_GLSLC_EXECUTABLE={compilers[0]}"]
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
        if flavor == "vulkan":
            component_root = ROOT/"build"/"vulkan-components"
            for dll in component_root.rglob("vulkan-1.dll"):
                shutil.copy2(dll,destination/dll.name)
            for name in ("Vulkan-Headers","SPIRV-Headers","Vulkan-Loader"):
                source = ROOT/"build"/name
                for license_file in source.glob("LICENSE*"):
                    if license_file.is_file():
                        shutil.copy2(license_file,destination/(name+"-"+license_file.name))
                    elif license_file.is_dir():
                        shutil.copytree(license_file,destination/(name+"-"+license_file.name),dirs_exist_ok=True)
        if sys.platform == "darwin":
            run("codesign", "--force", "--sign", "-", destination/name)
    shutil.copy2(SOURCE/"LICENSE", ROOT/"build"/"whisper-bundle"/"LICENSE")
    sys.path.insert(0,str(ROOT))
    from kadrflow.whisper_cpp import download_model
    download_model("small", ROOT/"build"/"ggml-models")


if __name__ == "__main__":
    main()
