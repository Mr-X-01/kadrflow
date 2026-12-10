"""Start the packaged Node/PO helper and verify its local protocol, without YouTube traffic."""
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from desktop import main as desktop
from yt_dlp.dependencies import yt_dlp_ejs

assert yt_dlp_ejs, "YouTube challenge solver Python package is missing"
with tempfile.TemporaryDirectory(prefix="youtube-smoke-", dir=ROOT/"build") as tmp:
    data = Path(tmp)
    vendor = data/"vendor"
    desktop._extract_vendor(ROOT/"desktop"/"vendor.tar.gz", vendor)
    assert desktop._vendor_ready(vendor)
    with (data/"provider.log").open("w", encoding="utf-8") as log:
        process = desktop.start_pot_provider(data, vendor, log)
        try:
            if process is None:
                raise RuntimeError((data/"provider.log").read_text(encoding="utf-8"))
            with urllib.request.urlopen(os.environ["KADRFLOW_POT_URL"]+"/ping", timeout=5) as response:
                info = json.load(response)
            assert info["version"] == "2.0.2", info
            print({"node": "bundled", "provider": info, "ejs": True})
        finally:
            if process:
                process.terminate()
                process.wait(timeout=10)
