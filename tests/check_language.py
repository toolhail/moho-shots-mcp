"""The scene format, without Moho. uv run tests/check_language.py"""
import json
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).parent.parent))
from mohokit import motion, recipes, shots
from mohokit.build import Builder
from mohokit.config import SCENES
from mohokit.lang import SceneError

PARTS = shots.parts()


def build(text, **more):
    return Builder(text, PARTS, **more).build()


def layer(text):
    return build("background none\n" + text)["layers"][0]


def fails(text, *expected):
    try:
        build(text)
    except SceneError as error:
        assert all(e in str(error) for e in expected), f"{error} lacks {expected}"
        return
    raise AssertionError(f"no error for: {text}")


# Every example and every part builds, and Moho's strict number types hold.
FLOATS = {"Val", "Vec2", "Vec3", "Color"}
def strict(v, where=""):
    if isinstance(v, dict):
        if v.get("type") in FLOATS and "val" in v:
            assert len(v["when"]) == len(v["val"]) == len(v["interp"]), where
            assert v["when"] == sorted(set(v["when"])), f"{where}: keys {v['when']}"
            for one in v["val"]:
                assert all(type(n) is float for n in (one.values() if isinstance(one, dict) else [one])), f"{where}: {one}"
        for k, x in v.items():
            strict(x, f"{where}/{k}")
    elif isinstance(v, list):
        for i, x in enumerate(v):
            strict(x, f"{where}/{i}")
for path in SCENES.glob("*.scene"):
    text = path.read_text(encoding="utf-8")
    assert shots.prompt(text), f"{path.name} has no prompt"
    strict(build(text), path.stem)
for name in [line.split("`")[1].split()[0] for line in shots.catalogue().splitlines() if line.startswith("- `")]:
    strict(build(name), name)

# Values, loops, conditions, parts.
assert len(layer("group g { for i in 0..4 { if (i % 2 == 0) { circle (i*0.1),0 0.1 } } }")["layers"]) == 3
g = layer('def pair gap=0.2 word="a" { circle 0,0 0.1 name {word}1 ; children }\npair gap=0.5 word="z" at 0.3,0 { box 0,0 1,1 }')
assert [c["name"] for c in g["layers"]] == ["z1", "box"] and g["transforms"]["translation"]["val"][0]["x"] == 0.3
assert layer("circle 0,0 0.1 name hair fill #f00")["name"] == "hair"
doc = Builder("let c = #f00\ncircle 0,0 1 fill c", changes={"c": "#0f0"}).build()
assert doc["layers"][-1]["mesh"]["shapes"][0]["style"]["fill_color"]["val"][0]["g"] == 1.0
assert build("seed 3\ncircle (rand(0,1)),0 0.1")["layers"] == build("seed 3\ncircle (rand(0,1)),0 0.1")["layers"]

# Keys land on the right frames, frame 0 stays the rest pose, and loops go back to the frame after the first key.
turn = layer("circle 0,0 0.1 turn 0s:0 1s:90 2s:0 linear loop")["transforms"]["rotation_z"]
assert turn["when"] == [0, 1, 25, 49] and turn["interp"][-1]["im"] == 5 and turn["interp"][-1]["v2"] == 2.0
bones = layer("rig r { bone a from 0,0 to 0,1 turn 1s:90 ; bone b from 0,1 to 1,1 parent a ; circle 0,0 1 bone b }")
assert bones["skeleton"]["bones"][1]["anim_pos"]["val"][0] == {"x": 1.0, "y": 0.0} or \
    abs(bones["skeleton"]["bones"][1]["anim_pos"]["val"][0]["x"] - 1) < 1e-9
assert bones["layers"][0]["parent_bone"] == 1
walk = layer("person { walk 1s travel }")
assert max(v["x"] for v in walk["layers"][0]["transforms"]["translation"]["val"]) > 0.5
mouths = motion.talk("Hi, mom.", 10, 24, ["closed", "ai", "mbp"], "closed")
assert set(mouths.values()) <= {"closed", "ai", "mbp"} and mouths[34] == "closed"

# Mistakes explain themselves.
fails("circle 0,0", "line 1", "radius")
fails("circel 0,0 1", "line 1", "circel")
fails("group g {\ncircle 0,0 1", "never closed")
fails("rig r { bone a from 0,0 to 1,1 ; circle 0,0 1 bone q }", "no bone 'q'", "a")
fails("circle 0,0 1 sway 5 1s turn 0s:0 1s:9", "group")
fails("let size = 3", "size")
fails("circle 0,0 1 fill notacolour", "colour")
fails("person { fly }", "fly")
fails('use "nothing.moho"', "nothing.moho")
fails("for i in 0..100000 { circle 0,0 1 }", "20000")
fails('circle (__import__("os").getcwd()),0 1', "can't work out")

# Saving: a readable zip, media copied beside it.
with TemporaryDirectory() as temp:
    Builder("script s { draw({{0,0},{1,1}}, {line={0,0,0}}) }").save(Path(temp) / "a.moho")
    assert json.loads(zipfile.ZipFile(Path(temp) / "a.moho").read("Project.mohoproj"))["version"] == 1040
    assert (Path(temp) / "media" / "s_0.lua").is_file()

# Requests find a fitting example.
for request, best in {"a woman strolls in the woods": "forest_walk", "make a talking teacher explain something": "talking_host",
                      "logo opening for my cafe": "logo_drop", "spaceship launch": "rocket", "chart of my sales": "bar_chart",
                      "a gull above the sea, looping gif": "seabird", "deep sea creature": "jellyfish", "city at night in the rain": "neon_rain"}.items():
    found = list(recipes.start(request)["examples"])
    assert best in found, f"{request}: {found}"
print("ok")
