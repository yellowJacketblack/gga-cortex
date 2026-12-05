import os, pathlib, sys
path = os.environ.get("GGA_HARNESS") or (
    pathlib.Path(".harness-path").read_text().strip() if pathlib.Path(".harness-path").exists() else None
)
if path:
    sys.path.insert(0, str(pathlib.Path(path).resolve()))
