"""Hostile and broken input: nothing may hang, crash, leave its folder, reach the network or run a stranger's code. No Moho needed."""
import json
import os
import random
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

HOME = tempfile.TemporaryDirectory(prefix="moho_shots_test_")
os.environ["MOHO_SHOTS_DEBUG"] = "1"      # show crashes that people would see as a message
os.environ["MOHO_SHOTS_OUT"] = str(Path(HOME.name) / "out")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mohokit import config, project, shots  # noqa: E402
from mohokit.build import Builder  # noqa: E402
from mohokit.lang import SceneError  # noqa: E402

FINE = (SceneError, ValueError, OSError)
failed = []


def attempt(work, limit):
    """Run with a time limit. Returns 'ok', 'refused: ...', 'CRASH: ...' or 'HANG'."""
    said = ["HANG"]
    def go():
        try:
            work()
            said[0] = "ok"
        except FINE as error:
            said[0] = f"refused: {error}"
        except BaseException as error:
            said[0] = f"CRASH: {type(error).__name__}: {error}"
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(limit)
    return said[0]


def check(title, work, want, limit=8):
    said = attempt(work, limit)
    good = said.startswith(want)
    print("ok  " if good else "FAIL", title, "->", said[:110].replace("\n", " "))
    if not good:
        failed.append(title)


def scene(text, folder=None):
    return lambda: Builder(text, shots.parts(), folder or HOME.name).save(Path(HOME.name) / "t" / "t.moho")


def stranger(name, layer):
    path = Path(HOME.name) / name
    base = {"type": "GroupLayer", "name": "x", "transforms": {}, "visible": True, "layers": []}
    data = {"project_data": {"width": 100, "height": 100, "fps": 24, "start_frame": 1, "end_frame": 2}, "layers": [{**base, **layer}]}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Project.mohoproj", json.dumps(data))
    return path


# too much of something
check("endless loop", scene("for i in 0..99999999999 { circle 0,0 1 }"), "refused")
check("infinite loop bound", scene("for i in 0..(10.0**64*10.0**64*10.0**64*10.0**64*10.0**64) { circle 0,0 1 }"), "refused")
check("nested loops", scene("for i in 0..5000 { for j in 0..5000 { circle 0,0 1 } }"), "refused")
check("deep brackets", scene("circle 0,0 " + "(" * 5000 + "1" + ")" * 5000), "refused")
check("deep blocks", scene("group {\n" * 3000 + "circle 0,0 1\n" + "}\n" * 3000), "refused")
check("huge power", scene("circle 0,0 (9**9**9**9)"), "refused")
check("part that calls itself", scene("def a { a ; a }\na"), "refused")
check("infinite size", scene("circle 0,0 (exp(700)*exp(700))"), "refused")
check("giant watercolor", scene("watercolor quality 4 { for i in 0..400 { box 0,0 19,19 fill #f00 } }"), "refused")
check("very fine mesh", scene("rig a { bone b from 0,0 to 0,1 ; watercolor flex b mesh 0.0001 { box 0,0 2,2 fill #f00 } }"), "refused")
check("zero mesh", scene("rig a { bone b from 0,0 to 0,1 ; watercolor flex b mesh 0 { box 0,0 2,2 fill #f00 } }"), "refused")
check("blank lines in prompt search", lambda: shots.prompt("\n" * 300_000 + "x"), "ok", 3)
check("spaces in prompt search", lambda: shots.prompt('prompt "a' + " " * 200_000 + "b"), "ok", 3)
check("long word", scene("circle 0,0 " + "a" * 200_000), "refused")
check("many quotes", scene('note "' + '\\"' * 100_000), "refused")
check("long layer name", scene("rig a { bone b from 0,0 to 0,1 ; watercolor " + "n" * 400 + " flex b { circle 0,0 0.2 fill #f00 } }"), "ok")

# names and places
for bad in ("../x", "..", "a/b", "a\\b", "C:x", "CON", "nul", "com1", "a.b", "", " a", "a ", "x" * 99, "-r"):
    check(f"shot name {bad[:12]!r}", lambda bad=bad: shots.make(bad, "circle 0,0 1"), "refused")
for link in (r"\\\\evil.example\\s\\a.png", "//evil.example/s/a.png", r"\\\\?\\UNC\\evil\\s\\a.png"):
    for line in (f'image "{link}"', f'use "{link}"', f'sound "{link}"', f'circle 0,0 1 picture "{link}"'):
        check(f"network link: {line[:34]}", scene(line), "refused: line 1: files on other", 3)
check("network project", lambda: shots.project(r"\\evil.example\s\a.moho"), "refused: files on other", 3)
Path(HOME.name, "secret.txt").write_text("password")
check("sound that is no sound", scene('circle 0,0 1\nsound "secret.txt"'), "refused")

# projects from strangers
lua = stranger("lua.moho", {"layer_script_path": "media/evil.lua", "layer_script_fileref": {"relativeTo": "Project", "path": "media/evil.lua"}})
net = stranger("net.moho", {"type": "ImageLayer", "image_path": "//evil.example/s/a.png", "image_fileref": {"relativeTo": "Absolute", "path": "//evil.example/s/a.png"}})
odd = stranger("odd.moho", {"image_path": 5, "transforms": None, "name": None})
check("use a project with Lua", scene(f'use "{lua.as_posix()}"'), "refused")
check("use a project with network links", scene(f'use "{net.as_posix()}"'), "refused")
check("render a project with Lua", lambda: config.safe_project(lua), "refused")
check("render a project with network links", lambda: config.safe_project(net), "refused")
check("sounds with network links", lambda: project.sounds(project.read_project(net), net.parent), "ok", 3)
check("outline of a broken project", lambda: project.outline(project.read_project(odd)), "refused")
Path(HOME.name, "junk.moho").write_bytes(b"PK\x03\x04junk")
check("junk project", lambda: project.read_project(Path(HOME.name, "junk.moho")), "refused")
with zipfile.ZipFile(Path(HOME.name, "deep.moho"), "w") as z:
    z.writestr("Project.mohoproj", "[" * 200_000)
check("deeply nested project", lambda: project.read_project(Path(HOME.name, "deep.moho")), "refused")

# a person's own edits survive a rebuild
shots.make("mine", "circle 0,0 1 fill #f00")
mine = config.OUT / "mine" / "mine.moho"
mine.write_bytes(mine.read_bytes() + b"edited by hand")
os.utime(mine, (time.time() + 60, time.time() + 60))
shots.make("mine", "circle 0,0 1 fill #0f0")
kept = [p for p in mine.parent.glob("*.moho") if p.read_bytes().endswith(b"edited by hand")]
check("hand edits are kept", lambda: None if kept else (_ for _ in ()).throw(RuntimeError("lost")), "ok")
if os.name == "nt":
    for folder in ("p", "q"):
        Path(HOME.name, folder).mkdir()
    from PIL import Image
    Image.new("RGB", (4, 4), "red").save(Path(HOME.name, "p", "A.png"))
    Image.new("RGB", (4, 4), "blue").save(Path(HOME.name, "q", "a.png"))
    Builder('image "p/A.png"\nimage "q/a.png"', (), HOME.name).save(Path(HOME.name) / "two" / "two.moho")
    check("two pictures, same name", lambda: None if len(list(Path(HOME.name, "two", "media").iterdir())) == 2 else (_ for _ in ()).throw(RuntimeError("one overwrote the other")), "ok")

# random damage to working scenes: every outcome must be a result or a clear message
MINI = """length 2s
let paint = #c40
rig a at 0,-0.8 scale 1.1 {
  bone hip from 0,0.4 to 0,0.5
  bone tail from -0.1,0.4 to -0.3,0.4 parent hip
  for s in 0 1 { bone thigh_{s} from 0,0.4 to 0.02,0.2 parent hip }
  bone thigh_l from 0,0.4 to 0.02,0.2 parent hip
  bone shin_l from 0.02,0.2 to 0,0.07 parent thigh_l
  bone foot_l from 0,0.07 to 0.14,0.03 parent shin_l
  bone thigh_r from 0,0.4 to 0.02,0.2 parent hip
  bone shin_r from 0.02,0.2 to 0,0.07 parent thigh_r
  bone foot_r from 0,0.07 to 0.14,0.03 parent shin_r
  lumber 1.4s from 0.5s travel stride 0.5
  watercolor leg flex thigh_l,shin_l quality 0.2 mesh 0.1 defocus 1 { limb 0,0.4 0,0.1 0.1 0.08 blend paint #842 90 soft 3 edge 0.1 ; circle 0,0.2 0.05 fill #fff strength 0.5 soft 9 inside dry 0.2 }
}
"""
rng, began, tried, crashes = random.Random(int(os.environ.get("SEED", 7))), time.time(), 0, {}
texts = [p.read_text(encoding="utf-8") for p in config.SCENES.glob("*.scene") if "watercolor" not in p.read_text(encoding="utf-8")] + [MINI] * 6
bits = ["{", "}", "(", ")", '"', ";", ":", "0s:", "-1", "0", "999999", "loop", "flex", "bone", "#12", "~out", ",", "1,2,3", "s", "{i}", "nan", "''", "\\", "!", "in", "for", "let x = 1", "é", "0..5"]
while time.time() - began < 20:
    words = rng.choice(texts).split(" ")
    for _ in range(rng.randint(1, 4)):
        i = rng.randrange(len(words))
        way = rng.random()
        if way < 0.3:
            del words[i]
        elif way < 0.7:
            words[i] = rng.choice(bits)
        else:
            words.insert(i, rng.choice(words))
    text, tried = " ".join(words), tried + 1
    try:
        json.dumps(Builder(text, shots.parts(), HOME.name).build(), allow_nan=False)
    except FINE:
        pass
    except Exception as error:
        import traceback
        spot = traceback.extract_tb(error.__traceback__)[-1]
        crashes.setdefault(f"{type(error).__name__} at {Path(spot.filename).name}:{spot.lineno}", (str(error), text))
print(f"{tried} damaged scenes tried")
for where, (error, _) in crashes.items():
    failed.append(where)
    print("FAIL", where, error[:100])
if "--save" in sys.argv and crashes:
    Path(sys.argv[-1]).write_text(json.dumps({k: v[1] for k, v in crashes.items()}), encoding="utf-8")

print("all good" if not failed else f"{len(failed)} problems")
sys.stdout.flush()
os._exit(bool(failed))      # a hanging check must not keep this alive
