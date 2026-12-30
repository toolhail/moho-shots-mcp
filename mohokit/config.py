"""Where things are."""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENES, GUIDE, PARTS = ROOT / "scenes", ROOT / "guide", ROOT / "parts"
_out = os.environ.get("MOHO_SHOTS_OUT", "")
OUT = Path(_out) if _out and not _out.startswith("${") else Path.home() / "Moho Shots"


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


def local(text):
    """A path on this computer. Opening one on another computer makes Windows hand over the person's login hash."""
    text = str(text)
    flat = text.replace("/", "\\")
    if flat.startswith("\\\\") and os.environ.get("MOHO_SHOTS_NETWORK") != "1":
        raise ValueError(f"files on other computers are switched off: {text[:80]}. Copy the file here, or set MOHO_SHOTS_NETWORK=1")
    return Path(text).expanduser()


def trusted(path):
    """Projects in the shots folder, and those that came with Moho, may run their own scripts."""
    path, places = Path(path).resolve(), [OUT]
    try:
        places.append(moho().parent)
    except FileNotFoundError:
        pass
    return any(path.is_relative_to(p.resolve()) for p in places)


def safe_project(path, document=None):
    """Stop before Moho opens a project that would run a stranger's code or reach for another computer."""
    from .project import dangers, read_project
    lua_off = os.environ.get("MOHO_SHOTS_LUA") == "0"
    if trusted(path) and not lua_off:
        return path
    scripts, links = dangers(document or read_project(path))
    name = Path(path).name
    if links and not trusted(path) and os.environ.get("MOHO_SHOTS_NETWORK") != "1":
        raise ValueError(f"{name} links to files on other computers ({links[0][:80]}), so it was not opened")
    if scripts:
        raise ValueError(f"{name} contains Lua scripts ({', '.join(scripts[:3])}), which run on this computer when it is opened or rendered. " +
                         ("Lua is switched off here (MOHO_SHOTS_LUA=0)." if lua_off else
                          f"If the person knows and trusts where it came from, they can move its folder into {OUT}"))
    return path


def valid_name(name):
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,59}", name) or name.rstrip() != name:
        raise ValueError(f"'{name}' can't be a file name. Use letters, numbers, - and _")
    return name
