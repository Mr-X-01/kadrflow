"""Package the local YouTube runtime on each target OS; no end-user npm install."""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = "24.24.0"
REVISION = "26475e9d3665b972c4aeb83b4dbaafcf64b88438"
ARCHIVES = {
    "win-x64.zip": "97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc",
    "darwin-arm64.tar.gz": "a729e07b7a04780eaf657544ab0a6d6c25a64a06f835cbc4caf50d9fe4126e14",
    "darwin-x64.tar.gz": "584e8ea7a28ae61bd74d550c23883026b6febf7c0def35588a0ff62128875272",
}


def main():
    target = "win-x64.zip" if sys.platform == "win32" else (
        "darwin-arm64.tar.gz" if platform.machine() == "arm64" else "darwin-x64.tar.gz")
    name = f"node-v{NODE}-{target}"
    archive = ROOT/"build"/name
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        with urllib.request.urlopen(f"https://nodejs.org/dist/v{NODE}/{name}", timeout=120) as response:
            with archive.open("wb") as output:
                shutil.copyfileobj(response, output)
    with archive.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != ARCHIVES[target]:
            raise SystemExit("Node.js archive checksum mismatch")
    vendor = ROOT/"build"/"youtube-vendor"
    if vendor.exists():
        assert vendor.resolve().is_relative_to((ROOT/"build").resolve())
        shutil.rmtree(vendor)
    vendor.mkdir()
    folder = name.removesuffix(".zip").removesuffix(".tar.gz")
    toolchain = ROOT/"build"/"node-toolchain"
    npm_cli = toolchain/folder/("node_modules/npm/bin/npm-cli.js" if sys.platform == "win32"
                               else "lib/node_modules/npm/bin/npm-cli.js")
    if sys.platform == "win32":
        with zipfile.ZipFile(archive) as source:
            (vendor/"node.exe").write_bytes(source.read(folder+"/node.exe"))
            (vendor/"Node-LICENSE").write_bytes(source.read(folder+"/LICENSE"))
            if not npm_cli.is_file():
                source.extractall(toolchain)
    else:
        with tarfile.open(archive) as source:
            for entry, destination in (("bin/node", "node"), ("LICENSE", "Node-LICENSE")):
                with source.extractfile(folder+"/"+entry) as file:
                    (vendor/destination).write_bytes(file.read())
            if not npm_cli.is_file():
                source.extractall(toolchain, filter="data")
        (vendor/"node").chmod(0o755)
    source = ROOT/"build"/"bgutil-source"
    if not source.exists():
        subprocess.run(["git", "clone", "--depth", "1", "--branch", "2.0.2",
                        "https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git", str(source)], check=True)
    actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if actual != REVISION:
        raise SystemExit("Unexpected PO provider source revision")
    server = source/"server"
    env = dict(os.environ, PATH=str(vendor)+os.pathsep+os.environ.get("PATH", ""),
               npm_config_cache=str(ROOT/"build"/"npm-cache"))
    node = vendor/("node.exe" if sys.platform == "win32" else "node")
    def run(*args):
        subprocess.run([str(arg) for arg in args], cwd=server, env=env, check=True)
    run(node, npm_cli, "ci", "--ignore-scripts", "--no-audit", "--no-fund")
    # Only the required canvas native extension gets its upstream install script.
    run(node, npm_cli, "rebuild", "canvas", "--ignore-scripts=false", "--foreground-scripts")
    run(node, "node_modules/typescript/bin/tsc")
    run(node, npm_cli, "prune", "--omit=dev", "--ignore-scripts", "--no-audit", "--no-fund")
    shutil.copytree(server, vendor/"pot", ignore=shutil.ignore_patterns(".cache", "*.tsbuildinfo"))
    shutil.copy2(source/"LICENSE", vendor/"pot"/"LICENSE")
    (vendor/"VERSIONS.txt").write_text(f"Node.js {NODE}\nbgutil 2.0.2 {REVISION}\n", encoding="utf-8")
    output = ROOT/"desktop"/"vendor.tar.gz"
    with tarfile.open(output, "w:gz") as tar:
        for item in vendor.iterdir():
            tar.add(item, arcname=item.name)
    print("Packaged local YouTube runtime:", output.stat().st_size)


if __name__ == "__main__":
    main()
