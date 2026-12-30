"""Pack the one-click install file for MCP apps. python bundle.py [output]"""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
PARTS = ["manifest.json", "pyproject.toml", "uv.lock", "server.py", "LICENSE", "README.md",
         "mohokit", "scenes", "parts", "guide"]
version = json.loads((ROOT / "manifest.json").read_text())["version"]
out = Path(sys.argv[1] if len(sys.argv) > 1 else f"moho-shots-mcp-{version}.mcpb")
files = sorted(f for part in PARTS for f in ([ROOT / part] if (ROOT / part).is_file() else (ROOT / part).rglob("*"))
               if f.is_file() and "__pycache__" not in f.parts)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
    for file in files:
        entry = zipfile.ZipInfo(file.relative_to(ROOT).as_posix(), (2026, 1, 1, 0, 0, 0))
        entry.compress_type = zipfile.ZIP_DEFLATED
        bundle.writestr(entry, file.read_bytes())
print(out, hashlib.sha256(out.read_bytes()).hexdigest())
