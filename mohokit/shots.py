"""Finished shots on disk: the scene text next to the Moho project it builds."""
import re
from pathlib import Path

from .build import Builder
from .config import OUT, PARTS, SCENES, valid_name


def parts():
    return [(p.stem, p.read_text(encoding="utf-8")) for p in sorted(PARTS.glob("*.scene"))]


def catalogue():
    """The ready-made parts, as they can be typed, with the comment above each."""
    lines = []
    for name, source in parts():
        lines.append(f"## {name}")
        rows = source.splitlines()
        for i, row in enumerate(rows):
            if row.startswith("def "):
                note = []
                while i and rows[i - 1].startswith("//"):
                    i -= 1
                    note.insert(0, rows[i].lstrip("/ "))
                lines.append(f"- `{row[4:].rstrip(' {')}`" + (f": {' '.join(note)}" if note else ""))
    return "\n".join(lines)


def files():
    """Name -> scene file. The person's own shots win over the examples."""
    found = {p.stem: p for p in sorted(SCENES.glob("*.scene"))}
    found |= {p.stem: p for p in sorted(OUT.glob("*/*.scene")) if p.parent.name == p.stem}
    return found


def source(name):
    known = files()
    if name not in known:
        raise ValueError(f"no shot '{name}'. There are: {', '.join(known)}")
    return known[name].read_text(encoding="utf-8")


def prompt(text):
    m = re.search(r'^\s*prompt\s+"?(.*?)"?\s*$', text, re.M)
    return m[1] if m else ""


def project(name):
    """A shot name, or a path to any .moho file, to the project's path."""
    path = Path(name).expanduser()
    if path.suffix.lower() == ".moho":
        if not path.is_file():
            raise ValueError(f"{path} does not exist")
        return path.resolve()
    path = OUT / valid_name(name) / f"{name}.moho"
    if not path.is_file():
        if name in files():
            make(name, source(name))
        else:
            source(name)
    return path


def make(name, text, changes=None, target=None):
    """Build and save. Returns the builder, for its length and controls."""
    folder = OUT / valid_name(name)
    builder = Builder(text, parts(), folder, changes=changes)
    path = target or folder / f"{name}.moho"
    builder.save(path)
    if target is None:
        (folder / f"{name}.scene").write_text(text, encoding="utf-8")
    return builder
