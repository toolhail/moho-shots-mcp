"""Geometry: turns drawings into anchors with handles, and anchors into Moho curve points."""
import math
import re
from dataclasses import dataclass, field

K = 0.5522847498


@dataclass
class Anchor:
    p: tuple
    into: tuple | None = None    # handle before the point; None means let Moho smooth it
    out: tuple | None = None
    corner: bool = False


@dataclass
class Contour:
    anchors: list
    closed: bool = True
    widths: list = field(default_factory=list)


def ellipse(cx, cy, rx, ry, turn=0.0):
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    def at(x, y):
        return (cx + x * rx * c - y * ry * s, cy + x * rx * s + y * ry * c)
    out = []
    for x, y in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        out.append(Anchor(at(x, y), at(x + y * K, y - x * K), at(x - y * K, y + x * K)))
    return Contour(out)


def polygon(points, closed=True):
    return Contour([Anchor(p, p, p, True) for p in points], closed)


def smooth(points, corners, closed):
    return Contour([Anchor(p, corner=c) for p, c in zip(points, corners)], closed)


def box(cx, cy, w, h, r=0.0):
    x, y = w / 2, h / 2
    r = min(r, x, y)
    if r <= 0:
        return polygon([(cx - x, cy - y), (cx + x, cy - y), (cx + x, cy + y), (cx - x, cy + y)])
    k, out = r * (1 - K), []
    for sx, sy, first in ((1, -1, True), (1, 1, False), (-1, 1, True), (-1, -1, False)):
        px, py = cx + sx * x, cy + sy * y
        flat = Anchor((px - sx * r, py), (px - sx * r, py), (px - sx * k, py))
        side = Anchor((px, py - sy * r), (px, py - sy * k), (px, py - sy * r))
        if first:
            out += [flat, side]
        else:
            side = Anchor(side.p, side.p, (px, py - sy * k))
            flat = Anchor(flat.p, (px - sx * k, py), flat.p)
            out += [side, flat]
    return Contour(out)


def star(cx, cy, r, inner, n, turn=90.0):
    return polygon([(cx + (r if i % 2 == 0 else inner) * math.cos(math.radians(turn + i * 180 / n)),
                     cy + (r if i % 2 == 0 else inner) * math.sin(math.radians(turn + i * 180 / n))) for i in range(2 * n)])


def regular(cx, cy, r, n, turn=90.0):
    return polygon([(cx + r * math.cos(math.radians(turn + i * 360 / n)), cy + r * math.sin(math.radians(turn + i * 360 / n)))
                    for i in range(n)])


def limb(a, b, wa, wb):
    """A rounded, tapering limb from a to b."""
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    def at(o, along, side):
        return (o[0] + along * math.cos(ang) - side * math.sin(ang), o[1] + along * math.sin(ang) + side * math.cos(ang))
    k = K
    return Contour([
        Anchor(at(a, 0, -wa), at(a, -k * wa, -wa), at(a, 0, -wa)),
        Anchor(at(b, 0, -wb), at(b, 0, -wb), at(b, k * wb, -wb)),
        Anchor(at(b, wb, 0), at(b, wb, -k * wb), at(b, wb, k * wb)),
        Anchor(at(b, 0, wb), at(b, k * wb, wb), at(b, 0, wb)),
        Anchor(at(a, 0, wa), at(a, 0, wa), at(a, -k * wa, wa)),
        Anchor(at(a, -wa, 0), at(a, -wa, k * wa), at(a, -wa, -k * wa))])


def arc(cx, cy, rx, ry, start, end):
    n = max(1, math.ceil(abs(end - start) / 90))
    step = math.radians(end - start) / n
    h, out = 4 / 3 * math.tan(step / 4), []
    for i in range(n + 1):
        t = math.radians(start) + i * step
        x, y = math.cos(t), math.sin(t)
        p = (cx + rx * x, cy + ry * y)
        out.append(Anchor(p, (p[0] + h * rx * y, p[1] - h * ry * x), (p[0] - h * rx * y, p[1] + h * ry * x)))
    return Contour(out, abs(end - start) >= 360)


def svg_path(d):
    """Read SVG path data into contours, keeping its own coordinates."""
    tokens = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    out, cur, i, cmd = [], None, 0, None
    p = start = last = (0.0, 0.0)
    kind = ""
    def num():
        nonlocal i
        if i >= len(tokens) or re.match(r"[A-Za-z]", tokens[i]):
            raise ValueError(f"path data is missing a number after '{cmd}'")
        i += 1
        return float(tokens[i - 1])
    def begin():
        nonlocal cur
        if cur is None:
            cur = Contour([Anchor(p, p, p)], False)
            out.append(cur)
    def curve(a, b, c):
        cur.anchors[-1].out = a
        cur.anchors.append(Anchor(c, b, c))
    while i < len(tokens):
        if re.match(r"[A-Za-z]", tokens[i]):
            cmd = tokens[i]
            i += 1
        elif cmd is None or cmd in "Zz":
            raise ValueError("path data must start with M")
        rel, op = cmd.islower(), cmd.upper()
        o = p if rel else (0.0, 0.0)
        if op == "Z":
            if cur:
                cur.closed = True
                if len(cur.anchors) > 1 and math.dist(cur.anchors[0].p, cur.anchors[-1].p) < 1e-6 * (1 + abs(p[0]) + abs(p[1])):
                    cur.anchors[0].into = cur.anchors.pop().into
            p, cur, kind = start, None, ""
            continue
        if op == "M":
            p = start = (o[0] + num(), o[1] + num())
            cur, cmd, kind = None, "l" if rel else "L", ""
            begin()
            continue
        begin()
        if op in "LHV":
            x = o[0] + num() if op in "LH" else p[0]
            y = o[1] + num() if op in "LV" else p[1]
            if op == "V":
                x = p[0]
            curve(p, (x, y), (x, y))
            p, kind = (x, y), ""
        elif op in "CS":
            a = (o[0] + num(), o[1] + num()) if op == "C" else (2 * p[0] - last[0], 2 * p[1] - last[1]) if kind == "C" else p
            b = (o[0] + num(), o[1] + num())
            c = (o[0] + num(), o[1] + num())
            curve(a, b, c)
            p, last, kind = c, b, "C"
        elif op in "QT":
            q = (o[0] + num(), o[1] + num()) if op == "Q" else (2 * p[0] - last[0], 2 * p[1] - last[1]) if kind == "Q" else p
            c = (o[0] + num(), o[1] + num())
            curve(tuple(p[j] + 2 / 3 * (q[j] - p[j]) for j in (0, 1)), tuple(c[j] + 2 / 3 * (q[j] - c[j]) for j in (0, 1)), c)
            p, last, kind = c, q, "Q"
        elif op == "A":
            rx, ry, rot, large, sweep = abs(num()), abs(num()), math.radians(num()), num(), num()
            c = (o[0] + num(), o[1] + num())
            for seg in _svg_arc(p, rx, ry, rot, large, sweep, c):
                curve(*seg)
            p, kind = c, ""
    return [c for c in out if len(c.anchors) > 1]


def _svg_arc(p, rx, ry, rot, large, sweep, c):
    if not rx or not ry or p == c:
        return [(p, c, c)]
    co, si = math.cos(rot), math.sin(rot)
    dx, dy = (p[0] - c[0]) / 2, (p[1] - c[1]) / 2
    x, y = co * dx + si * dy, -si * dx + co * dy
    grow = max(1, math.sqrt((x / rx) ** 2 + (y / ry) ** 2))
    rx, ry = rx * grow, ry * grow
    top = max(0, (rx * ry) ** 2 - (rx * y) ** 2 - (ry * x) ** 2)
    f = math.sqrt(top / ((rx * y) ** 2 + (ry * x) ** 2)) * (-1 if bool(large) == bool(sweep) else 1)
    cx, cy = f * rx * y / ry, -f * ry * x / rx
    a0 = math.atan2((y - cy) / ry, (x - cx) / rx)
    a1 = math.atan2((-y - cy) / ry, (-x - cx) / rx)
    if sweep and a1 < a0:
        a1 += 2 * math.pi
    if not sweep and a1 > a0:
        a1 -= 2 * math.pi
    ox, oy = co * cx - si * cy + (p[0] + c[0]) / 2, si * cx + co * cy + (p[1] + c[1]) / 2
    def put(q):
        return (ox + co * q[0] - si * q[1], oy + si * q[0] + co * q[1])
    unit = arc(0, 0, rx, ry, math.degrees(a0), math.degrees(a1)).anchors
    return [(put(u.out), put(v.into), put(v.p)) for u, v in zip(unit, unit[1:])]


def fit(contours, viewbox, at, size):
    """Move SVG-style coordinates (y down) into the scene."""
    x, y, w, h = viewbox
    s = size / h
    def move(q):
        return None if q is None else (at[0] + (q[0] - x - w / 2) * s, at[1] - (q[1] - y - h / 2) * s)
    return [Contour([Anchor(move(a.p), move(a.into), move(a.out), a.corner) for a in c.anchors], c.closed) for c in contours]


def bounds(contours):
    pts = [q for c in contours for a in c.anchors for q in (a.p,)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _split(a, b, t):
    """Cut the segment a-b at t, returning the changed a, the new anchor and the changed b."""
    p0, p1, p2, p3 = a.p, a.out or a.p, b.into or b.p, b.p
    mix = lambda u, v: (u[0] + (v[0] - u[0]) * t, u[1] + (v[1] - u[1]) * t)
    q0, q1, q2 = mix(p0, p1), mix(p1, p2), mix(p2, p3)
    r0, r1 = mix(q0, q1), mix(q1, q2)
    return Anchor(p0, a.into, q0), Anchor(mix(r0, r1), r0, r1), Anchor(p3, q2, b.out)


def subdivide(contour, longest):
    """Add points along long segments, so bones can bend the shape smoothly."""
    raw = contour.anchors
    if any(a.into is None or a.out is None for a in raw):
        return contour
    raw = [Anchor(a.p, a.into, a.out, a.corner) for a in raw]
    out, n = [], len(raw)
    for i in range(n if contour.closed else n - 1):
        a, b = raw[i], raw[(i + 1) % n]
        pieces = min(24, max(1, math.ceil(math.dist(a.p, b.p) / longest)))
        out.append(a)
        for k in range(pieces, 1, -1):
            a2, mid, b2 = _split(a, b, 1 / k)
            a.out, b.into = a2.out, b2.into
            out.append(mid)
            a = mid
    if not contour.closed:
        out.append(raw[-1])
    return Contour(out, contour.closed)


def line_up(first, other):
    """Start a closed outline at the point that best matches another outline, so morphs don't twist."""
    if len(first) != len(other):
        return other
    middle = lambda rows: (sum(r[0] for r in rows) / len(rows), sum(r[1] for r in rows) / len(rows))
    a, b, n = middle(first), middle(other), len(first)
    def gap(k):
        return sum((first[i][0] - a[0] - other[(i + k) % n][0] + b[0]) ** 2 + (first[i][1] - a[1] - other[(i + k) % n][1] + b[1]) ** 2 for i in range(n))
    k = min(range(n), key=gap)
    return other[k:] + other[:k]


def tidy(contour):
    """Give Moho what it needs: no doubled points, and at least three points when closed."""
    raw = [a for i, a in enumerate(contour.anchors) if i == 0 or math.dist(a.p, contour.anchors[i - 1].p) > 1e-7]
    if any(a.into is None or a.out is None for a in raw):
        return raw
    while contour.closed and 1 < len(raw) < 3:
        out = []
        for i in range(len(raw)):
            a, b = raw[i], raw[(i + 1) % len(raw)]
            a2, mid, b2 = _split(a, b, 0.5)
            raw[i], raw[(i + 1) % len(raw)] = a2, b2
            out += [a2, mid]
        for i in range(0, len(out), 2):
            out[i] = raw[i // 2]
        raw = out
    if not contour.closed and len(raw) > 1:
        # Moho ignores handles on loose ends, so shorten the end segments to keep their direction.
        for end in (0, -1):
            a, b = (raw[0], raw[1]) if end == 0 else (raw[-2], raw[-1])
            h, tip = (a.out, a.p) if end == 0 else (b.into, b.p)
            if math.dist(h, tip) > 1e-6:
                for _ in range(2):
                    a, b = (raw[0], raw[1]) if end == 0 else (raw[-2], raw[-1])
                    a2, mid, b2 = _split(a, b, 0.35 if end == 0 else 0.65)
                    raw[0 if end == 0 else -2: 2 if end == 0 else None] = [a2, mid, b2]
    return raw


def points(contour):
    """Yield (x, y, smoothness, weight in, weight out, offset in, offset out) for each curve point.

    Moho aims handles along a tangent it works out from the neighbours, sized as smoothness * weight * distance.
    """
    raw = tidy(contour)
    n, out = len(raw), []
    for i, a in enumerate(raw):
        prev = raw[i - 1] if i or contour.closed else None
        nxt = raw[(i + 1) % n] if i < n - 1 or contour.closed else None
        if a.into is None or a.out is None:
            out.append((*a.p, 0.0 if a.corner else 0.3, 1.0, 1.0, 0.0, 0.0))
            continue
        di, do = math.dist(a.p, a.into), math.dist(a.p, a.out)
        if not prev or not nxt or (di < 1e-7 and do < 1e-7):
            out.append((*a.p, 0.0, 1.0, 1.0, 0.0, 0.0))
            continue
        lp, ln = math.dist(a.p, prev.p), math.dist(a.p, nxt.p)
        up = ((prev.p[0] - a.p[0]) / lp, (prev.p[1] - a.p[1]) / lp)
        un = ((nxt.p[0] - a.p[0]) / ln, (nxt.p[1] - a.p[1]) / ln)
        r = (ln / lp) ** 0.197
        tx, ty = un[0] - r * up[0], un[1] - r * up[1]
        tangent = math.atan2(ty, tx) if math.hypot(tx, ty) > 1e-9 else math.atan2(un[1], un[0]) + math.pi / 2
        def turn(h, base):
            d = math.atan2(h[1] - a.p[1], h[0] - a.p[0]) - base
            return (d + math.pi) % (2 * math.pi) - math.pi
        oi = turn(a.into, tangent + math.pi) if di > 1e-7 else 0.0
        oo = turn(a.out, tangent) if do > 1e-7 else 0.0
        out.append((*a.p, 0.3, di / (0.3 * lp), do / (0.3 * ln), oi, oo))
    return out
