"""Turns a scene into a Moho project: plain JSON inside a zip, readable by Moho 13.5 and newer."""
import copy
import json
import hashlib
import io
import math
import os
import re
import random
import shutil
import uuid
import zipfile
from pathlib import Path

from PIL import Image

from . import fonts, lang, motion, paint, shapes
from .config import local, safe_project
from .project import SOUNDS
from .lang import Color, Key, Node, Point, Scene, SceneError, Time, Word

PX = 1 / 720                       # line widths, blurs and offsets are given in pixels of a 720p frame
CAMERA_Z = 1.7321                  # at this distance the frame is exactly 2 units high
EASE = {"linear": 0, "smooth": 1, "ease": 2, "step": 3, "in": 7, "out": 8, "bounce": 10, "elastic": 11}
BLEND = {"normal": 0, "multiply": 1, "screen": 2, "overlay": 3, "add": 4, "difference": 5, "hue": 6, "saturation": 7,
         "color": 8, "luminosity": 9, "softlight": 10, "dodge": 11}
SHAPES = {"circle", "ellipse", "box", "poly", "lines", "curve", "blob", "star", "ngon", "line", "limb", "arc", "path", "shape"}
STYLE = {"fill", "gradient", "line", "soft", "tone", "sketchy", "crayon", "halo", "picture", "taper", "bind", "wobble", "morph",
         "caps", "gradientat"}
LAYER = {"at", "depth", "scale", "turn", "opacity", "blur", "visible", "shear", "flip", "pivot", "shadow", "outline", "shade",
         "tint", "blend", "bone", "flex", "name", "trail", "static", "mask", "cut", "hidden", "sway", "bob", "spin", "pulse",
         "shake", "fadein", "fadeout", "popin", "blink", "clip", "castshadow"}
lang.RESERVED |= STYLE | LAYER | {"font", "size", "align", "spacing", "letters", "reveal"}
KINDS = {"layer", "group", "rig", "switch", "particles", "image", "text", "sound", "use", "script", "note", "watercolor"}


def zero_key(ease=1, v1=0.1, v2=0.5):
    return {"im": ease, "v1": float(v1), "v2": float(v2), "in": 1, "h": 0, "s": False, "t": 0}


def channel(kind, value, keys=None):
    """keys: [(frame, value, interp)]; the plain value sits on frame 0, Moho's rest pose."""
    keys = keys or []
    return {"type": kind, "ref": False, "mute": False, "when": [0] + [k[0] for k in keys],
            "val": [value] + [k[1] for k in keys], "interp": [zero_key()] + [k[2] for k in keys]}


def xy(p):
    return {"x": float(p[0]), "y": float(p[1])}


def xyz(p):
    return {"x": float(p[0]), "y": float(p[1]), "z": float(p[2])}


def rgba(c):
    return {k: round(float(v), 6) for k, v in zip("rgba", c)}


def rgba8(c):
    return {k: round(v * 255) for k, v in zip("rgba", c)}


def fail(node, text):
    raise SceneError(f"line {node.line}: {text}")


class Args:
    """Reads the words after a statement one value at a time."""

    def __init__(self, items, node):
        self.items, self.node, self.i = items, node, 0

    def __bool__(self):
        return self.i < len(self.items)

    def peek(self):
        return self.items[self.i] if self else None

    def next(self, want="a value"):
        if not self:
            fail(self.node, f"'{self.node.word}' is missing {want}")
        self.i += 1
        return self.items[self.i - 1]

    def number(self, want="a number", default=None):
        v = self.peek()
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(self.next())
        if default is None:
            fail(self.node, f"expected {want}, got {describe(v)}")
        return default

    def time(self, want="a time such as 1.5s", default=None):
        v = self.peek()
        if isinstance(v, Time):
            return self.next()
        if isinstance(v, (int, float)):
            return Time(float(self.next()), False)
        if default is None:
            fail(self.node, f"expected {want}, got {describe(v)}")
        return default

    def pair(self, want="a position such as 0.2,-0.5", default=None):
        v = self.peek()
        v = v.xy if isinstance(v, Point) else v
        if isinstance(v, tuple) and not isinstance(v, Color) and len(v) == 2 and all(isinstance(n, (int, float)) for n in v):
            self.next()
            return v
        if default is None:
            fail(self.node, f"expected {want}, got {describe(v)}")
        return default

    def color(self, want="a colour", default=None):
        c = as_color(self.peek())
        if c:
            self.next()
            return c
        if default is None:
            fail(self.node, f"expected {want}, got {describe(self.peek())}")
        return default

    def word(self, want="a name"):
        v = self.next(want)
        if not isinstance(v, str):
            fail(self.node, f"expected {want}, got {describe(v)}")
        return str(v)


def as_color(v):
    if isinstance(v, Color):
        return v
    if isinstance(v, Word):
        from PIL import ImageColor
        try:
            return Color(c / 255 for c in (*ImageColor.getrgb(v), 255)[:4])
        except ValueError:
            return None
    return None


def describe(v):
    return "nothing" if v is None else f"a time and value" if isinstance(v, Key) else f"'{v}'"


class Builder:
    def __init__(self, source, parts=(), folder=None, seed=1, changes=None):
        scene = Scene(parts, changes)
        self.tree = scene.expand(source, seed)
        unknown = set(changes or {}) - set(scene.controls)
        if unknown:
            raise SceneError(f"no 'let' named {', '.join(sorted(unknown))} at the top of the scene. It has: {', '.join(scene.controls) or 'none'}")
        self.controls = scene.controls
        self.folder = Path(folder) if folder else Path(".")
        self.fps, self.size, self.end, self.back = 24.0, (1280, 720), 72, (Color((1, 1, 1, 1)), None)
        self.meta = {"prompt": "", "title": ""}
        self.paint = 0.0
        self.scripts, self.media, self.paintings, self.serial = [], {}, {}, 0
        self.random = random.Random(seed)
        self.camera = None
        self.settings()

    # ---- document -------------------------------------------------------------------------------------------------

    def settings(self):
        rest, length = [], None
        for node in self.tree:
            a = Args(node.args, node)
            if node.word in ("prompt", "title"):
                self.meta[node.word] = " ".join(str(v) for v in node.args)
            elif node.word == "size":
                self.size = (int(a.number("a width")), int(a.number("a height")))
                if not all(16 <= s <= 8192 for s in self.size):
                    fail(node, "size must be between 16 and 8192")
            elif node.word == "fps":
                self.fps = a.number("frames per second")
                if not 1 <= self.fps <= 120:
                    fail(node, "fps must be between 1 and 120")
            elif node.word == "length":
                length = (a.time(), node)
            elif node.word == "background":
                if a.peek() == "none":
                    self.back = (None, None)
                else:
                    self.back = (a.color(), a.color("a second colour", default=False) or None)
            elif node.word == "camera":
                self.camera = node
            else:
                rest.append(node)
        if length:
            t, node = length
            self.end = round(t.value * self.fps) if t.seconds else int(t.value)
            if not 1 <= self.end <= 20000:
                fail(node, "length must be between 1 and 20000 frames")
        self.tree = rest

    def frame(self, t):
        return max(1, round(t.value * self.fps) + 1 if t.seconds else round(t.value))

    def frames(self, t):
        return max(1, round(t.value * self.fps) if t.seconds else round(t.value))

    def uid(self, name):
        self.serial += 1
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.meta['title']}/{self.serial}/{name}"))

    def build(self):
        layers = self.contents(self.tree, None)
        if self.back[0]:
            # Moho exports frames with a clear background, so the backdrop is a real layer that ignores the camera.
            w, top, low = 2.02 * self.size[0] / self.size[1], self.back[0], self.back[1]
            paint = [Word("gradient"), Word("linear"), low, top] if low else [Word("fill"), top]
            sky = Node("box", [(0.0, 0.0), (w, 2.02), *paint, Word("name"), Word("background"), Word("static")], 0)
            layers = self.contents([sky], None) + layers
        if not layers:
            raise SceneError("the scene has nothing in it")
        return {
            "mime_type": "application/x-vnd.lm_mohodoc", "version": 1040, "major_version": 1, "rev_version": 0,
            "comment": self.meta["prompt"], "doc_uuid": self.uid("doc"), "created_date": "", "modified_date": "",
            "project_data": {
                "width": self.size[0], "height": self.size[1], "start_frame": 1, "end_frame": self.end, "fps": float(self.fps),
                "back_color": rgba8(self.back[0] or (1, 1, 1, 1)), "noise_grain": 0, "pixelation": 0, "antialiasing": True, "depth_sort": False,
                "distance_sort": False, "depth_of_field": False, "focus_distance": 2.0, "focus_range": 1.0,
                "focus_blur": 0.016461, "global_render_style_fill_style": 0, "global_render_style_line_style": 0,
                "global_render_style_layer_style": 0, "global_render_style_minimize_randomness": True, "stereo_mode": 0,
                "stereo_separation": -1.0, "extra_swf_frame": False, "color_palette": "Basic Colors.png", "soundtrack": ""},
            "thumbnail": "", "styles": [], "layercomps": [], "onions_enabled": False, "onions_sellayer": False,
            "onions_filled": True, "onions_colored": False, "onions_relative": False, "onions_behind": False,
            **{f"onions_frame{i}": -100000 for i in range(8)},
            "metadata": {"what": 0, "layerwnd_searchcontext": 5073, "save_time": 0}, "action_refs": [],
            "animated_values": self.camera_channels(), "layers": layers}

    def camera_channels(self):
        rest, keys, zoom, roll = (0.0, 0.0), [], (1.0, []), (0.0, [])
        dolly, shake = (0.0, []), 0.0
        tilt = channel("Vec2", xy((0, 0)))
        if self.camera:
            props = self.attributes(self.camera, {"at", "zoom", "roll", "dolly", "shake"})
            rest, keys = self.animated(props, "at", (0.0, 0.0), "pair")
            zoom = self.animated(props, "zoom", 1.0, "number")
            roll = self.animated(props, "roll", 0.0, "number")
            dolly = self.animated(props, "dolly", 0.0, "number")
            if "shake" in props:
                shake = props["shake"][0][0].number("an amount")
        if dolly[1] and keys and [k[0] for k in dolly[1]] != [k[0] for k in keys]:
            raise SceneError("camera 'at' and 'dolly' need keys at the same times")
        if dolly[1] and not keys:
            keys = [(f, rest, i) for f, _, i in dolly[1]]
        deep = [k[1] for k in dolly[1]] or [dolly[0]] * len(keys)
        track = [(f, xyz((*p, CAMERA_Z - d)), i) for (f, p, i), d in zip(keys, deep)]
        if shake:
            if track:
                raise SceneError("camera 'shake' can't be combined with a moving camera; put the scene in a group with 'shake'")
            track = [(f, xyz((rest[0] + self.random.uniform(-shake, shake), rest[1] + self.random.uniform(-shake, shake),
                              CAMERA_Z - dolly[0])), zero_key()) for f in range(1, self.end + 1, 3)]
        return {"camera_track": channel("Vec3", xyz((*rest, CAMERA_Z - dolly[0])), track),
                "camera_zoom": channel("Val", zoom[0], zoom[1]),
                "camera_roll": channel("Val", math.radians(roll[0]), [(f, math.radians(v), i) for f, v, i in roll[1]]),
                "camera_pan_tilt": tilt, "timeline_markers": channel("String", "")}

    # ---- attributes -----------------------------------------------------------------------------------------------

    def attributes(self, node, allowed, start=0):
        """Collect 'word value value' pairs from the statement's line and its block."""
        found, items = {}, node.args[start:]
        def put(word, values, at):
            found.setdefault(word, []).append((Args(values, Node(word, values, at)), at))
        i = 0
        while i < len(items):
            word = items[i]
            if not isinstance(word, Word) or word not in allowed:
                fail(node, f"'{node.word}' does not know {describe(word)} here. It takes: {', '.join(sorted(allowed))}")
            j = i + 1
            while j < len(items) and not (isinstance(items[j], Word) and items[j] in allowed and
                                          not (word == "blend" and j == i + 1) and not (word == "name" and j == i + 1)
                                          and not (word in ("bone", "bind") and j == i + 1)):
                j += 1
            put(str(word), items[i + 1:j], node.line)
            i = j
        for child in node.children:
            if child.word in allowed and child.word != "morph":
                if child.children:
                    fail(child, f"'{child.word}' does not take a block")
                # One line may hold several attributes: 'at 0,0 turn 5'.
                sub = Node(node.word, [Word(child.word)] + child.args, child.line)
                for word, uses in self.attributes(sub, allowed).items():
                    found.setdefault(word, []).extend(uses)
        return found

    def ease(self, name, node_line):
        if name not in EASE:
            raise SceneError(f"line {node_line}: unknown easing '{name}', use {', '.join(EASE)}")
        return EASE[name]

    def animated(self, props, name, default, kind):
        """Read a property that may be fixed, keyed, or both. Returns (rest value, keys)."""
        rest, keys = None, []
        for args, line in props.get(name, []):
            args.i = 0
            if isinstance(args.peek(), Key):
                timed, how, loop = [], 1, False
                while args:
                    v = args.next()
                    if isinstance(v, Key):
                        timed.append(v)
                    elif v == "loop":
                        loop = True
                    elif isinstance(v, Word):
                        how = self.ease(v, line)
                    else:
                        raise SceneError(f"line {line}: after its keys, '{name}' takes an easing word or loop, not {describe(v)}")
                read = {}
                for k in timed:
                    one = Args([k.value], args.node)
                    read[self.frame(k.time)] = (getattr(one, kind)(), self.ease(k.ease, line) if k.ease else how)
                order = sorted(read)
                keys = [(f, read[f][0], zero_key(read[order[min(n + 1, len(order) - 1)]][1] if len(order) > 1 else 1))
                        for n, f in enumerate(order)]
                if loop:
                    if len(keys) < 2:
                        raise SceneError(f"line {line}: loop needs at least two keys")
                    keys[-1] = (*keys[-1][:2], zero_key(5, -1, order[0] + 1))
                if keys[0][0] > 1:
                    keys.insert(0, (1, keys[0][1], zero_key()))
            elif args:
                rest = getattr(args, kind)()
                if args:
                    raise SceneError(f"line {line}: '{name}' has something extra: {describe(args.peek())}")
            else:
                raise SceneError(f"line {line}: '{name}' needs a value")
        if rest is None:
            rest = keys[0][1] if keys else default
        return rest, keys

    def cycle(self, period, amount, phase=0.0, shape=math.cos):
        """Keys for a smooth back-and-forth. In step it is one Moho loop, otherwise written out."""
        half = max(1, period / 2)
        if phase == 0:
            return [(1, amount, zero_key()), (1 + round(half), -amount, zero_key()),
                    (1 + round(half) * 2, amount, zero_key(5, -1, 2))]
        first = -phase * period
        marks = [first + i * half for i in range(int((self.end - first) / half) + 2)]
        keys = [(1, amount * math.cos(2 * math.pi * phase), zero_key())]
        keys += [(1 + round(t), amount * (1 if i % 2 == 0 else -1), zero_key()) for i, t in enumerate(marks) if round(t) > 1]
        return keys

    # ---- layers ---------------------------------------------------------------------------------------------------

    def contents(self, nodes, rig):
        """Build a list of layers, wrapping loose shapes in layers of their own."""
        out = []
        for node in nodes:
            if node.word in SHAPES:
                out.append(self.loose_shape(node, rig))
            elif node.word in KINDS:
                try:
                    made = getattr(self, "make_" + node.word)(node, rig)
                except (TypeError, AttributeError, KeyError, IndexError, ZeroDivisionError, OverflowError) as error:
                    if os.environ.get("MOHO_SHOTS_DEBUG"):
                        raise
                    fail(node, f"something in this '{node.word}' does not fit together ({type(error).__name__}: {error})")
                if made:
                    out.append(made)
            elif node.word in LAYER or node.word in ("bone", "show", "talk", "walk", "run", "wave", "idle", "jump", "nod", "point"):
                continue
            else:
                known = sorted(SHAPES | KINDS | {"camera", "background", "size", "fps", "length", "prompt", "for", "let", "def", "if"})
                fail(node, f"unknown word '{node.word}'. Known: {', '.join(known)}, plus the ready-made parts")
        return out

    def loose_shape(self, node, rig):
        own = Node(node.word, [], node.line, block=node.block)
        lead = 0
        while lead < len(node.args) and not (isinstance(node.args[lead], Word) and node.args[lead] in STYLE | LAYER):
            lead += 1
        style, layer, target = node.args[:lead], [], None
        for v in node.args[lead:]:
            if isinstance(v, Word) and v in STYLE | LAYER and not (target and target[-1] in ("name", "bone", "bind", "blend")):
                target = style if v in STYLE else layer
            target.append(v)
        own.args = style
        own.children = [c for c in node.children if c.word not in LAYER]
        wrap = Node("layer", layer, node.line, [c for c in node.children if c.word in LAYER])
        box = shapes.bounds(self.outline(own)[0])
        center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        name = node.word
        return self.make_layer(wrap, rig, [own], center, name)

    def base(self, node, rig, kind, default_name, pivot=(0.0, 0.0), extra=(), start=0, moves=None):
        """The fields every Moho layer has, filled in from the attributes."""
        p = self.attributes(node, LAYER | set(extra), start)
        def flag(word):
            return word in p
        name = p["name"][0][0].word() if flag("name") else default_name
        pivot = p["pivot"][0][0].pair() if flag("pivot") else pivot
        at, at_keys = self.animated(p, "at", (0.0, 0.0), "pair")
        turn, turn_keys = self.animated(p, "turn", 0.0, "number")
        depth, depth_keys = self.animated(p, "depth", 0.0, "number")
        opacity, opacity_keys = self.animated(p, "opacity", 1.0, "number")
        blur, blur_keys = self.animated(p, "blur", 0.0, "number")
        shear, shear_keys = self.animated(p, "shear", 0.0, "number")
        scale, scale_keys = self.animated(p, "scale", (1.0, 1.0), "size")
        def busy(keys, word, prop):
            if keys:
                raise SceneError(f"line {p[word][0][1]}: '{word}' and a keyed '{prop}' both move this layer. "
                                 f"Put it in a group and give one of them to the group")
        def period(args, default=2.0):
            return self.frames(args.time(default=Time(default, True)))
        if moves:
            busy(at_keys, "at", "at")
            # A bigger figure takes bigger steps, or its feet would slide.
            at_keys = [(f, (at[0] + d[0] * scale[0], at[1] + d[1] * scale[1]), i) for f, d, i in moves]
        for word in ("bob", "shake"):
            if flag(word):
                busy(at_keys, word, "at")
                a = p[word][0][0]
                if word == "bob":
                    v = a.peek()
                    d = a.pair() if isinstance(v, tuple) else (0.0, a.number("a distance", 0.03))
                    t = period(a)
                    at_keys = [(f, (at[0] + d[0] * k, at[1] + d[1] * k), i) for f, k, i in self.cycle(t, 1.0, a.number("a phase", 0.0))]
                else:
                    d = a.number("an amount", 0.01)
                    at_keys = [(f, (at[0] + self.random.uniform(-d, d), at[1] + self.random.uniform(-d, d)), zero_key())
                               for f in range(1, self.end + 1, 2)]
        if flag("sway"):
            busy(turn_keys, "sway", "turn")
            a = p["sway"][0][0]
            d, t = a.number("degrees", 5.0), period(a)
            turn_keys = [(f, turn + k, i) for f, k, i in self.cycle(t, d, a.number("a phase", 0.0))]
        if flag("spin"):
            busy(turn_keys, "spin", "turn")
            a = p["spin"][0][0]
            way = -1 if isinstance(a.peek(), (int, float)) and a.peek() < 0 else 1
            if isinstance(a.peek(), Time) and a.peek().value < 0:
                way = -1
            v = a.next("the time for one turn")
            t = self.frames(Time(abs(v.value), v.seconds) if isinstance(v, Time) else Time(abs(v), False))
            turn_keys = [(1, turn, zero_key(0)), (1 + self.end, turn + way * 360 * self.end / t, zero_key(0))]
        if flag("pulse"):
            busy(scale_keys, "pulse", "scale")
            a = p["pulse"][0][0]
            d, t = a.number("an amount", 0.05), period(a)
            scale_keys = [(f, (scale[0] * (1 + k), scale[1] * (1 + k)), i) for f, k, i in self.cycle(t, d, a.number("a phase", 0.0))]
        if flag("popin"):
            busy(scale_keys, "popin", "scale")
            f = self.frame(p["popin"][0][0].time(default=Time(0, True)))
            n = round(self.fps / 6)
            tiny = (scale[0] * 0.001, scale[1] * 0.001)
            scale_keys = ([(1, tiny, zero_key(3))] if f > 1 else []) + [
                (f, tiny, zero_key(8)), (f + n, (scale[0] * 1.15, scale[1] * 1.15), zero_key()), (f + n + n // 2 + 1, scale, zero_key())]
        if flag("blink"):
            busy(scale_keys, "blink", "scale")
            t, f, scale_keys = period(p["blink"][0][0], 3.0), round(self.fps), [(1, scale, zero_key(0))]
            while f < self.end:
                shut = max(2, round(self.fps / 12))
                scale_keys += [(f, scale, zero_key(0)), (f + shut, (scale[0], scale[1] * 0.08), zero_key(0)), (f + 2 * shut, scale, zero_key(0))]
                f += max(3 * shut, round(t * self.random.uniform(0.7, 1.3)))
        for word, first, last in (("fadein", 0.0, 1.0), ("fadeout", 1.0, 0.0)):
            if flag(word):
                a = p[word][0][0]
                one, two = self.frame(a.time()), self.frame(a.time())
                fade = [(1, first * opacity, zero_key(0))] * (one > 1) + [(one, first * opacity, zero_key(0)), (two, last * opacity, zero_key(0))]
                opacity_keys = sorted({k[0]: k for k in opacity_keys + [f for f in fade if not (word == "fadeout" and f[0] == 1 and opacity_keys)]}.values())
        # Things placed deeper keep their size and place, but shift less when the camera moves.
        if depth_keys and (at_keys or scale_keys):
            raise SceneError(f"line {node.line}: a keyed 'depth' can't be combined with keyed 'at' or 'scale' on one layer; use a group")
        f0 = (CAMERA_Z - depth) / CAMERA_Z
        if f0 <= 0.02:
            raise SceneError(f"line {node.line}: depth must stay below {CAMERA_Z - 0.05:.2f}, where the camera stands")
        def place(q, d, f):
            return xyz((f * (q[0] + pivot[0]) - pivot[0], f * (q[1] + pivot[1]) - pivot[1], d))
        place_keys = [(f, place(q, depth, f0), i) for f, q, i in at_keys] or [(f, place(at, d, f0), i) for f, d, i in depth_keys]
        def eff(word, count):
            return p[word][0][0] if flag(word) else None
        def fx(on, **channels):
            return {"on": channel("Bool", on), **channels}
        s, o, sh = eff("shadow", 4), eff("outline", 2), eff("shade", 4)
        tint = p["tint"][0][0].color() if flag("tint") else (0, 0, 0, 1)
        dark, lined, shaded, cast = Color((0, 0, 0, 0.35)), Color((0, 0, 0, 1)), Color((0, 0, 0, 0.25)), eff("castshadow", 3)
        def soft(a, colour, dist, blurred, angle):
            c = a.color(default=colour) if a else colour
            return (channel("Color", rgba(c)), channel("Val", (a.number(default=dist) if a else dist) * PX),
                    channel("Val", (a.number(default=blurred) if a else blurred) * PX),
                    channel("Val", math.radians((a.number(default=angle) if a else angle) % 360)))
        sc, sd, sb, sa = soft(s, dark, 12.0, 10.0, 315.0)
        hc, hd, hb, ha = soft(sh, shaded, 14.0, 12.0, 315.0)
        cc = cast.color(default=dark) if cast else dark
        bone, subset = -1, ""
        if flag("bone"):
            bone = self.bone_id(rig, p["bone"][0][0].word(), p["bone"][0][1])
        if flag("flex"):
            if not all(isinstance(w, str) for v in p["flex"][0][0].items for w in ([v] if isinstance(v, str) else v if isinstance(v, tuple) else [v])):
                fail(node, "'flex' takes bone names, such as flex upper,lower")
            ids = [self.bone_id(rig, w, p["flex"][0][1]) for v in p["flex"][0][0].items for w in ([v] if isinstance(v, str) else v)]
            subset = "|".join(map(str, ids))
        trail = eff("trail", 1)
        masking = 0
        if flag("mask"):
            masking = 2
        if flag("cut"):
            masking = 5
        flips = [str(w) for a, _ in p.get("flip", []) for w in a.items]
        visible, visible_keys = self.animated(p, "visible", True, "yes")
        off = {"relativeTo": "Absolute", "path": ""}
        return p, {
            "type": kind, "name": name, "uuid": self.uid(name), "label_col": 0, "quality_flags": 4092,
            "animated_layer_effects": bool(opacity_keys or blur_keys), "origin": xy(pivot), "parent_bone": bone, "visible": not flag("hidden"),
            "shown_in_timeline": False, "consolidated_channels": False, "render_only": False, "edit_only": False,
            "scale_compensation": True, "scale_normalization": 1.0, "rotate_to_follow": False, "face_camera": False,
            "face_camera_mode": 2, "masking": masking, "mask_expansion": False,
            "blend_mode": self.pick(p, "blend", BLEND, 0), "camera_immune": flag("static"), "dof_immune": False,
            "layer_ref_uuid": "", "layer_ref_fileref": off, "layer_ref_path": "", "layer_ref_same_doc": False, "layer_ref_mod_date": 0,
            "flexi_bone_subset": subset, "flexi_bone_elbow": False, "timing_offset": 0, "follow_layer_uuid": "", "follow_curve": -1,
            "follow_bending": False, "distortion_layer_uuid": "", "random_num": self.random.randrange(1, 30000),
            "transforms": {
                "translation": channel("Vec3", place(at, depth, f0), place_keys),
                "scale": channel("Vec3", xyz((scale[0] * f0, scale[1] * f0, f0)),
                                 [(f, xyz((q[0] * f0, q[1] * f0, f0)), i) for f, q, i in scale_keys]),
                "rotation_x": channel("Val", 0.0), "rotation_y": channel("Val", 0.0),
                "rotation_z": channel("Val", math.radians(turn), [(f, math.radians(v), i) for f, v, i in turn_keys]),
                "flip_h": channel("Bool", "x" in flips), "flip_v": channel("Bool", "y" in flips),
                "shear": channel("Vec3", xyz((shear, 0, 0)), [(f, xyz((v, 0, 0)), i) for f, v, i in shear_keys]),
                "following": channel("Val", 0.0), "physics_nudge": channel("Vec2", xy((0, 0)))},
            "layer_effects": {
                "visibility": channel("Bool", visible, [(f, v, zero_key(3)) for f, v, _ in visible_keys]),
                "blur": channel("Val", blur * PX, [(f, v * PX, i) for f, v, i in blur_keys]),
                "alpha": channel("Val", opacity, opacity_keys), "ambient_occlusion": channel("Val", 0.0),
                "threshold": channel("Val", 0.0), "noise": channel("Val", 0.0), "pixelation": channel("Val", 0.0)},
            "layer_shadow": {**fx(s is not None, angle=sa, offset=sd, blur=sb, expansion=channel("Val", 0.0), color=sc,
                                  noise_amp=channel("Val", 0.0), noise_scale=channel("Val", 64.0), threshold=channel("Bool", False)),
                             "clip_to_group": False},
            "layer_shading": fx(sh is not None, angle=ha, offset=hd, blur=hb, contraction=channel("Val", 0.0), color=hc,
                                noise_amp=channel("Val", 0.0), noise_scale=channel("Val", 64.0), threshold=channel("Bool", False)),
            "perspective_shadow": fx(cast is not None, blur=channel("Val", (cast.number(default=6.0) if cast else 6.0) * PX),
                                     scale=channel("Val", cast.number(default=0.6) if cast else 0.6),
                                     shear=channel("Val", cast.number(default=0.6) if cast else 0.0),
                                     color=channel("Color", rgba(cc)), threshold=channel("Bool", False)),
            "motion_blur": fx(trail is not None, sub_frames=channel("Bool", True), frames=channel("Val", trail.number(default=6.0) if trail else 6.0),
                              skip=channel("Val", 1.0), alpha_start=channel("Val", 0.3), alpha_end=channel("Val", 0.1),
                              radius=channel("Val", 2 * PX), frame_percentage=channel("Val", 1.0), extended_frames=channel("Val", 0.0)),
            "layer_outline": fx(o is not None, color=channel("Color", rgba(o.color(default=lined) if o else lined)),
                                width=channel("Val", (o.number(default=4.0) if o else 4.0) * PX)),
            "layer_color": fx(flag("tint"), color=channel("Color", rgba(tint))),
            "timeline_markers": channel("String", ""),
            "physics": {"enabled": True, "static": False, "sleeping": False, "respawn": 0, "velocity": xy((0, 0)), "density": 1.0,
                        "friction": 0.3, "restitution": 0.5, "pivot": False, "enable_motor": False,
                        "motor_speed": channel("Val", 3.141593), "motor_torque": 10000.0, "force_field": False,
                        "force_field_vector": channel("Vec2", xy((0, 1)))},
            "layer_user_comments": "", "layer_user_tags": ""}

    def pick(self, props, word, table, default):
        if word not in props:
            return default
        args, line = props[word][0]
        name = args.word()
        if name not in table:
            raise SceneError(f"line {line}: {word} can be {', '.join(table)}, not '{name}'")
        return table[name]

    def bone_id(self, rig, name, line):
        if rig is None:
            raise SceneError(f"line {line}: bone '{name}' only works inside a rig")
        if name not in rig:
            raise SceneError(f"line {line}: the rig has no bone '{name}'. It has: {', '.join(rig)}")
        return rig[name]["id"]

    def group_fields(self, clip=False):
        return {"expanded": False, "group_mask": 2 if clip else 0, "depth_sort": False, "distance_sort": False,
                "layer_ordering": channel("String", ""), "enable_physics": channel("Bool", False),
                "gravity": xy((0, -10)), "use_baked_physics": False}

    def default_name(self, node, word):
        """An optional name right after the word: 'group tree {'."""
        if node.args and isinstance(node.args[0], str) and not (isinstance(node.args[0], Word) and node.args[0] in LAYER):
            return str(node.args[0]), 1
        return word, 0

    def make_group(self, node, rig):
        name, start = self.default_name(node, "group")
        p, layer = self.base(node, rig, "GroupLayer", name, start=start)
        inner = self.contents(node.children, rig)
        clip = "clip" in p or any(c["masking"] in (2, 5) for c in inner)
        if clip and inner and not any(c["masking"] == 2 for c in inner):
            inner[0]["masking"] = 2
        return {**layer, **self.group_fields(clip), "layers": inner}

    def make_layer(self, node, rig, shape_nodes=None, pivot=(0.0, 0.0), name=None):
        start = 0
        if name is None:
            name, start = self.default_name(node, "layer")
        p, layer = self.base(node, rig, "MeshLayer", name, pivot, start=start)
        if shape_nodes is None:
            shape_nodes = [c for c in node.children if c.word not in LAYER]
            for c in shape_nodes:
                if c.word not in SHAPES:
                    fail(c, f"a layer holds shapes only, not '{c.word}'. Use group for other layers")
        return {**layer, **self.mesh_fields(), "mesh": self.mesh(shape_nodes, rig, dense="flex" in p)}

    def mesh_fields(self):
        off = {"relativeTo": "Absolute", "path": ""}
        return {"noisy_shapes": False, "noisy_lines": False, "animated_noise": False, "extra_sketchy": False, "noise_amp": 0.008333,
                "noise_scale": 0.066667, "noise_interval": 1, "extra_lines": 0, "gap_filling": False, "exclude_lines_from_mask": False,
                "antialiasing": True, "fill_texture_fileref": off, "fill_texture_path": "", "line_texture_fileref": off,
                "line_texture_path": "", "3d_mode": 0,
                "3d_options": {"type": "Mesh3DOptions", "3d_shading_mode": 1, "3d_shading_density": 50, "3d_shading_color": rgba8((.25, .25, .25, 1)),
                               "3d_silhouette_edges": True, "3d_material_edges": True, "3d_crease_edges": True, "3d_crease_angle": 1.047198,
                               "3d_edge_extension": 0.0, "3d_backface_removal": False, "3d_reset_z": False}}

    # ---- drawing --------------------------------------------------------------------------------------------------

    def outline(self, node, allowed=STYLE):
        """Geometry of a shape statement. Returns (contours, index of the first style word)."""
        a, w = Args(node.args, node), node.word
        def spots():
            out = []
            while isinstance(a.peek(), (tuple, Point)) and not isinstance(a.peek(), Color):
                v = a.next()
                out.append(v if isinstance(v, Point) else Point(v))
            if len(out) < 2 or any(len(q.xy) != 2 or not all(isinstance(n, (int, float)) for n in q.xy) for q in out):
                fail(node, f"'{w}' needs at least two points such as 0,0 0.5,0.2")
            return out
        if w == "circle":
            c, r = a.pair("a centre"), a.number("a radius")
            made = [shapes.ellipse(*c, r, r)]
        elif w == "ellipse":
            made = [shapes.ellipse(*a.pair("a centre"), *a.pair("radii such as 0.3,0.1"), a.number(default=0.0))]
        elif w == "box":
            made = [shapes.box(*a.pair("a centre"), *a.pair("a width,height"), a.number(default=0.0))]
        elif w in ("poly", "lines"):
            made = [shapes.polygon([q.xy for q in spots()], w == "poly")]
        elif w in ("curve", "blob"):
            q = spots()
            made = [shapes.smooth([s.xy for s in q], [s.corner for s in q], w == "blob")]
            if w == "blob" and len(q) < 3:
                fail(node, "'blob' needs at least three points")
        elif w == "star":
            c, r = a.pair("a centre"), a.number("a radius")
            made = [shapes.star(*c, r, a.number("an inner radius"), int(a.number(default=5.0)), a.number(default=90.0))]
        elif w == "ngon":
            made = [shapes.regular(*a.pair("a centre"), a.number("a radius"), int(a.number("a number of sides")), a.number(default=90.0))]
        elif w == "line":
            made = [shapes.polygon([a.pair("a start"), a.pair("an end")], False)]
        elif w == "limb":
            p, q, one = a.pair("a start"), a.pair("an end"), a.number("a width")
            made = [shapes.limb(p, q, one, a.number(default=one))]
        elif w == "arc":
            c, r = a.pair("a centre"), a.peek()
            r = a.pair() if isinstance(r, tuple) else (a.number("a radius"),) * 2
            made = [shapes.arc(*c, *r, a.number("a start angle"), a.number("an end angle"))]
        elif w == "path":
            try:
                made = shapes.svg_path(a.word("path data in quotes"))
            except ValueError as error:
                fail(node, str(error))
            if isinstance(a.peek(), tuple) and len(a.peek()) == 4:
                view = a.next()
                made = shapes.fit(made, view, a.pair(default=(0.0, 0.0)), a.number(default=2.0))
            if not made:
                fail(node, "the path draws nothing")
        else:
            made = []
            for c in node.children:
                if c.word in SHAPES:
                    made += self.outline(c)[0]
            if not made:
                fail(node, "'shape' needs other shapes in its block")
        filled = [v for k, v in zip(node.args, node.args[1:]) if k in ("fill", "gradient") and isinstance(k, Word)]
        filled += [c.args[0] for c in node.children if c.word in ("fill", "gradient") and c.args]
        if filled and filled[0] != "none":
            for c in made:
                if not c.closed and len(c.anchors) > 2:
                    c.closed = True
                    if c.anchors[0].into is not None:
                        c.anchors[0].into, c.anchors[-1].out = c.anchors[0].p, c.anchors[-1].p
        if a.i < len(a.items) and not (isinstance(a.peek(), Word) and a.peek() in allowed):
            fail(node, f"'{w}' has something it can't use: {describe(a.peek())}. Style words are {', '.join(sorted(allowed))}")
        return made, a.i

    def mesh(self, nodes, rig, ready=None, dense=False):
        points, curves, made, order = [], [], [], []
        jobs = [(n, *self.outline(n)) for n in nodes] if ready is None else ready
        for node, contours, start in jobs:
            p = self.attributes(node, STYLE, start)
            morphs = [Node("morph", a.items, line) for a, line in p.get("morph", [])] + [c for c in node.children if c.word == "morph"]
            targets, how, loop = self.morphs(node, morphs, contours)
            if dense and not targets:
                contours = [shapes.subdivide(c, 0.09) for c in contours]
            bone = -2
            if "bind" in p:
                bone = self.bone_id(rig, p["bind"][0][0].word(), p["bind"][0][1])
            wobble = p["wobble"][0][0].number(default=0.004) if "wobble" in p else 0
            widths = [v for v in p["taper"][0][0].items] if "taper" in p else []
            if widths and (len(widths) < 2 or not all(isinstance(v, (int, float)) for v in widths)):
                fail(node, "'taper' needs two or more widths, such as taper 0 1 0")
            edges = {"curve": [], "segment": [], "flag": []}
            for ci, contour in enumerate(contours):
                rows = [shapes.points(contour)]
                rows += [shapes.line_up(rows[0], shapes.points(t[ci])) if contour.closed else shapes.points(t[ci]) for _, t in targets]
                if len({len(r) for r in rows}) > 1:
                    fail(node, "a morph must have the same number of points as the shape it starts from")
                index, curve_points = len(curves), []
                for i, row in enumerate(rows[0]):
                    def keyed(kind, column, make=float):
                        values = [make(r[i][column] if isinstance(column, int) else r[i][column]) for r in rows]
                        if all(v == values[0] for v in values):
                            return channel(kind, values[0])
                        keys = [(f, v, zero_key(how)) for (f, _), v in zip(targets, values[1:])]
                        if keys[0][0] > 1:
                            keys.insert(0, (1, values[0], zero_key(how)))
                        if loop:
                            keys[-1] = (*keys[-1][:2], zero_key(5, -1, 2))
                        return channel(kind, values[0], keys)
                    where = keyed("Vec2", slice(0, 2), xy)
                    if wobble and len(where["when"]) == 1:
                        where = channel("Vec2", where["val"][0], [(1, where["val"][0], zero_key(4, wobble, 0.5))])
                    n = len(rows[0])
                    t = i / max(1, n - 1 if not contour.closed else n) * (len(widths) - 1) if widths else 0
                    w = widths[int(t)] + (widths[min(int(t) + 1, len(widths) - 1)] - widths[int(t)]) * (t - int(t)) if widths else 1.0
                    curve_points.append({"point": len(points), "segments_on": True, "smoothness": keyed("Val", 2),
                                         "weight_in": keyed("Val", 3), "weight_out": keyed("Val", 4),
                                         "offset_in": keyed("Val", 5), "offset_out": keyed("Val", 6)})
                    points.append({"type": "Point", "position": where, "width": channel("Val", float(w)), "parent": bone,
                                   "selected": False, "colored": False, "color": channel("Color", rgba((1, 1, 1, 1))),
                                   "color_strength": channel("Val", 1.0), "curves": [{"curve": index, "curve_points": i}]})
                n = len(rows[0])
                curves.append({"type": "Curve", "num_points": n, "closed": contour.closed, "profile_layer_uuid": "", "profile_curve_id": -1,
                               "profile_repeat": 16, "points": curve_points, "start_percent": channel("Val", -0.1),
                               "end_percent": channel("Val", 1.1)})
                count = n if contour.closed else n - 1
                edges["curve"] += [index] * count
                edges["segment"] += list(range(count))
                edges["flag"] += [0] * count
            made.append(self.style(node, p, contours, edges, len(made)))
            order.append(str(len(made) - 1))
            if "line" in p and len(p["line"]) > 1:
                fail(node, "'line' is given twice")
        return {"type": "Mesh", "curve_interpretation": 1, "next_shape_id": len(made), "anim_shape_order": False,
                "shape_order": channel("String", "|".join(order)), "points": points, "curves": curves, "shapes": made, "groups": []}

    def morphs(self, node, morphs, contours):
        targets, how, loop = [], 1, False
        for m in morphs:
            a = Args(m.args, m)
            if isinstance(a.peek(), Word):
                while a:
                    w = a.word()
                    if w == "loop":
                        loop = True
                    else:
                        how = self.ease(w, m.line)
                continue
            f = self.frame(a.time())
            word = a.word("a shape to turn into, or 'start'")
            if word == "start":
                targets.append((f, contours))
            elif word in SHAPES - {"shape"}:
                targets.append((f, self.outline(Node(word, m.args[a.i:], m.line))[0]))
            else:
                fail(m, f"morph into one of {', '.join(sorted(SHAPES - {'shape'}))} or 'start', not '{word}'")
        if len({len(t) for _, t in targets} | {len(contours)}) > 1:
            fail(node, "a morph must have the same number of outlines as the shape it starts from")
        return sorted(targets, key=lambda t: t[0]), how, loop

    def style(self, node, p, contours, edges, number):
        closed = any(c.closed for c in contours)
        x0, y0, x1, y1 = shapes.bounds(contours)
        fill, fill_keys, has_fill = Color((0.6, 0.6, 0.6, 1)), [], closed
        off = lambda word: word in p and p[word][0][0].peek() == "none"
        if off("fill"):
            has_fill = False
        elif "fill" in p:
            fill, fill_keys = self.animated(p, "fill", None, "color")
            has_fill = True
        line, line_keys, width, has_line = Color((0, 0, 0, 1)), [], 3.0, False
        if "line" in p and not off("line"):
            a = p["line"][0][0]
            line, width, has_line = a.color(), a.number("a width in pixels", 3.0), True
        elif not closed and "line" not in p:
            has_line = True
        style = {
            "type": "Style", "name": "", "uuid": self.uid("style"), "define_fill_color": False,
            "fill_color": channel("Color", rgba(fill), [(f, rgba(c), i) for f, c, i in fill_keys]), "define_line_width": False,
            "line_width": width * PX, "define_line_col": False, "line_color": channel("Color", rgba(line)),
            "line_caps": 0 if "caps" in p and p["caps"][0][0].peek() == "flat" else 1, "brush_name": "", "brush_align": False,
            "brush_jitter": 6.283185, "brush_spacing": 0.25, "brush_angle_drift": 0.0, "brush_randomize": True,
            "brush_merged_alpha": False, "brush_tint": True, "brush_rand_order": True}
        effect = None
        offset, grow, spin = (0.0, 0.0), 1.0, 0.0
        if "gradient" in p:
            a, has_fill = p["gradient"][0][0], True
            kind = {"linear": 0, "radial": 1}.get(a.peek() if isinstance(a.peek(), str) else None)
            if kind is not None:
                a.next()
            stops = []
            while a:
                c = a.color(default=False)
                if not c:
                    break
                stops.append(c)
            if len(stops) < 2:
                fail(node, "'gradient' needs two or more colours, such as gradient linear #fff #f80 90")
            spin = a.number("an angle", 90.0)
            effect = (9, {"type": "SS_Gradient2", "gradient_type": kind or 0, "through_alpha": any(c[3] < 1 for c in stops), "gradients": [
                {"location": channel("Val", i / (len(stops) - 1)), "color": channel("Color", rgba(c))} for i, c in enumerate(stops)]})
            style["fill_color"] = channel("Color", rgba((*stops[0][:3], 1)))
            if not kind:
                # A linear gradient runs outward from the middle; move it to the near edge and stretch it across.
                c, n = math.cos(math.radians(spin)), math.sin(math.radians(spin))
                half = (abs(c) * (x1 - x0) + abs(n) * (y1 - y0)) / 2
                offset, grow = (-c * half, -n * half), 4 * half / max(x1 - x0, y1 - y0, 1e-6)
        elif "soft" in p:
            effect = (2, {"type": "SS_Soft", "blur_radius": channel("Val", p["soft"][0][0].number(default=6.0) * PX), "threshold": False})
        elif "crayon" in p:
            effect = (12, {"type": "SS_Crayon", "line_width": channel("Val", p["crayon"][0][0].number(default=3.0) * PX),
                          "density": channel("Val", 1.0), "clear_background": True, "reduce_randomization": True, "rand_seed": 17203})
        elif "halo" in p:
            a = p["halo"][0][0]
            c = a.color()
            effect = (4, {"type": "SS_Halo", "halo_radius": channel("Val", a.number(default=4.0) * PX),
                             "blur_radius": channel("Val", a.number(default=8.0) * PX), "halo_color": channel("Color", rgba(c)), "halo_only": False})
        elif "picture" in p:
            path = self.asset(p["picture"][0][0].word("an image path"), node)
            effect = (10, {"type": "SS_Texture2", "SS_Texture2FileRef": path, "path": path["path"], "fill_mode": 0, "through_alpha": False})
            has_fill = True
        if effect:
            style["fill_style_id"], style["fill_style"] = effect
        if "tone" in p:
            a = p["tone"][0][0]
            c = a.color(default=Color((0, 0, 0, 0.2)))
            slot = "fill_style2" if effect else "fill_style"
            style[slot + "_id"] = 0
            style[slot] = {"type": "SS_Shaded", "offset": channel("Val", a.number(default=8.0) * PX), "blur": channel("Val", a.number(default=6.0) * PX),
                           "angle": channel("Val", math.radians(a.number(default=315.0))), "color": channel("Color", rgba(c)),
                           "shadow_only": False, "threshold": False}
        if "sketchy" in p:
            style["line_style_id"] = 7
            style["line_style"] = {"type": "SS_Sketchy", "blur_radius": p["sketchy"][0][0].number(default=1.5) * PX}
        return {"type": "Shape", "name": "", "id": number, "selected": False, "has_fill": has_fill, "has_outline": has_line,
                "fill_allowed": closed or has_fill, "effect_scale": channel("Val", grow), "effect_rotation": channel("Val", math.radians(spin - 90)),
                "effect_offset": channel("Vec2", xy(offset)), "3d_thickness": channel("Val", 0.125), "edges": edges, "style": style,
                "inherited_style_name": "", "inherited_style2_name": ""}

    # ---- other layers ---------------------------------------------------------------------------------------------

    def make_text(self, node, rig):
        words = {"font", "size", "align", "spacing", "letters", "reveal"}
        if not node.args or not isinstance(node.args[0], str):
            fail(node, "'text' needs its words in quotes")
        p = self.attributes(node, LAYER | STYLE | words, 1)
        get = lambda word, kind, default: getattr(p[word][0][0], kind)() if word in p else default
        size = get("size", "number", 0.2)
        where = p.pop("at", None)
        rest, moved = self.animated({"at": where}, "at", (0.0, 0.0), "pair") if where else ((0.0, 0.0), [])
        try:
            found = fonts.layout(str(node.args[0]), get("font", "word", "Arial Bold"), size, (0, 0), get("align", "word", "center"),
                                 get("spacing", "number", 0.0))
        except SceneError as error:
            fail(node, str(error))
        except KeyError:
            fail(node, "align can be left, center or right")
        if not found:
            fail(node, "the text has nothing to draw")
        def strip(keep):
            """The statement again with only some of its attributes."""
            args, on = [], False
            for before, v in zip(node.args, node.args[1:]):
                if isinstance(v, Word) and v in LAYER | STYLE | words and before not in ("name", "bone", "bind", "blend"):
                    on = v in keep
                if on:
                    args.append(v)
            return args
        styled = strip(STYLE) or [Word("fill"), Color((0.1, 0.1, 0.1, 1))]
        kids = [c for c in node.children if c.word in STYLE]
        look = Node("shape", styled, node.line, kids)
        outer = Node("layer", strip(LAYER), node.line, [c for c in node.children if c.word in LAYER])
        name = str(node.args[0]).split("\n")[0][:30] or "text"
        if "letters" not in p and "reveal" not in p:
            return self.with_mesh(outer, rig, name, [(look, [c for _, cs in found for c in cs], 0)])
        p2, group = self.base(outer, rig, "GroupLayer", name)
        inner, step, first, how = [], self.frames(Time(0.06, True)), 1, None
        if "reveal" in p:
            a = p["reveal"][0][0]
            how = a.word("type, pop, rise or fade")
            first, step = self.frame(a.time(default=Time(0, True))), self.frames(a.time(default=Time(0.06, True)))
        for i, (letter, contours) in enumerate(found):
            x0, y0, x1, y1 = shapes.bounds(contours)
            f = first + i * step
            t = lambda n: Time(float(n), False)
            motions = {None: [], "type": [Word("visible"), Key(t(1), Word("no")), Key(t(max(2, f)), Word("yes"))], "pop": [Word("popin"), t(f)],
                       "fade": [Word("fadein"), t(f), t(f + step * 4)],
                       "rise": [Word("fadein"), t(f), t(f + step * 3), Word("at"), Key(t(f), (0.0, -size)), Key(t(f + step * 5), (0.0, 0.0)), Word("out")]}
            if how not in motions:
                fail(node, f"reveal can be type, pop, rise or fade, not '{how}'")
            one = Node("layer", motions[how], node.line)
            inner.append(self.with_mesh(one, rig, letter, [(look, contours, 0)], ((x0 + x1) / 2, y0)))
        return {**group, **self.group_fields(), "layers": inner}

    def with_mesh(self, node, rig, name, ready, pivot=(0.0, 0.0)):
        _, layer = self.base(node, rig, "MeshLayer", name, pivot)
        return {**layer, **self.mesh_fields(), "mesh": self.mesh([], rig, ready)}

    def outside(self, text, node):
        try:
            path = local(text)
        except ValueError as error:
            fail(node, str(error))
        return path if path.is_absolute() else self.folder / path

    def asset(self, text, node):
        """Copy an outside file next to the project, so the project can be moved."""
        path = self.outside(text, node)
        if not path.is_file():
            fail(node, f"file not found: {path}")
        name, taken = path.name, {k.lower(): v for k, v in self.media.items()}
        while taken.get(name.lower(), path) != path:
            name = "_" + name
        self.media[name] = path
        return {"relativeTo": "Project", "path": f"media/{name}"}

    def make_image(self, node, rig):
        if not node.args or not isinstance(node.args[0], str):
            fail(node, "'image' needs a file path in quotes")
        p, layer = self.base(node, rig, "ImageLayer", Path(node.args[0]).stem, extra={"size"}, start=1)
        ref = self.asset(node.args[0], node)
        try:
            with Image.open(self.media[Path(ref["path"]).name]) as picture:
                w, h = picture.size
        except (OSError, ValueError, Image.DecompressionBombError):
            fail(node, "that image can't be read")
        height = p["size"][0][0].number() if "size" in p else 1.0
        return {**layer, **self.picture_fields(ref, height * w / h, height)}

    def picture_fields(self, ref, width, height):
        box = {"top": 0, "left": 0, "right": 0, "bottom": 0}
        return {"image_fileref": ref, "image_path": ref["path"], "psd_layer": 0, "psd_layerid": -2, "quality_level": 1,
                "interpreted_fps": -1.0, "avi_alpha": False, "movie_looping": False, "reverse_movie": False, "persist_first_frame": False,
                "persist_last_frame": False, "toon_effect": False, "toon_min_edge_threshold": 216, "toon_max_edge_threshold": 220,
                "toon_gray_threshold": 96, "toon_black_threshold": 32, "toon_saturation": 60, "toon_lightness": 0, "toon_quantize": 6,
                "sampling_mode": 1, "premultiplied_movie": False, "psd_layer_bounds": box, "width": float(width), "height": float(height),
                "image_cropped": False, "image_cropping_min": xyz((0, 0, 0)), "image_cropping_max": xyz((1, 1, 0))}

    WASH = {"fill", "blend", "soft", "strength", "edge", "grain", "flow", "ragged", "inside", "dry"}

    def make_watercolor(self, node, rig):
        """Shapes painted as a watercolor picture. With 'flex' a hidden mesh lets the bones bend it."""
        name, start = self.default_name(node, "watercolor")
        extra = {"quality", "defocus", "mesh"}
        p, layer = self.base(node, rig, "ImageLayer", name, extra=extra, start=start)
        jobs, queue = [], list(node.children)
        while queue:
            c = queue.pop(0)
            if c.word == "group" and (not c.args or c.args[0] == "name" and len(c.args) == 2):
                queue[:0] = c.children             # a def used inside the painting
            elif c.word in SHAPES:
                jobs.append((c, *self.outline(c, self.WASH)))
            elif c.word not in LAYER | extra:
                fail(c, f"'watercolor' holds shapes and defs made of shapes, not '{c.word}'. Place and turn the whole watercolor instead")
        if not jobs:
            fail(node, "'watercolor' needs shapes in its block")
        number = lambda word, default: p[word][0][0].number() if word in p else default
        quality, defocus = number("quality", 1.0), number("defocus", 0.0)
        if not 0.1 <= quality <= 4 or not 0 <= defocus <= 60:
            fail(node, "quality goes from 0.1 to 4 and defocus from 0 to 60")
        washes, spread = [], 0.0
        for c, contours, at in jobs:
            q = self.attributes(c, self.WASH, at)
            get = lambda word, default: q[word][0][0].number() if word in q else default
            if "blend" in q:
                a, colors = q["blend"][0][0], []
                while a and as_color(a.peek()):
                    colors.append(a.color())
                if len(colors) < 2:
                    fail(c, "'blend' needs two or more colours and an angle, such as blend #fa8 #63a 90")
                angle = a.number(default=90.0)
            else:
                colors, angle = [q["fill"][0][0].color() if "fill" in q else Color((0.5, 0.5, 0.5, 1))], 90.0
            wash = dict(colors=[tuple(v) for v in colors], angle=angle, soft=get("soft", 2.0), strength=get("strength", 1.0), edge=get("edge", 0.35),
                        grain=get("grain", 0.3), flow=get("flow", 0.5), wobble=get("ragged", 7.0), inside="inside" in q, dry=get("dry", 0.0))
            if not 0 <= wash["soft"] <= 200:
                fail(c, "soft goes from 0 to 200")
            washes.append((contours, wash))
            if not wash["inside"]:
                spread = max(spread, wash["soft"] * 3 + wash["wobble"])
        boxes = [shapes.bounds(k) for (_, k, _), (_, w) in zip(jobs, washes) if not w["inside"]] or [shapes.bounds(jobs[0][1])]
        # The picture is centred on 0,0, so its layer needs no offset of its own and bones line up.
        pad = (spread + defocus * 4.5) / 540 + 0.01
        half = [max(max(abs(b[i]), abs(b[i + 2])) for b in boxes) + pad for i in (0, 1)]
        x0, y0, x1, y1 = min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad, max(b[2] for b in boxes) + pad, max(b[3] for b in boxes) + pad
        if not max(x1 - x0, y1 - y0) <= 20:
            fail(node, "a watercolor can be at most 20 units wide")
        # Megapixels of paint, so a scene can't keep the computer busy for hours.
        scale = min(paint.SCALE * quality, paint.LIMIT / max(x1 - x0, y1 - y0))
        self.paint += sum((b[2] - b[0] + 0.1) * (b[3] - b[1] + 0.1) for b in (shapes.bounds(k) for _, k, _ in jobs)) * scale * scale / 1e6
        if self.paint > 400:
            fail(node, "that is too much painting for one scene. Use a lower 'quality', smaller areas or fewer shapes")
        recipe = repr((quality, defocus, (x0, y0, x1, y1), [([paint.flatten(k) for k in c], sorted(w.items())) for c, w in washes], node.word, "v1"))
        key = hashlib.sha256(recipe.encode()).hexdigest()[:16]
        file = file_name(name) + f"_{key}.png"
        if file not in self.paintings:
            sheet = None
            old = self.folder / "media" / file
            if old.is_file():
                data = old.read_bytes()
            else:
                sheet = paint.Sheet((x0, y0, x1, y1), quality, int(key[:8], 16))
                for contours, wash in washes:
                    sheet.wash(contours, **wash)
                store = io.BytesIO()
                sheet.image(defocus).save(store, "PNG", compress_level=3)
                data = store.getvalue()
            self.paintings[file] = data
        middle = ((x0 + x1) / 2, (y0 + y1) / 2)
        ref = {"relativeTo": "Project", "path": f"media/{file}"}
        picture = self.picture_fields(ref, x1 - x0, y1 - y0)
        if not ("flex" in p or "mesh" in p):
            # Offset the picture inside a group, which carries every property the scene gave this layer.
            _, inner = self.base(Node("watercolor", [Word("at"), middle], node.line), rig, "ImageLayer", name)
            layer["type"] = "GroupLayer"
            return {**layer, **self.group_fields(), "layers": [{**inner, **picture}]}
        with Image.open(io.BytesIO(self.paintings[file])) as im:
            import numpy
            alpha = numpy.asarray(im.getchannel("A")) > 6
        step = number("mesh", 0.06)
        if not step > 0 or (x1 - x0) * (y1 - y0) / step ** 2 > 40000:
            fail(node, "that mesh is too fine; use a larger 'mesh' step")
        points, triangles = paint.grid(alpha, (x0, y0, x1, y1), step)
        if len(points) > 4000:
            fail(node, "that mesh is too fine; use a larger 'mesh' step")
        _, warp = self.base(Node("watercolor", [Word("name"), Word(name + "_warp")], node.line), rig, "MeshLayer", name + "_warp")
        warp.update(flexi_bone_subset=layer["flexi_bone_subset"], edit_only=True, render_only=True)
        warp = {**warp, **self.mesh_fields(), "mesh": self.warp_mesh(points, triangles)}
        _, inner = self.base(Node("watercolor", [Word("at"), middle], node.line), rig, "ImageLayer", name)
        inner.update(parent_bone=-3, distortion_layer_uuid=warp["uuid"])
        layer.update(type="GroupLayer", flexi_bone_subset="")
        return {**layer, **self.group_fields(), "layers": [warp, {**inner, **picture}]}

    def warp_mesh(self, places, triangles):
        """Points and three-sided shapes in the form Moho uses to warp images."""
        edges, curves, made, uses = {}, [], [], [[] for _ in places]
        for tri in triangles:
            for a, b in zip(tri, tri[1:] + tri[:1]):
                pair = (min(a, b), max(a, b))
                if pair not in edges:
                    edges[pair] = len(curves)
                    for i, q in enumerate(pair):
                        uses[q].append({"curve": len(curves), "curve_points": i})
                    curves.append({"type": "Curve", "num_points": 2, "closed": False, "profile_layer_uuid": "", "profile_curve_id": -1,
                                   "profile_repeat": 16, "points": [{"point": q, "segments_on": True, "smoothness": channel("Val", 0.0),
                                   "weight_in": channel("Val", 1.0), "weight_out": channel("Val", 1.0), "offset_in": channel("Val", 0.0),
                                   "offset_out": channel("Val", 0.0)} for q in pair],
                                   "start_percent": channel("Val", -0.1), "end_percent": channel("Val", 1.1)})
        plain = Node("shape", [], 0)
        look = None
        for tri in triangles:
            ids = [edges[min(a, b), max(a, b)] for a, b in zip(tri, tri[1:] + tri[:1])]
            parts = {"curve": ids, "segment": [0, 0, 0], "flag": [0, 0, 0]}
            if look is None:
                look = self.style(plain, {}, [shapes.polygon([places[i] for i in tri])], parts, 0)
            made.append({**look, "id": len(made), "edges": parts})
        points = [{"type": "Point", "position": channel("Vec2", xy(q)), "width": channel("Val", 1.0), "parent": -2, "selected": False,
                   "colored": False, "color": channel("Color", rgba((1, 1, 1, 1))), "color_strength": channel("Val", 1.0), "curves": u}
                  for q, u in zip(places, uses)]
        return {"type": "Mesh", "curve_interpretation": 1, "next_shape_id": len(made), "anim_shape_order": False,
                "shape_order": channel("String", "|".join(str(i) for i in range(len(made)))), "points": points, "curves": curves,
                "shapes": made, "groups": []}

    def make_sound(self, node, rig):
        if not node.args or not isinstance(node.args[0], str):
            fail(node, "'sound' needs a file path in quotes")
        self.outside(node.args[0], node)
        if Path(node.args[0]).suffix.lower() not in SOUNDS:
            fail(node, f"'sound' takes {', '.join(sorted(SOUNDS))} files")
        p, layer = self.base(node, rig, "AudioLayer", Path(node.args[0]).stem, extra={"start", "volume"}, start=1)
        ref = self.asset(node.args[0], node)
        start = self.frame(p["start"][0][0].time()) if "start" in p else 1
        volume = p["volume"][0][0].number() if "volume" in p else 1.0
        return {**layer, "timing_offset": start - 1, "audio_fileref": ref, "audio_path": ref["path"], "spatial_positioning": False,
                "audio_level": channel("Val", volume), "audio_jump": channel("Val", 0.0), "audio_text": ""}

    def make_note(self, node, rig):
        _, layer = self.base(Node("note", [], node.line), rig, "NoteLayer", "note")
        return {**layer, "text": " ".join(map(str, node.args)), "edit_only": True}

    def make_particles(self, node, rig):
        words = {"count", "life", "area", "speed", "direction", "gravity", "wind", "drag", "burst", "from", "until", "aim", "seed"}
        name, start = self.default_name(node, "particles")
        p, layer = self.base(node, rig, "ParticleLayer", name, extra=words, start=start)
        inner = self.contents([c for c in node.children if c.word not in words], rig)
        if not inner:
            fail(node, "'particles' needs something to emit in its block")
        def two(word, first, second):
            if word not in p:
                return first, second
            a = p[word][0][0]
            return a.number(default=first), a.number(default=second)
        count = int(p["count"][0][0].number()) if "count" in p else 60
        if not 1 <= count <= 20000:
            fail(node, "count must be between 1 and 20000")
        life = self.frames(p["life"][0][0].time()) if "life" in p else round(self.fps * 2)
        area = p["area"][0][0].pair() if "area" in p else (0.0, 0.0)
        speed, spread = two("speed", 0.5, 0.15)
        heading, cone = two("direction", 90.0, 20.0)
        fall = p["gravity"][0][0].number() if "gravity" in p else 0.0
        wind = p["wind"][0][0].number() if "wind" in p else 0.0
        on, on_keys = True, []
        if "from" in p:
            on, on_keys = False, [(1, False, zero_key(3)), (max(2, self.frame(p["from"][0][0].time())), True, zero_key(3))]
        if "until" in p:
            on_keys = (on_keys or [(1, True, zero_key(3))]) + [(self.frame(p["until"][0][0].time()), False, zero_key(3))]
        if "burst" in p:
            f = self.frame(p["burst"][0][0].time(default=Time(0, True)))
            on, on_keys = False, ([(1, False, zero_key(3))] if f > 1 else []) + [(f, True, zero_key(3)), (f + 2, False, zero_key(3))]
            # Moho gives birth evenly over one lifetime, so a burst needs a larger pool to release enough at once.
            count = min(20000, max(count, round(count * life / 2)))
        return {**layer, **self.group_fields(), "layers": inner, "num_particles": count, "preview_particles": min(count, 50),
                "use_base_as_source": False, "particle_lifetime": life, "seed": int(p["seed"][0][0].number()) if "seed" in p else 7088464,
                "orient_particles": "aim" in p, "free_floating": True, "evenly_spaced": False, "random_start_time": False,
                "source_shape": xyz((area[0], area[1], 0)), "start_dir": math.radians(heading), "start_spread": math.radians(cone) / 2,
                "velocity": speed, "velocity_spread": spread, "damping": p["drag"][0][0].number() if "drag" in p else 0.0,
                "accel_angle": math.atan2(-fall, wind) % (2 * math.pi) if fall or wind else 0.0, "accel_rate": math.hypot(fall, wind),
                "start_full": "burst" not in p and "from" not in p, "particle_activation": channel("Bool", on, on_keys)}

    def make_switch(self, node, rig):
        name, start = self.default_name(node, "switch")
        p, layer = self.base(node, rig, "SwitchLayer", name, extra={"show"}, start=start)
        inner = self.contents([c for c in node.children if c.word not in ("show", "talk")], rig)
        names = [c["name"] for c in inner]
        if not names or len(set(names)) < len(names):
            fail(node, "'switch' needs layers with different names, such as 'layer open { ... }'")
        first, keys = names[0], {}
        for args, line in p.get("show", []):
            for v in args.items:
                f, v = (self.frame(v.time), v.value) if isinstance(v, Key) else (0, v)
                if v not in names:
                    raise SceneError(f"line {line}: switch '{name}' has no '{v}'. It has: {', '.join(names)}")
                if f:
                    keys[f] = str(v)
                else:
                    first = str(v)
        for c in node.children:
            if c.word == "talk":
                a = Args(c.args, c)
                begin, said = self.frame(a.time()), a.word("the words in quotes")
                length = self.frames(a.time(default=Time(len(said) * 0.065, True)))
                try:
                    keys.update(motion.talk(said, begin, length, names, first))
                except ValueError as error:
                    fail(c, str(error))
        timed = [(f, keys[f], zero_key(3)) for f in sorted(keys)]
        if timed and timed[0][0] > 1:
            timed.insert(0, (1, first, zero_key(3)))
        return {**layer, "expanded": False, "layers": inner, "frame_by_frame": False, "previewAlignment": 0, "switch_data": "",
                "switch_interpolation": False, "switch_keys": channel("String", first, timed),
                "skeleton": {"type": "Skeleton", "binding_mode": 1, "bones": [], "bones_groups": []}}

    def make_rig(self, node, rig):
        name, start = self.default_name(node, "rig")
        bones = {}
        for c in node.children:
            if c.word == "bone" and "from" in c.args[1:3]:
                self.read_bone(c, bones)
        if not bones:
            fail(node, "'rig' needs bones, such as 'bone arm from 0,0.4 to 0.3,0.4'")
        moves = None
        for c in node.children:
            if c.word in motion.ACTIONS:
                a = Args(c.args, c)
                try:
                    moves = motion.act(c.word, a, bones, self) or moves
                except ValueError as error:
                    fail(c, str(error))
        p, layer = self.base(Node("rig", node.args, node.line, [c for c in node.children if c.word != "bone"]), rig, "BoneLayer", name,
                             start=start, moves=moves)
        inner = self.contents([c for c in node.children if c.word != "bone" and c.word not in motion.ACTIONS], bones)
        return {**layer, **self.group_fields("clip" in p), "layers": inner, "grandpa_bone": True,
                "wind": {"direction": channel("Val", 0.0), "strength": channel("Val", 100.0),
                         "turbulence_amplitude": channel("Val", 0.8), "turbulence_frequency": channel("Val", 2.0)},
                "skeleton": {"type": "Skeleton", "binding_mode": 1, "bones": [self.bone(b, bones) for b in bones.values()], "bones_groups": []}}

    def read_bone(self, node, bones):
        words = {"from", "to", "parent", "strength", "turn", "shift", "stretch", "springy", "limits", "follow", "target", "wind", "sway"}
        name = str(node.args[0])
        if name in bones:
            fail(node, f"bone '{name}' is defined twice")
        p = self.attributes(node, words, 1)
        if "from" not in p or "to" not in p:
            fail(node, "write 'bone name from x,y to x,y'")
        a, b = p["from"][0][0].pair(), p["to"][0][0].pair()
        parent = p["parent"][0][0].word() if "parent" in p else None
        if parent is not None and parent not in bones:
            fail(node, f"parent bone '{parent}' must be defined first")
        bone = {"id": len(bones), "name": name, "from": a, "length": math.dist(a, b), "parent": parent, "props": p, "line": node.line,
                "angle": math.atan2(b[1] - a[1], b[0] - a[0]) if a != b else 0.0, "turn": [], "shift": []}
        rest, bone["turn"] = self.animated({"turn": p.get("turn", [])}, "turn", 0.0, "number")
        if any(not isinstance(u[0].items[0], Key) for u in p.get("turn", []) if u[0].items):
            bone["turn"] = bone["turn"] or [(1, rest, zero_key())]
        _, bone["shift"] = self.animated({"shift": p.get("shift", [])}, "shift", (0.0, 0.0), "pair")
        if "sway" in p:
            s = p["sway"][0][0]
            d, t = s.number(default=5.0), self.frames(s.time(default=Time(2, True)))
            bone["turn"] = self.cycle(t, d, s.number(default=0.0))
        bones[name] = bone

    def bone(self, b, bones):
        p, parent = b["props"], bones.get(b["parent"])
        x, y = b["from"]
        angle = b["angle"]
        if parent:
            dx, dy = x - parent["from"][0], y - parent["from"][1]
            c, s = math.cos(-parent["angle"]), math.sin(-parent["angle"])
            x, y, angle = dx * c - dy * s, dx * s + dy * c, angle - parent["angle"]
            turned = lambda q: (q[0] * c - q[1] * s, q[0] * s + q[1] * c)
        else:
            turned = lambda q: q
        angle %= 2 * math.pi
        stretch, stretch_keys = self.animated({"stretch": p.get("stretch", [])}, "stretch", 1.0, "number")
        def other(word):
            return self.bone_id(bones, p[word][0][0].word(), p[word][0][1]) if word in p else -1
        spring = p["springy"][0][0] if "springy" in p else None
        torque, springs, damp = (spring.number(default=2.0), spring.number(default=2.0), spring.number(default=1.0)) if spring else (2.0, 2.0, 1.0)
        low, high = (p["limits"][0][0].number(), p["limits"][0][0].number()) if "limits" in p else (-70.0, 70.0)
        follow = other("follow")
        amount = p["follow"][0][0].number(default=1.0) if "follow" in p else 1.0
        shifts = [(f, xy((x + turned(q)[0], y + turned(q)[1])), i) for f, q, i in b["shift"]]
        return {
            "type": "Bone", "name": b["name"], "parent": parent["id"] if parent else -1, "angle_control_parent": follow,
            "angle_control_scale": amount, "pos_control_parent": -1, "pos_control_scale": xy((1, 1)), "scale_control_parent": -1,
            "scale_control_scale": 1.0, "selected": False, "hidden": False, "shy": False, "length": b["length"],
            "strength": p["strength"][0][0].number() if "strength" in p else max(0.02, b["length"] * 0.35), "ignored_by_ik": False,
            "physics_radius": -1.0, "physics_return_to_zero": False, "physics_motor_speed": channel("Val", 0.0), "bone_tags": 0,
            "bone_label_showing": False, "bone_enable_arc_solver": False, "physics_torque": 10.0, "physics_lock_tip": False,
            "offset": xy((0, 0)), "fixed_angle": False, "scaling_mode": 0, "squash_stretch_scaling": 1.0, "max_auto_scaling": 1.0,
            "constraints": "limits" in p, "min_constraint": math.radians(low), "max_constraint": math.radians(high),
            "bone_dynamics": channel("Bool", bool(spring)), "wind_dynamics": "wind" in p, "torque_force": torque, "spring_force": springs,
            "damping_force": damp, "anim_pos": channel("Vec2", xy((x, y)), shifts),
            "anim_angle": channel("Val", angle, [(f, angle + math.radians(v), i) for f, v, i in b["turn"]]),
            "anim_scale": channel("Val", stretch, stretch_keys), "flip_h": channel("Bool", False), "flip_v": channel("Bool", False),
            "target_bone": channel("Val", float(other("target"))), "anim_parent": channel("Val", float(parent["id"] if parent else -1)),
            "ik_lock": channel("Bool", False), "ik_parent_target": channel("Vec2", xy((0, 0))), "ik_global_angle": channel("Val", 0.0)}

    def make_use(self, node, rig):
        """Bring in layers from another Moho project."""
        from .project import read_project, repath
        if not node.args or not isinstance(node.args[0], str):
            fail(node, "'use' needs a .moho file in quotes, then a layer name if you want just one")
        path = self.outside(node.args[0], node)
        start, wanted = 1, None
        if len(node.args) > 1 and isinstance(node.args[1], str) and node.args[1] not in LAYER:
            wanted, start = str(node.args[1]), 2
        try:
            document = read_project(path)
            safe_project(path, document)
            layers = document["layers"]
        except (OSError, ValueError) as error:
            fail(node, f"can't open {path}: {error}")
        if wanted:
            def seek(ls):
                for one in ls:
                    hit = one if one["name"] == wanted else seek(one.get("layers", []))
                    if hit:
                        return hit
            hit = seek(layers)
            if not hit:
                fail(node, f"no layer '{wanted}' in {path.name}. At the top: {', '.join(l['name'] for l in layers[:20])}")
            layers = [hit]
        layers = copy.deepcopy(layers)
        repath(layers, path.parent)
        _, group = self.base(node, rig, "GroupLayer", wanted or path.stem, start=start)
        return {**group, **self.group_fields(), "layers": layers}

    def make_script(self, node, rig):
        """A Lua function that Moho runs for this group on every frame, also in background renders."""
        if node.block is None:
            fail(node, "'script' needs Lua code in its block")
        if os.environ.get("MOHO_SHOTS_LUA") == "0":
            fail(node, "Lua scripts are switched off on this computer (MOHO_SHOTS_LUA=0)")
        name, start = self.default_name(node, "script")
        layer = self.with_mesh(Node("script", node.args[start:], node.line), rig, name, [])
        file = file_name(name) + f"_{len(self.scripts)}.lua"
        self.scripts.append((file, node.block))
        ref = {"relativeTo": "Project", "path": f"media/{file}"}
        return {**layer, "layer_script_fileref": ref, "layer_script_path": ref["path"], "layer_script": ref["path"]}

    # ---- saving ---------------------------------------------------------------------------------------------------

    def save(self, path):
        document = self.build()
        path = Path(path)
        try:
            text = json.dumps(document, separators=(",", ":"), allow_nan=False)
        except ValueError:
            raise SceneError("a number in the scene is endless or undefined. Look for a division by almost zero or a huge exp()") from None
        path.parent.mkdir(parents=True, exist_ok=True)
        media = path.parent / "media"
        if self.media or self.scripts or self.paintings:
            media.mkdir(exist_ok=True)
        for old in media.glob("*.lua.log"):
            old.unlink()
        for name, source in self.media.items():
            if source.resolve() != (media / name).resolve():
                shutil.copyfile(source, media / name)
        for name, data in self.paintings.items():
            if not (media / name).is_file():
                (media / name).write_bytes(data)
        if len(list(path.parent.glob("*.moho"))) <= 1:
            # Paintings of earlier versions, unless another project here may still use them.
            for old in media.glob("*.png"):
                if re.fullmatch(r"[A-Za-z0-9_]{1,40}_[0-9a-f]{16}\.png", old.name) and old.name not in self.paintings and old.name not in self.media:
                    old.unlink()
        for name, body in self.scripts:
            if "function LayerScript" not in body:
                helpers = (Path(__file__).parent / "helpers.lua").read_text(encoding="utf-8")
                body = f'_log = "media/{name}.log"\n{helpers}\nfunction Frame(moho)\n{body}\nend\n'
            (media / name).write_text(body, encoding="utf-8")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
            out.writestr("Project.mohoproj", text)
        return document


def file_name(name):
    return "".join(c if c.isascii() and c.isalnum() else "_" for c in name)[:40]


def _size(self, want="a size", default=None):
    v = self.peek()
    if isinstance(v, (int, float)):
        self.next()
        return (float(v), float(v))
    return self.pair("a size such as 1.2 or 1.2,0.8")


def _yes(self):
    v = self.next("yes or no")
    if str(v) not in ("yes", "no", "True", "False"):
        fail(self.node, f"expected yes or no, got {describe(v)}")
    return str(v) in ("yes", "True")


Args.size, Args.yes = _size, _yes
