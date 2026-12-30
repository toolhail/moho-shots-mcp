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
ACTIONS = {"walk", "run", "lumber", "wave", "idle", "jump", "nod", "point"}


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
    period, start, stop, travel, side, stride, fixed = None, 1, b.end, False, "r", None, False
    while a:
        v = a.next()
        if v == "from":
            start = b.frame(a.time())
        elif v == "to":
            stop, fixed = b.frame(a.time()), True
        elif v == "stride" and action == "lumber":
            stride = a.number()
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
    if action == "lumber":
        if fixed:
            raise ValueError("'lumber' always goes on to the end of the shot; leave out 'to'")
        return _lumber(period or b.frames(Time(1.4, True)), start, stop, travel, stride, bones, b)
    if travel:
        raise ValueError("only walk, run and lumber can travel")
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


def _ring(knots, u):
    """Smooth closed curve through (phase, value) pairs, phase 0 to 1."""
    n, u = len(knots), u % 1.0
    i = max((k for k in range(n) if knots[k][0] <= u), default=n - 1)
    def at(k):
        return knots[k % n][0] + k // n, knots[k % n][1]
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = (at(i + d) for d in (-1, 0, 1, 2))
    if u < x1:
        u += 1
    h, t = x2 - x1, (u - x1) / (x2 - x1)
    m1, m2 = (y2 - y0) / (x2 - x0) * h, (y3 - y1) / (x3 - x1) * h
    return (2 * t ** 3 - 3 * t * t + 1) * y1 + (t ** 3 - 2 * t * t + t) * m1 + (3 * t * t - 2 * t ** 3) * y2 + (t ** 3 - t * t) * m2


def _ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)


def _lag(signal, dt, speed, damping):
    """What a soft thing hanging on 'signal' does: arrives late, swings past, settles."""
    x, v, out, w = signal[0], 0.0, [], 2 * math.pi * speed
    for target in signal:
        for _ in range(4):
            v += (w * w * (target - x) - 2 * damping * w * v) * dt / 4
            x += v * dt / 4
        out.append(x)
    return out


# Over one step, from the moment a foot lands: the weight drops, is caught low, is pushed up slowly and tips over.
HEAVE = ((0.0, -0.1), (0.2, -1.0), (0.42, -0.62), (0.68, 0.5), (0.86, 0.62))
SURGE = ((0.0, 0.45), (0.25, -0.3), (0.5, -0.5), (0.8, 0.35))
LOOSE = ("tail", "ear", "scarf", "hair", "cape", "cloth", "wing", "antenna", "strap")


def _lumber(period, start, stop, travel, stride, bones, b):
    """A heavy walk: planted feet, sinking weight, and loose parts that follow through. After 'from' it starts from standing, with a wind-up."""
    need(bones, ["hip", "thigh_l", "shin_l", "foot_l", "thigh_r", "shin_r", "foot_r"], "lumber")
    if period < 12:
        raise ValueError("one lumber cycle needs at least 12 frames")
    if bones["hip"]["parent"]:
        raise ValueError("'lumber' needs a hip bone without a parent")
    step = period / 2
    leg = math.dist(bones["thigh_l"]["from"], bones["shin_l"]["from"]) + math.dist(bones["shin_l"]["from"], bones["foot_l"]["from"])
    stride = 1.7 * leg if stride is None else stride
    if not 0 < stride <= 3 * leg:
        raise ValueError(f"stride must be above 0 and at most {3 * leg:.2f} for these legs")
    pace, standing = stride / period, start > 1
    lead = 0 if standing else 6 * period              # an endless walk has been going on for a while
    first = start - lead
    frames = list(range(first if not standing else 1, stop + 1))

    def way(f):
        t = f - start
        if not standing:
            return pace * t
        ramp = 1.5 * step
        if t <= 0:
            return 0.0
        k = min(1.0, t / ramp)
        return pace * (ramp * (k ** 6 - 3 * k ** 5 + 2.5 * k ** 4) + max(0.0, t - ramp))

    def drive(f):
        return _ease((f - start) / step) if standing else 1.0

    def windup(f):
        t = (f - start) / step
        return _ease((t + 1.1) / 0.85) * (1 - _ease((t + 0.05) / 0.75)) if standing else 0.0

    phase = lambda f: (f - start) / step
    heave = [0.11 * leg * _ring(HEAVE, phase(f)) * drive(f) - 0.17 * leg * windup(f) - 0.07 * leg for f in frames]
    surge = [0.09 * leg * _ring(SURGE, phase(f)) * drive(f) - 0.2 * leg * windup(f) for f in frames]
    tilt = [-3.0 * drive(f) + 1.6 * _ring(((0.0, -0.3), (0.25, -1.0), (0.6, 0.6), (0.85, 0.4)), phase(f)) * drive(f) + 5 * windup(f) for f in frames]
    curves = {("hip", "shift"): list(zip(surge, heave)), ("hip", "turn"): tilt}
    dt = 1 / b.fps
    beat = b.fps / step                                # steps per second
    speed = [0.0] + [(q - p) / dt / leg for p, q in zip(heave, heave[1:])]

    side = {}
    for name, turn in (("r", 0), ("l", 1)):
        thigh, shin, foot = (bones[f"{k}_{name}"] for k in ("thigh", "shin", "foot"))
        ankle, a = foot["from"], foot["angle"]
        toe = (ankle[0] + foot["length"] * 0.8 * math.cos(a), 0.0)
        heel = (ankle[0] - foot["length"] * 0.35 * math.cos(a), 0.0)
        if ankle[1] <= 0:
            raise ValueError("'lumber' needs the ground at height 0 of the rig, with the feet above it")
        l1, l2 = math.dist(thigh["from"], shin["from"]), math.dist(shin["from"], ankle)

        def rolled(place, pitch):
            pivot = heel if pitch > 0 else toe
            c, s = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
            dx, dy = ankle[0] - pivot[0], ankle[1] - pivot[1]
            return place + pivot[0] + dx * c - dy * s, pivot[1] + dx * s + dy * c

        def landing(n):
            """Where step n puts this foot, relative to its rest place, and when."""
            when = start + (n + 1) * step
            return (way(when) + stride / 4, when) if not (standing and n < 0) else (0.0, -10 ** 6)

        turns = {"thigh": [], "shin": [], "foot": []}
        for i, f in enumerate(frames):
            n = math.floor((f - start) / step) - 1     # last landing of either foot
            if (n - turn) % 2:
                n -= 1
            if standing and n < 0:
                n = turn - 2                           # not yet moved: the next landing is this foot's first step
            place, when = landing(n)
            further, then = landing(n + 2)
            lift, fresh = then - 0.74 * step, standing and n < 0
            hoist = 24 if fresh else 40
            if f <= lift:
                strike = 0.0 if fresh else 15 * (1 - _ease((f - when) / (0.2 * step)))
                pitch = strike - hoist * _ease((f - (lift - 0.42 * step)) / (0.42 * step)) ** 1.5
                x, y = rolled(place, pitch)
            else:
                k = (f - lift) / (then - lift)
                pitch = -hoist + (15 + hoist) * _ease((k - 0.12) / 0.8) - 10 * math.sin(math.pi * min(1, k / 0.5)) * (k < 0.5)
                (x0, y0), (x1, y1) = rolled(place, -hoist), rolled(further, 15)
                go = k * k * (3 - 2 * k)
                x, y = x0 + (x1 - x0) * go, y0 + (y1 - y0) * go + 0.17 * leg * max(0.0, math.sin(math.pi * k)) ** 1.4
            x -= way(f)
            hip, q = bones["hip"]["from"], math.radians(tilt[i])
            dx, dy = thigh["from"][0] - hip[0], thigh["from"][1] - hip[1]
            hx, hy = hip[0] + surge[i] + dx * math.cos(q) - dy * math.sin(q), hip[1] + heave[i] + dx * math.sin(q) + dy * math.cos(q)
            d, full = math.hypot(x - hx, y - hy), l1 + l2
            near = 0.95 * full
            if d > near:
                d = near + (full - near) * (1 - math.exp(-(d - near) / (full - near)))
            d = max(d, abs(l1 - l2) + 0.05 * full)
            aim = math.atan2(y - hy, x - hx)
            up = aim + math.acos(max(-1, min(1, (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d))))
            kx, ky = hx + l1 * math.cos(up), hy + l1 * math.sin(up)
            low = math.atan2(hy + d * math.sin(aim) - ky, hx + d * math.cos(aim) - kx)
            base1 = math.atan2(shin["from"][1] - thigh["from"][1], shin["from"][0] - thigh["from"][0])
            base2 = math.atan2(ankle[1] - shin["from"][1], ankle[0] - shin["from"][0])
            t1, t2 = math.degrees(up - base1), math.degrees(low - base2)
            wrap = lambda v: (v + 180) % 360 - 180
            t1, t2 = wrap(t1), wrap(t2)
            turns["thigh"].append(wrap(t1 - tilt[i]))
            turns["shin"].append(wrap(t2 - t1))
            turns["foot"].append(wrap(pitch - t2))
        for k, v in turns.items():
            curves[f"{k}_{name}", "turn"] = v
        # The arm on this side goes with the other leg, late and small: heavy arms are dragged along.
        swing = [15 * math.sin(math.pi * (phase(f) + turn) + math.pi / 2 + 0.25) * drive(f) - 8 * windup(f) for f in frames]
        side[name] = _lag([-v for v in swing], dt, beat * 1.1, 0.6)
        if f"arm_{name}" in bones:
            curves[f"arm_{name}", "turn"] = side[name]
        if f"fore_{name}" in bones:
            late = _lag(side[name], dt, beat * 1.0, 0.45)
            curves[f"fore_{name}", "turn"] = [10 + 0.8 * v for v in late]

    if "belly" in bones:
        soft = _lag(heave, dt, beat * 1.7, 0.28)
        curves["belly", "shift"] = [(0.0, (s - h) * 0.9) for s, h in zip(soft, heave)]
    if "spine" in bones:
        curves["spine", "turn"] = [v * 0.5 - 3 * w for v, w in zip(_lag([t + 3 * windup(f) for t, f in zip(tilt, frames)], dt, beat * 1.4, 0.45), speed)]
    if "neck" in bones:
        curves["neck", "turn"] = [3.5 * v for v in _lag(speed, dt, beat * 1.3, 0.4)]
    if "head" in bones:
        curves["head", "turn"] = [-6 * v - 0.7 * t for v, t in zip(_lag(speed, dt, beat * 1.0, 0.4), _lag(tilt, dt, beat * 1.2, 0.5))]
    if "jaw" in bones:
        curves["jaw", "turn"] = [-3 + 5 * v for v in _lag(speed, dt, beat * 1.6, 0.3)]
    # Loose chains: every link takes its cue from the one before it, so the bend travels to the tip.
    chains = {}
    pull = [-7.5 * v - 0.8 * t - 5 * windup(f) for v, t, f in zip(speed, tilt, frames)]
    for name, bone in bones.items():
        if name.startswith(LOOSE):
            above = chains.get(bone["parent"])
            chains[name] = _lag(above if above else pull, dt, beat * (1.5 if above else 1.25), 0.5)
            curves[name, "turn"] = [v * (0.8 if above is None else 1.05) for v in chains[name]]

    skip = 1 - frames[0]
    for (name, slot), values in curves.items():
        values = values[skip:]
        if slot == "turn" and any(abs(q - p) > 180 for p, q in zip(values, values[1:])):
            raise ValueError(f"these legs can't reach that stride: bone {name} flips over. Use a shorter stride")
        add(bones[name], slot, [key(i + 1, v, 0) for i, v in enumerate(values)], 1, stop, "lumber")
    return [key(f, (way(f), 0.0), 0) for f in range(1, stop + 1)] if travel else None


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
