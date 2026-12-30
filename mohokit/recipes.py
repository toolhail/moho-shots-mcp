"""Finds the examples and guide pages closest to a plain-language request."""
import math
import re

from . import shots
from .config import GUIDE

SAME = [s.split() for s in (
    "person character man woman boy girl kid hero people human guy figure", "walk run jump wave dance idle move cycle stroll jog",
    "talk speak say says speech lip sync mouth dialogue host presenter explain interview", "face head portrait eyes blink expression closeup bust",
    "bird fly flying wings butterfly bee dragon bat", "animal dog cat fox fish horse creature monster pet",
    "smoke fire explosion bang blast burn flame campfire spark", "rain snow storm weather wind fog leaves",
    "forest tree hills nature landscape park garden meadow mountain outdoor", "city street building town house road car traffic skyline",
    "night dark moon stars evening", "space rocket spaceship launch blast liftoff planet galaxy astronaut moon ufo alien", "day morning sunset sun sunrise dusk evening",
    "logo title text type typography words kinetic intro lettering brand", "chart graph infographic explainer diagram data icon",
    "camera parallax pan zoom dolly multiplane depth", "rig bones skeleton arm leg joint bend",
    "morph transform turn into shape liquid blob squash stretch", "water sea ocean wave river underwater bubbles boat",
    "neon glow light lighting shadow shade mood", "watercolor watercolour paint painted painting storybook", "heavy big fat weight monster beast troll bear giant elephant tail",
    "sketch pencil handdrawn boil crayon texture paper cutout ink",
    "script code generative procedural pattern spiral math wave", "loop seamless gif sticker emoji", "machine robot gear mechanical factory")]
STOP = set("a an the of on in at to and or with for from by is it its that this into over my me i want make create some very no like".split())


def words(text: str) -> list[str]:
    return [w.rstrip("s") if len(w) > 4 else w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP]


def rank(request: str, documents: dict[str, str]) -> list[tuple[float, str]]:
    asked = {w: 1.0 for w in words(request)}
    for group in SAME:
        near = {w.rstrip("s") if len(w) > 4 else w for w in group}
        if near & set(asked):
            for word in near:
                asked.setdefault(word, 0.35)
    bags = {name: set(words(text)) for name, text in documents.items()}
    seen = {w: sum(w in bag for bag in bags.values()) for w in asked}
    score = {name: sum(weight * math.log(1 + len(bags) / seen[w]) for w, weight in asked.items() if w in bag)
             for name, bag in bags.items()}
    return sorted(((round(s, 2), n) for n, s in score.items()), reverse=True)


def start(request: str, examples: int = 2) -> dict:
    sources = {n: p.read_text(encoding="utf-8") for n, p in shots.files().items()}
    prompts = {n: shots.prompt(t) for n, t in sources.items()}
    ranked = [n for _, n in rank(request, {n: f"{n} {p}" for n, p in prompts.items()})]
    pages = {p.stem: p.read_text(encoding="utf-8") for p in GUIDE.glob("*.md") if p.stem != "language"}
    page = rank(request, {n: n + " " + t[:900] for n, t in pages.items()})[:1]
    guide = [n for score, n in page if score > 0]
    return {"language": (GUIDE / "language.md").read_text(encoding="utf-8"), "examples": {n: sources[n] for n in ranked[:examples]},
            "guide": {n: pages[n] for n in guide}, "other_examples": {n: prompts[n] for n in ranked[examples:]},
            "other_guides": [n for n in pages if n not in guide]}
