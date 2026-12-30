"""Where things are."""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENES, GUIDE, PARTS = ROOT / "scenes", ROOT / "guide", ROOT / "parts"
OUT = Path(os.environ.get("MOHO_SHOTS_OUT") or Path.home() / "Moho Shots")


def moho():
    """The Moho program, from MOHO_SHOTS_APP or the usual install folders."""
    given = os.environ.get("MOHO_SHOTS_APP", "")
    if given and not given.startswith("${"):
        path = Path(given)
        path = path / "Moho.exe" if path.is_dir() and sys.platform == "win32" else path
        if path.is_file():
            return path
        raise FileNotFoundError(f"MOHO_SHOTS_APP points to {given}, which is not there")
    if sys.platform == "win32":
        roots = [Path(os.environ.get(v, "C:/Program Files")) for v in ("ProgramFiles", "ProgramFiles(x86)")]
        found = [p for r in roots for p in r.glob("*/Moho*.exe") if re.fullmatch(r"moho( pro)?( \d+)?", p.stem.lower())]
    else:
        found = [p for p in Path("/Applications").glob("**/Moho*.app/Contents/MacOS/Moho*")]
    if not found:
        raise FileNotFoundError("Moho was not found. Install Moho Pro 13.5 or newer, or set MOHO_SHOTS_APP to the program's path")
    return sorted(found)[0]


def valid_name(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,59}", name) or name.rstrip() != name:
        raise ValueError(f"'{name}' can't be a file name. Use letters, numbers, - and _")
    return name
