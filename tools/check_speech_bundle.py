"""Verify native executables and GGML weights survive PyInstaller packaging."""
import sys
from pathlib import Path
root=Path(sys.argv[1])
assert root.is_dir(),root
names=list(root.rglob('whisper-cli.exe' if sys.platform=='win32' else 'whisper-cli'))
assert names, 'No native speech CLI in frozen application'
if sys.platform=='win32':
    assert any('cpu' in path.parts for path in names),names
    assert any('vulkan' in path.parts for path in names),names
models=list(root.rglob('ggml-small-q5_1.bin'))
assert any(path.stat().st_size>100_000_000 for path in models),'GGML weights missing'
print({'native_helpers':[str(path.relative_to(root)) for path in names],
       'ggml_models':[str(path.relative_to(root)) for path in models]})
