"""The heavy walk, measured from the saved keys: planted feet may not slide or sink, joints may not snap. No Moho needed."""
import itertools
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mohokit.build import Builder  # noqa: E402

RIG = """length 5s
rig a at -1,-0.8 scale {scale} {{
  bone hip from 0,0.42 to 0,0.55
  bone tail1 from -0.1,0.4 to -0.3,0.4 parent hip
  bone tail2 from -0.3,0.4 to -0.5,0.4 parent tail1
  bone thigh_l from 0.1,0.42 to 0.13,0.24 parent hip
  bone shin_l from 0.13,0.24 to 0.1,0.075 parent thigh_l
  bone foot_l from 0.1,0.075 to 0.27,0.03 parent shin_l
  bone thigh_r from -0.02,0.42 to 0.01,0.24 parent hip
  bone shin_r from 0.01,0.24 to -0.02,0.075 parent thigh_r
  bone foot_r from -0.02,0.075 to 0.15,0.03 parent shin_r
  lumber {period}s {start} travel stride {stride}
  circle 0,0.5 0.1 bone hip
}}"""


def value(channel, frame):
    held = channel["val"][0]
    for when, v in zip(channel["when"], channel["val"]):
        if when <= frame:
            held = v
    return held


def seek(layers):
    for one in layers:
        found = one if one["type"] == "BoneLayer" else seek(one.get("layers", []))
        if found:
            return found


bad = 0
for scale, period, start, stride in itertools.product((0.5, 1, 1.6), (1, 1.4, 2), ("", "from 1s"), (0.3, 0.62)):
    rig = seek(Builder(RIG.format(scale=scale, period=period, start=start, stride=stride)).build()["layers"])
    bones, move, size = {b["name"]: b for b in rig["skeleton"]["bones"]}, rig["transforms"]["translation"], value(rig["transforms"]["scale"], 0)["x"]
    listed = list(bones.values())

    def place(name, f):
        b = bones[name]
        p, a = value(b["anim_pos"], f), value(b["anim_angle"], f)
        if b["parent"] < 0:
            return p["x"], p["y"], a
        x, y, t = place(listed[b["parent"]]["name"], f)
        return x + p["x"] * math.cos(t) - p["y"] * math.sin(t), y + p["x"] * math.sin(t) + p["y"] * math.cos(t), t + a
    slide, sunk, snap, flat = 0, 0, 0, 0
    for side in "lr":
        before = None
        for f in range(1, 120):
            x, y, a = place(f"foot_{side}", f)
            now = (value(move, f)["x"] + x * size, y * size, a)
            if before:
                if abs(now[2] - before[2]) < 1e-3 and abs(y - 0.075) < 0.004:
                    slide, flat = max(slide, abs(now[0] - before[0]) * 360), flat + 1
                snap = max(snap, *(abs(math.degrees(value(bones[f"{k}_{side}"]["anim_angle"], f) - value(bones[f"{k}_{side}"]["anim_angle"], f - 1))) for k in ("thigh", "shin")))
            before, sunk = now, max(sunk, 0.075 - y)
    good = slide < 0.5 and sunk < 0.012 and snap < 40 and flat > 15
    bad += not good
    if not good:
        print(f"FAIL scale {scale} period {period} {start or 'steady'} stride {stride}: slide {slide:.2f} px, sunk {sunk:.3f}, turn {snap:.0f} deg a frame, {flat} flat")
print("all good" if not bad else f"{bad} of 36 walks have a problem")
sys.exit(bool(bad))
