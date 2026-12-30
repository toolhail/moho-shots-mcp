"""Watercolor pictures from outlines: washes, wet edges, pigment grain, brush marks and soft bleeds. No hard lines."""
import math
from dataclasses import replace

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SCALE = 540          # pixels per scene unit at quality 1
LIMIT = 4096


def noise(rng, h, w, cell, octaves=4):
    """Smooth random field between 0 and 1."""
    total, field = 0.0, np.zeros((h, w), np.float32)
    for o in range(octaves):
        size = max(1.5, cell / 2 ** o)
        small = rng.random((max(2, math.ceil(h / size) + 1), max(2, math.ceil(w / size) + 1))).astype(np.float32)
        layer = np.asarray(Image.fromarray(small).resize((w, h), Image.BICUBIC))
        field += layer / 2 ** o
        total += 1 / 2 ** o
    field /= total
    low, high = np.percentile(field, (1, 99))
    return np.clip((field - low) / max(high - low, 1e-6), 0, 1)


def blur(a, radius):
    if radius < 0.3:
        return a
    # Large radii run on a smaller copy; the result is the same to the eye and far quicker.
    k = max(1, int(radius / 6))
    image = Image.fromarray(a.astype(np.float32))
    if k > 1:
        image = image.resize((max(1, a.shape[1] // k), max(1, a.shape[0] // k)), Image.BOX)
    pad = math.ceil(radius / k * 3)
    padded = Image.fromarray(np.pad(np.asarray(image), pad, mode="edge"))
    out = np.asarray(gauss(padded, radius / k))[pad:-pad or None, pad:-pad or None]
    return np.asarray(Image.fromarray(out).resize((a.shape[1], a.shape[0]), Image.BICUBIC)) if k > 1 else out


def gauss(image, sigma):
    n = math.ceil(sigma * 3)
    x = np.exp(-np.arange(-n, n + 1) ** 2 / (2 * sigma * sigma))
    x = (x / x.sum()).astype(np.float32)
    a = np.asarray(image, np.float32)
    for _ in range(2):                                 # along one axis, then turned, along the other
        out = np.zeros_like(a)
        for shift, weight in zip(range(-n, n + 1), x):
            if abs(shift) < len(a):
                out[max(0, -shift):len(a) - max(0, shift)] += a[max(0, shift):len(a) - max(0, -shift)] * weight
        a = np.ascontiguousarray(out.T)
    return a


def flatten(contour, steps=14):
    """Outline to a dense polygon."""
    anchors, out = contour.anchors, []
    n = len(anchors)
    if any(a.out is None and not a.corner for a in anchors):
        # Smooth points carry no handles: Moho works them out while drawing, so do the same here.
        made = []
        for i, a in enumerate(anchors):
            before, after = anchors[i - 1] if i or contour.closed else a, anchors[(i + 1) % n] if i < n - 1 or contour.closed else a
            if a.corner or a.out is not None:
                made.append(a)
                continue
            dx, dy = after.p[0] - before.p[0], after.p[1] - before.p[1]
            size = math.hypot(dx, dy) or 1.0
            r, s = math.dist(a.p, before.p) / 3 / size, math.dist(a.p, after.p) / 3 / size
            made.append(replace(a, into=(a.p[0] - dx * r, a.p[1] - dy * r), out=(a.p[0] + dx * s, a.p[1] + dy * s)))
        anchors = made
    for i in range(n if contour.closed else n - 1):
        a, b = anchors[i], anchors[(i + 1) % n]
        p, q = a.out or a.p, b.into or b.p
        if p == a.p and q == b.p:
            out.append(a.p)
            continue
        for k in range(steps):
            t = k / steps
            s = 1 - t
            out.append(tuple(s * s * s * a.p[j] + 3 * s * s * t * p[j] + 3 * s * t * t * q[j] + t * t * t * b.p[j] for j in (0, 1)))
    if not contour.closed:
        out.append(anchors[-1].p)
    return out


class Sheet:
    """One transparent piece of paper."""

    def __init__(self, box, quality=1.0, seed=1):
        self.px = min(SCALE * quality, LIMIT / max(box[2] - box[0], box[3] - box[1]))
        self.box = box
        self.w, self.h = (max(8, round((box[2] - box[0]) * self.px)), max(8, round((box[3] - box[1]) * self.px)))
        self.rng = np.random.default_rng(seed)
        self.rgb = np.ones((self.h, self.w, 3), np.float32)
        self.alpha = np.zeros((self.h, self.w), np.float32)
        self.first = None
        # The grain belongs to the paper, so it is the same for every wash.
        k = self.px / 540
        self.grain = 0.6 * noise(self.rng, self.h, self.w, 5 * k, 2) + 0.4 * noise(self.rng, self.h, self.w, 14 * k, 2)
        self.warp = [noise(self.rng, self.h, self.w, 60 * k, 5) - 0.5 for _ in range(2)]

    def mask(self, contours, wobble, part):
        rows, columns = part
        size = (columns.stop - columns.start, rows.stop - rows.start)
        if min(size) < 1:
            return np.zeros((0, 0), np.float32)
        even = np.zeros(size[::-1], bool)
        for c in contours:
            points = [((x - self.box[0]) * self.px - columns.start, (self.box[3] - y) * self.px - rows.start) for x, y in flatten(c)]
            if len(points) > 2:
                image = Image.new("L", size, 0)
                ImageDraw.Draw(image).polygon(points, fill=255)
                even ^= np.asarray(image) > 0
        m = even.astype(np.float32)
        if wobble:
            y, x = np.mgrid[0:size[1], 0:size[0]]
            d = wobble * self.px / 540 * 2
            m = m[np.clip((y + self.warp[0][part] * d).round().astype(int), 0, size[1] - 1),
                  np.clip((x + self.warp[1][part] * d).round().astype(int), 0, size[0] - 1)]
        return m

    def wash(self, contours, colors, angle=90.0, soft=2.0, strength=1.0, edge=0.35, grain=0.3, flow=0.5, wobble=7.0, inside=False, dry=0.0):
        """Lay one wash of paint. colors: one colour or a blend of several along angle."""
        k = self.px / 540
        # Only the part of the sheet this wash can reach is worked on.
        reach = max(soft * k, 9 * k) * 3 + wobble * k * 2 + 4
        xs, ys = zip(*(q for c in contours for q in flatten(c)))
        left, right = (min(xs) - self.box[0]) * self.px - reach, (max(xs) - self.box[0]) * self.px + reach
        top, low = (self.box[3] - max(ys)) * self.px - reach, (self.box[3] - min(ys)) * self.px + reach
        part = np.s_[max(0, int(top)):min(self.h, math.ceil(low)), max(0, int(left)):min(self.w, math.ceil(right))]
        hard = self.mask(contours, wobble, part)
        if not hard.any():
            return
        h, w = hard.shape
        paper, under, below = self.grain[part], self.rgb[part], self.alpha[part]
        m = np.clip(blur(hard, max(0.7, soft * k)), 0, 1)
        # Paint gathers where a wash dries: a darker rim just inside the edge.
        inner = np.clip(blur(hard, 9 * k), 0, 1)
        rim = np.clip(1 - np.abs(inner - 0.62) / 0.24, 0, 1) * hard
        clouds = noise(self.rng, h, w, 150 * k, 5)
        blooms = noise(self.rng, h, w, 60 * k, 3)
        density = 1 + flow * (clouds - 0.5) * 1.1 + flow * 0.35 * (blooms - 0.5) + edge * blur(rim, 1.2 * k) + grain * (paper - 0.5)
        if len(colors) > 1:
            ys, xs = np.nonzero(hard > 0.5)
            c, s = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
            y, x = np.mgrid[0:h, 0:w].astype(np.float32)
            along = x * c + y * s
            low, high = (xs * c + ys * s).min(), (xs * c + ys * s).max()
            t = np.clip((along - low) / max(high - low, 1) + (clouds - 0.5) * 0.35, 0, 1) * (len(colors) - 1)
            i = np.clip(t.astype(int), 0, len(colors) - 2)
            f = (t - i)[..., None]
            table = np.array([col[:3] for col in colors], np.float32)
            color, own = table[i] * (1 - f) + table[i + 1] * f, colors[0][3]
        else:
            color, own = np.array(colors[0][:3], np.float32), colors[0][3]
        # More pigment is darker and richer, less lets the paper through.
        pigment = np.clip(color, 0.02, 0.995) ** np.clip(density, 0.35, 2.2)[..., None]
        a = m * own * strength
        if dry:
            a = a * np.clip((paper - dry * 0.75) * 5, 0, 1)
        if inside and self.first is not None:
            a = a * self.first[part]
        if self.first is None:
            self.first = np.zeros((self.h, self.w), np.float32)
            self.first[part] = m
        out = a + below * (1 - a)
        safe = np.maximum(out, 1e-5)[..., None]
        self.rgb[part] = (pigment * a[..., None] + under * (below * (1 - a))[..., None]) / safe
        self.alpha[part] = out

    def image(self, defocus=0.0):
        rgb, alpha = self.rgb, self.alpha
        if defocus:
            r = defocus * self.px / 360
            pre = np.dstack([rgb * alpha[..., None], alpha])
            pre = np.dstack([blur(pre[..., i], r) for i in range(4)])
            alpha = np.clip(pre[..., 3], 0, 1)
            rgb = pre[..., :3] / np.maximum(alpha, 1e-4)[..., None]
        data = np.dstack([np.clip(rgb, 0, 1), np.clip(alpha, 0, 1)])
        return Image.fromarray((data * 255 + 0.5).astype(np.uint8), "RGBA")


def grid(alpha, box, step):
    """Triangles covering the painted part. Returns (points, triangles)."""
    nx, ny = max(1, math.ceil((box[2] - box[0]) / step)), max(1, math.ceil((box[3] - box[1]) / step))
    h, w = alpha.shape
    points, index, triangles = [], {}, []
    def point(i, j):
        if (i, j) not in index:
            index[i, j] = len(points)
            points.append((box[0] + (box[2] - box[0]) * i / nx, box[1] + (box[3] - box[1]) * j / ny))
        return index[i, j]
    for j in range(ny):
        for i in range(nx):
            y0, y1 = h * (ny - j - 1) // ny, h * (ny - j) // ny
            x0, x1 = w * i // nx, w * (i + 1) // nx
            if alpha[max(0, y0 - 2):y1 + 2, max(0, x0 - 2):x1 + 2].any():
                a, b, c, d = point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)
                triangles += [(a, b, c), (a, c, d)] if (i + j) % 2 else [(a, b, d), (b, c, d)]
    return points, triangles
