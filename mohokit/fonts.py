"""Turns text into editable outlines using the fonts on this computer."""
import functools
import os
import sys
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTCollection, TTFont

from .lang import SceneError
from .shapes import Anchor, Contour


def folders():
    if sys.platform == "win32":
        return [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts"]
    return [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"]


@functools.lru_cache
def index():
    found = {}
    for folder in folders():
        for path in sorted(folder.glob("**/*")) if folder.is_dir() else []:
            if path.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                continue
            try:
                fonts = TTCollection(path, lazy=True).fonts if path.suffix.lower() == ".ttc" else [TTFont(path, lazy=True)]
                for i, f in enumerate(fonts):
                    family, style, full = (f["name"].getDebugName(n) for n in (1, 2, 4))
                    for name in {full, f"{family} {style}", family if (style or "").lower() in ("regular", "normal", "book") else None}:
                        if name:
                            found.setdefault(name.lower(), (path, i))
            except Exception:
                continue
    return found


@functools.lru_cache
def font(name):
    fonts = index()
    hit = fonts.get(name.lower()) or fonts.get(name.lower() + " regular")
    if not hit:
        close = sorted(n for n in fonts if name.lower().split()[0] in n)[:8]
        raise SceneError(f"font '{name}' is not installed" + (f". Close: {', '.join(close)}" if close else ""))
    path, i = hit
    return TTCollection(path).fonts[i] if path.suffix.lower() == ".ttc" else TTFont(path)


class Pen(BasePen):
    def __init__(self, glyphs, move):
        super().__init__(glyphs)
        self.out, self.move = [], move

    def _moveTo(self, p):
        p = self.move(p)
        self.out.append(Contour([Anchor(p, p, p)]))

    def _lineTo(self, p):
        p = self.move(p)
        self.out[-1].anchors.append(Anchor(p, p, p))

    def _curveToOne(self, a, b, c):
        a, b, c = map(self.move, (a, b, c))
        self.out[-1].anchors[-1].out = a
        self.out[-1].anchors.append(Anchor(c, b, c))

    def _closePath(self):
        anchors = self.out[-1].anchors
        if len(anchors) > 1 and abs(anchors[0].p[0] - anchors[-1].p[0]) + abs(anchors[0].p[1] - anchors[-1].p[1]) < 1e-7:
            anchors[0].into = anchors.pop().into


def layout(text, name, size, at, align="center", spacing=0.0, leading=1.2):
    """Return [(letter, contours)], with size as the height of a capital letter."""
    f = font(name)
    glyphs, cmap, metrics = f.getGlyphSet(), f.getBestCmap(), f["hmtx"]
    cap = getattr(f["OS/2"], "sCapHeight", 0) if "OS/2" in f else 0
    s = size / (cap or f["head"].unitsPerEm * 0.7)
    lines, out = text.split("\n"), []
    drop = size * leading * 1.35
    y = at[1] - size / 2 + drop * (len(lines) - 1) / 2
    for line in lines:
        names = [cmap.get(ord(c), ".notdef") for c in line]
        step = [metrics[n][0] * s + spacing * size for n in names]
        width = sum(step) - (spacing * size if step else 0)
        x = at[0] - {"left": 0, "center": width / 2, "right": width}[align]
        for c, n, w in zip(line, names, step):
            pen = Pen(glyphs, lambda p, x=x, y=y: (x + p[0] * s, y + p[1] * s))
            glyphs[n].draw(pen)
            contours = [k for k in pen.out if len(k.anchors) > 1]
            if contours:
                out.append((c, contours))
            x += w
        y -= drop
    return out
