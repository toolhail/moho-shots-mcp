"""Finished shots on disk: the scene text next to the Moho project it builds."""
import shutil
import time
from pathlib import Path

from .build import Builder
from .config import OUT, PARTS, SCENES, local, valid_name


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
    for line in text.splitlines():
        word, _, said = line.strip().partition(" ")
        if word == "prompt":
            return said.strip().strip('"')
    return ""


def project(name):
    """A shot name, or a path to any .moho file, to the project's path."""
    path = local(name)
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
    path, text_file = target or folder / f"{name}.moho", folder / f"{name}.scene"
    if target is None and path.is_file() and text_file.is_file() and path.stat().st_mtime > text_file.stat().st_mtime + 2:
        # Someone worked on this project in Moho since it was made: keep their version beside the new one.
        shutil.copy2(path, folder / f"{name} edited {time.strftime('%Y-%m-%d %H%M%S')}.moho")
    builder.save(path)
    if target is None:
        text_file.write_text(text, encoding="utf-8")
    return builder
