"""Ready-made performances for rigs with standard bone names, and mouth shapes for speech."""
import math

from .lang import Time, Word

BODY = ["hip", "spine", "head", "arm_l", "fore_l", "arm_r", "fore_r", "thigh_l", "shin_l", "foot_l", "thigh_r", "shin_r", "foot_r"]
# Degrees from the rest pose at eight moments of a step cycle, for a figure facing right. The other side runs half a cycle later.
WALK = {"thigh": (25, 22, 5, -10, -24, -16, 10, 27), "shin": (-4, -18, -6, -4, -18, -48, -56, -22), "foot": (14, 0, 0, -4, -22, -24, -4, 12),
        "arm": (-24, -22, -8, 8, 24, 20, 6, -12), "fore": (12, 14, 18, 26, 34, 32, 24, 16),
        "hip": (-0.02, -0.045, -0.01, 0.015), "spine": (-3, -4, -3, -2), "head": (1, 3, 1, 0)}
RUN = {"thigh": (32, 14, -14, -32, -22, 14, 50, 52), "shin": (-22, -42, -18, -22, -78, -112, -88, -36), "foot": (8, 0, -10, -32, -30, -14, 0, 8),
       "arm": (-46, -32, -4, 24, 42, 30, 2, -32), "fore": (72, 72, 76, 84, 92, 88, 80, 74),
       "hip": (-0.03, -0.075, 0.03, 0.05), "spine": (-13, -15, -13, -11), "head": (8, 9, 8, 6)}
ACTIONS = {"walk", "run", "wave", "idle", "jump", "nod", "point"}


def key(frame, value, ease=1, v1=0.1, v2=0.5):
    return (frame, value, {"im": ease, "v1": float(v1), "v2": float(v2), "in": 1, "h": 0, "s": False, "t": 0})


def need(bones, names, action):
    missing = [n for n in names if n not in bones]
    if missing:
        raise ValueError(f"'{action}' needs bones named {', '.join(missing)}")


def add(bone, slot, keys, start, stop, action):
    old = [k for k in bone[slot] if not start <= k[0] <= stop]
    bone[slot] = sorted(old + keys, key=lambda k: k[0])


def act(action, a, bones, b):
    """Write the action's keys into the bones. Returns keys for moving the whole rig, if it travels."""
    period, start, stop, travel, side = None, 1, b.end, False, "r"
    while a:
        v = a.next()
        if v == "from":
            start = b.frame(a.time())
        elif v == "to":
            stop = b.frame(a.time())
        elif v == "travel":
            travel = True
        elif v in ("left", "right"):
            side = v[0]
        elif isinstance(v, (Time, float, int)):
            period = b.frames(v if isinstance(v, Time) else Time(float(v), False))
        else:
            raise ValueError(f"'{action}' takes a time, from, to, left, right or travel, not '{v}'")
    if stop <= start:
        raise ValueError(f"'{action}' ends before it starts")
    if action in ("walk", "run"):
        return _steps(action, period or b.frames(Time(1.0 if action == "walk" else 0.6, True)), start, stop, travel, bones, b)
    if travel:
        raise ValueError("only walk and run can travel")
    put = lambda name, slot, keys: add(bones[name], slot, [k for k in keys if k[0] <= stop], start, stop, action)
    if action == "wave":
        need(bones, [f"arm_{side}", f"fore_{side}"], action)
        s, t = (1 if side == "r" else -1), period or b.frames(Time(0.5, True))
        up = start + b.frames(Time(0.3, True))
        put(f"arm_{side}", "turn", [key(start, 0), key(up, 120 * s), key(stop - (up - start), 120 * s), key(stop, 0)])
        put(f"fore_{side}", "turn", [key(start, 0)] + [key(f, (55 if i % 2 else 10) * s) for i, f in
            enumerate(range(up, max(up + 1, stop - (up - start)), max(2, t // 2)))] + [key(stop, 0)])
    elif action == "idle":
        need(bones, ["spine", "head"], action)
        t = period or b.frames(Time(2.4, True))
        for name, amount, lag in (("spine", 1.2, 0), ("head", -1.8, t // 6), ("arm_l", 2, t // 8), ("arm_r", -2, t // 8)):
            if name in bones:
                put(name, "turn", [key(start, 0)] + [key(f, amount * (1 if i % 2 == 0 else -1)) for i, f in enumerate(range(start + lag + t // 4, stop + 1, t // 2))])
    elif action == "nod":
        need(bones, ["head"], action)
        t = period or b.frames(Time(0.5, True))
        put("head", "turn", [key(f, 0 if i % 2 == 0 else -14) for i, f in enumerate(range(start, stop + 1, max(2, t // 2)))])
    elif action == "point":
        need(bones, [f"arm_{side}", f"fore_{side}"], action)
        n = b.frames(Time(0.25, True))
        put(f"arm_{side}", "turn", [key(start, 0), key(start + n // 2, -15), key(start + n, 92), key(start + n + n // 2, 84), key(stop, 84)])
        put(f"fore_{side}", "turn", [key(start, 0), key(start + n // 2, 40), key(start + n, 2), key(stop, 2)])
    elif action == "jump":
        need(bones, ["hip", "thigh_l", "thigh_r", "shin_l", "shin_r"], action)
        leg = bones["thigh_l"]["length"] + bones["shin_l"]["length"]
        end = min(stop, start + (period or b.frames(Time(1.1, True))))
        at = lambda k: start + round((end - start) * k)
        moments = (0, 0.22, 0.36, 0.58, 0.8, 0.88, 1)
        drop = lambda deg: -leg * (1 - math.cos(math.radians(deg)))
        put("hip", "shift", [key(at(m), (0, y)) for m, y in zip(moments, (0, drop(42), 0.12 * leg, 0.75 * leg, 0, drop(38), 0))])
        for s in "lr":
            put(f"thigh_{s}", "turn", [key(at(m), v) for m, v in zip(moments, (0, 42, -6, 34, 4, 38, 0))])
            put(f"shin_{s}", "turn", [key(at(m), v) for m, v in zip(moments, (0, -84, 0, -62, -6, -76, 0))])
            if f"foot_{s}" in bones:
                put(f"foot_{s}", "turn", [key(at(m), v) for m, v in zip(moments, (0, 42, -38, -20, 4, 38, 0))])
            if f"arm_{s}" in bones:
                put(f"arm_{s}", "turn", [key(at(m), v) for m, v in zip(moments, (0, -50, 130, 110, 30, -20, 0))])
        if "spine" in bones:
            put("spine", "turn", [key(at(m), v) for m, v in zip(moments, (0, -22, 2, -6, 0, -18, 0))])


def _steps(action, period, start, stop, travel, bones, b):
    need(bones, ["hip", "thigh_l", "shin_l", "thigh_r", "shin_r"], action)
    table = WALK if action == "walk" else RUN
    if period < 8:
        raise ValueError(f"one {action} cycle needs at least 8 frames")
    leg = bones["thigh_l"]["length"] + bones["shin_l"]["length"]
    whole = start == 1 and stop >= b.end
    count = math.ceil((stop - start) / period * 8) + 1
    def lay(name, slot, values, turn, make=lambda v: v):
        n = len(values) if len(values) == 8 else 8
        cycle = [values[(i + turn) % len(values)] for i in range(n)]
        if whole:
            keys = [key(start + round(i * period / 8), make(cycle[i % 8])) for i in range(9)]
            keys[-1] = key(keys[-1][0], keys[-1][1], 5, -1, start + 1)
        else:
            keys = [key(start + round(i * period / 8), make(cycle[i % 8])) for i in range(count) if start + round(i * period / 8) <= stop]
        add(bones[name], slot, keys, start, stop, action)
    for part in ("thigh", "shin", "foot", "arm", "fore"):
        for side, turn in (("r", 0), ("l", 4)):
            if f"{part}_{side}" in bones:
                lay(f"{part}_{side}", "turn", table[part], turn)
    lay("hip", "shift", table["hip"], 0, lambda v: (0.0, v * leg))
    for part in ("spine", "head"):
        if part in bones:
            lay(part, "turn", table[part], 0)
    if not travel:
        return None
    # Two steps a cycle; a run also covers ground in the air.
    stride = 2 * leg * (math.sin(math.radians(25)) + math.sin(math.radians(24))) * (1.0 if action == "walk" else 1.75)
    keys = [key(1, (0.0, 0.0), 0)] if start > 1 else []
    return keys + [key(start, (0.0, 0.0), 0), key(stop, (stride * (stop - start) / period, 0.0), 0)]


SOUNDS = [("th", "l"), ("sh", "etc"), ("ch", "etc"), ("oo", "u"), ("ee", "e"), ("ou", "o"), ("ow", "o"), ("ai", "ai"), ("ay", "ai"), ("qu", "wq"),
          ("a", "ai"), ("i", "ai"), ("y", "e"), ("e", "e"), ("o", "o"), ("u", "u"), ("w", "wq"), ("q", "wq"), ("m", "mbp"), ("b", "mbp"), ("p", "mbp"),
          ("f", "fv"), ("v", "fv"), ("l", "l")]
NEAREST = {"ai": ("ai", "a", "open", "e", "o"), "e": ("e", "ai", "etc", "open"), "o": ("o", "u", "ai", "open"), "u": ("u", "wq", "o", "small", "open"),
           "wq": ("wq", "u", "o", "small"), "etc": ("etc", "e", "small", "half", "open"), "l": ("l", "etc", "e", "half", "open"),
           "fv": ("fv", "etc", "small", "closed", "mbp"), "mbp": ("mbp", "closed", "rest", "shut")}


def talk(text, start, length, names, rest):
    """Mouth shapes over time, guessed from the spelling. Good for cartoons, not for exact sync."""
    have = {n.lower(): n for n in names}
    closed = next((have[n] for n in ("rest", "closed", "shut", "smile", "mbp") if n in have), rest)
    if len(names) < 2:
        raise ValueError("'talk' needs at least two mouths in the switch, such as closed and open")
    beats, text, i = [], text.lower(), 0
    while i < len(text):
        for letters, shape in SOUNDS:
            if text.startswith(letters, i):
                beats.append((shape, 1.6 if shape in ("ai", "e", "o", "u") else 1))
                i += len(letters)
                break
        else:
            c = text[i]
            beats.append(("rest", 3.5) if c in ".!?" else ("rest", 2) if c in ",;:" else ("hold", 0.6) if not c.isalpha() else ("etc", 1))
            i += 1
    total, passed, out = sum(w for _, w in beats) or 1, 0.0, {}
    for shape, weight in beats:
        frame = start + round(passed / total * length)
        passed += weight
        if shape == "hold":
            continue
        name = closed if shape == "rest" else next((have[n] for n in NEAREST[shape] if n in have), closed)
        if not out or (frame - max(out) >= 2 and out[max(out)] != name):
            out[frame] = name
    out[start + length] = closed
    return out
