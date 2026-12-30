"""Scene language: one statement per line, blocks in braces, plain words and values."""
import ast
import math
import random
import re
from dataclasses import dataclass, field

from PIL import ImageColor


class SceneError(Exception):
    """A problem the writer of the scene can fix."""


class Word(str):
    pass


class Color(tuple):
    pass


@dataclass
class Time:
    """A length of time: seconds when written 1.5s, else frames."""
    value: float
    seconds: bool


@dataclass
class Key:
    time: Time
    value: object
    ease: str | None = None


@dataclass
class Point:
    xy: tuple
    corner: bool = False


@dataclass
class Node:
    word: str
    args: list
    line: int
    children: list = field(default_factory=list)
    block: str | None = None


PLAIN = re.compile(r'[^\s"()]+')
QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
NUMBER = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)")
MATH = {n: getattr(math, n) for n in ("sin", "cos", "tan", "atan2", "sqrt", "floor", "ceil", "exp", "log", "hypot", "radians")}
MATH |= {"x": lambda p: p[0], "y": lambda p: p[1], "abs": abs, "min": min, "max": max, "round": round, "int": int, "pi": math.pi}
RAW = {"script"}
RESERVED = set()    # attribute words, filled in by build.py


def evaluate(text, env, line):
    """Work out an arithmetic expression, with no access to anything but numbers."""
    def go(n):
        if isinstance(n, ast.Expression):
            return go(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str)):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in env:
                return env[n.id]
            if n.id in MATH and not callable(MATH[n.id]):
                return MATH[n.id]
            raise SceneError(f"line {line}: '{n.id}' has no value here")
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd, ast.Not)):
            v = go(n.operand)
            return -v if isinstance(n.op, ast.USub) else (not v) if isinstance(n.op, ast.Not) else v
        if isinstance(n, ast.BinOp):
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 64 or abs(a) > 1e6):
                raise SceneError(f"line {line}: that power is too large")
            ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
                   ast.Mod: lambda: a % b, ast.FloorDiv: lambda: a // b, ast.Pow: lambda: a ** b}
            if type(n.op) in ops and isinstance(a, (int, float)) and isinstance(b, (int, float)):
                return ops[type(n.op)]()
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            a, b = go(n.left), go(n.comparators[0])
            ops = {ast.Lt: a < b, ast.Gt: a > b, ast.LtE: a <= b, ast.GtE: a >= b, ast.Eq: a == b, ast.NotEq: a != b}
            return ops[type(n.ops[0])]
        if isinstance(n, ast.IfExp):
            return go(n.body) if go(n.test) else go(n.orelse)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            args = [go(a) for a in n.args]
            if n.func.id == "rand":
                low, high = ([0, 1] if not args else [0, args[0]] if len(args) == 1 else args[:2])
                return env["__random__"].uniform(low, high)
            if n.func.id == "pick" and args:
                return env["__random__"].choice(args)
            if callable(MATH.get(n.func.id)):
                return MATH[n.func.id](*args)
        raise SceneError(f"line {line}: can't work out '{text}'")
    try:
        result = go(ast.parse(text.strip(), mode="eval"))
        if isinstance(result, (int, float)) and not abs(result) < 1e12:
            raise SceneError(f"line {line}: '{text[:60]}' gives an endless or far too large number")
        return result
    except SceneError:
        raise
    except (RecursionError, MemoryError):
        raise SceneError(f"line {line}: that expression is nested too deeply") from None
    except (SyntaxError, ZeroDivisionError, ValueError, TypeError, OverflowError) as error:
        raise SceneError(f"line {line}: can't work out '{text}': {error}") from None


def split_commas(text):
    parts, depth, start = [], 0, 0
    for i, c in enumerate(text):
        depth += (c == "(") - (c == ")")
        if c == "," and not depth:
            parts.append(text[start:i])
            start = i + 1
    return parts + [text[start:]]


def pieces(text, line):
    """(start, text) of every quote, (bracketed part) and plain word."""
    i = 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        start = i
        if text[i] == "(":
            depth = 0
            while i < len(text):
                depth += (text[i] == "(") - (text[i] == ")")
                i += 1
                if not depth:
                    break
            if depth:
                raise SceneError(f"line {line}: a '(' is never closed")
        else:
            m = (QUOTED if text[i] == '"' else PLAIN).match(text, i)
            if not m:
                raise SceneError(f"line {line}: " + ("a quote is never closed" if text[i] == '"' else "a ')' has no '('"))
            i = m.end()
        yield start, text[start:i]


def words(text, line):
    """Split a line into raw tokens, gluing (expressions) to whatever touches them."""
    out, end = [], None
    for start, piece in pieces(text, line):
        if out and end == start and not out[-1].startswith('"') and not (piece.startswith('"') and not out[-1].endswith((":", "="))):
            out[-1] += piece
        else:
            out.append(piece)
        end = start + len(piece)
    return out


def value(text, env, line):
    """Turn one raw token into a value."""
    if text.startswith('"'):
        if not text.endswith('"') or len(text) < 2:
            raise SceneError(f"line {line}: unfinished text {text}")
        raw = re.sub(r"\\(.)", lambda m: {"n": "\n"}.get(m[1], m[1]), text[1:-1])
        return fill(raw, env)
    if text.startswith("#"):
        try:
            c = ImageColor.getrgb(text)
        except ValueError:
            raise SceneError(f"line {line}: '{text}' is not a colour, use #rrggbb or #rrggbbaa") from None
        return Color(v / 255 for v in (*c, 255)[:4])
    parts = split_commas(text)
    m = re.match(r"^([-+.\d]+s?|\([^:]*\)s?):(.+)$", text)
    if m:
        body, _, ease = m[2].partition("~")
        time = value(m[1], env, line)
        time = time if isinstance(time, Time) else Time(float(time), False)
        return Key(time, value(body, env, line), ease or None)
    if len(parts) > 1:
        corner = parts[-1].endswith("!")
        parts = [p.rstrip("!") for p in parts]
        items = tuple(value(p, env, line) for p in parts)
        if all(isinstance(i, (int, float)) for i in items):
            return Point(items, True) if corner else items
        return tuple(items)
    if text.startswith("(") and text.rstrip("s").endswith(")"):
        result = evaluate(text.rstrip("s")[1:-1], env, line)
        if text.endswith("s"):
            if not isinstance(result, (int, float)):
                raise SceneError(f"line {line}: '{text}' is not a time")
            return Time(float(result), True)
        return result
    call = re.match(r"^([a-z]\w*)\(.*\)$", text)
    if call and (call[1] in ("rand", "pick") or callable(MATH.get(call[1]))):
        return evaluate(text, env, line)               # rand(1,2) means the same as (rand(1,2))
    if NUMBER.fullmatch(text):
        return float(text)
    if text.endswith("s") and NUMBER.fullmatch(text[:-1]):
        return Time(float(text[:-1]), True)
    if text in env:
        return env[text]
    return Word(fill(text, env))


NAMED = {"name", "bone", "parent", "bind", "target", "follow"}    # the word after these is a name, never a value


def arguments(word, rest, env, line):
    out = []
    for before, r in zip([word] + rest, rest):
        out.append(Word(fill(r, env)) if before in NAMED and re.match(r"^[A-Za-z_]", r) and "(" not in r else value(r, env, line))
    return out


def fill(text, env):
    return re.sub(r"\{(\w+)\}", lambda m: show(env[m[1]]) if m[1] in env else m[0], text)


def show(v):
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def strip_comment(text):
    quoted = False
    for i, c in enumerate(text):
        if c == '"' and text[i - 1:i] != "\\":
            quoted = not quoted
        elif text[i:i + 2] == "//" and not quoted:
            return text[:i]
    return text


def statements(text):
    """Split 'bone { turn 0:0; at 0,0 }' at its braces and semicolons, leaving quotes and name{i} alone."""
    out, start, quoted, depth = [], 0, False, 0
    for i, c in enumerate(text):
        if c == '"' and text[i - 1:i] != "\\":
            quoted = not quoted
        if quoted:
            continue
        depth += (c == "(") - (c == ")")
        alone = (i == 0 or text[i - 1].isspace() or text[i - 1] == ";") and (i + 1 == len(text) or text[i + 1].isspace() or text[i + 1] == ";")
        if (c == ";" and not depth) or (c in "{}" and alone):
            out += [text[start:i], c if c != ";" else ""]
            start = i + 1
    return out + [text[start:]]


@dataclass
class Raw:
    """A statement before its values are known, so loops and parts can reuse it."""
    head: list
    line: int
    children: list = field(default_factory=list)
    block: str | None = None


def read(source, where=""):
    """Source text to nested raw statements."""
    root = Raw([], 0)
    stack, lines, i = [root], source.splitlines(), 0
    while i < len(lines):
        line, text = f"{i + 1} of {where}" if where else i + 1, strip_comment(lines[i]).strip()
        i += 1
        while text.endswith("\\") and i < len(lines):
            text = text[:-1] + " " + strip_comment(lines[i]).strip()
            i += 1
        if not text:
            continue
        first = text.split()[0]
        if first in RAW and text.endswith("{"):
            depth, body = 1, []
            while i < len(lines):
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
                if depth <= 0:
                    break
                body.append(lines[i - 1])
            else:
                raise SceneError(f"line {line}: '{first}' block is never closed")
            stack[-1].children.append(Raw(words(text[:-1], line), line, block="\n".join(body)))
            continue
        if first in RAW and "{" in text and text.count("{") == text.count("}"):
            head, _, body = text.partition("{")
            stack[-1].children.append(Raw(words(head, line), line, block=body[:body.rindex("}")]))
            continue
        closed = None    # words right after a '}' still belong to the statement that was closed
        for piece in statements(text):
            separator, piece = piece == "", piece.strip()
            if separator:
                closed = None
            if not piece:
                continue
            if piece == "}":
                if len(stack) == 1:
                    raise SceneError(f"line {line}: '}}' closes nothing")
                closed = stack.pop()
            elif piece == "{":
                if not stack[-1].children or stack[-1].children[-1].block is not None:
                    raise SceneError(f"line {line}: '{{' needs a statement before it")
                stack.append(stack[-1].children[-1])
            elif closed:
                closed.head += words(piece, line)
                closed = None
            else:
                stack[-1].children.append(Raw(words(piece, line), line))
    if len(stack) > 1:
        raise SceneError(f"line {stack[-1].line}: '{stack[-1].head[0]}' block is never closed")
    return root.children


def free_name(name, line):
    if name in RESERVED or not re.fullmatch(r"[A-Za-z_]\w*", name):
        raise SceneError(f"line {line}: '{name}' can't be used as a value name, because it already means something. Pick another")


class Scene:
    """Expands loops, values and parts into a plain tree of nodes."""
    LIMIT = 20000

    def __init__(self, parts=(), changes=None):
        self.parts, self.count, self.changes, self.controls = {}, 0, dict(changes or {}), {}
        for name, source in parts:
            for raw in read(source, f"{name}.scene"):
                if raw.head[0] == "def":
                    self.define(raw)

    def define(self, raw):
        if len(raw.head) < 2:
            raise SceneError(f"line {raw.line}: def needs a name")
        params = []
        for p in raw.head[2:]:
            name, eq, default = p.partition("=")
            free_name(name, raw.line)
            params.append((name, default if eq else None))
        self.parts[raw.head[1]] = (params, raw.children)

    def expand(self, source, seed=1):
        env = {"__random__": random.Random(seed)}
        try:
            return self.run(read(source), env, 0)
        except RecursionError:
            raise SceneError("the scene is nested too deeply") from None

    def run(self, raws, env, depth):
        if depth > 24:
            raise SceneError("parts or loops are nested too deeply")
        out = []
        for raw in raws:
            word, rest, line = raw.head[0], raw.head[1:], raw.line
            self.count += 1
            if self.count > self.LIMIT:
                raise SceneError(f"line {line}: the scene grows past {self.LIMIT} statements")
            if word == "def":
                self.define(raw)
            elif word == "let":
                m = re.match(r"^(\w+)=?$", rest[0]) if rest else None
                rest = [r for r in rest[1:] if r != "="]
                if not m or len(rest) != 1:
                    raise SceneError(f"line {line}: write 'let name = value'")
                free_name(m[1], line)
                env[m[1]] = value(rest[0], env, line)
                if depth == 0:
                    if m[1] in self.changes:
                        env[m[1]] = value(str(self.changes[m[1]]), env, "change")
                    self.controls[m[1]] = rest[0]
            elif word == "seed":
                env["__random__"].seed(value(rest[0], env, line))
            elif word == "for":
                if len(rest) < 3 or rest[1] != "in":
                    raise SceneError(f"line {line}: write 'for i in 0..9 {{' or 'for c in #f00 #0f0 {{'")
                span = re.match(r"^(.+?)\.\.(.+)$", rest[2])
                if span:
                    low, high = (value(span[i], env, line) for i in (1, 2))
                    if not all(isinstance(v, (int, float)) and abs(v) < 1e9 for v in (low, high)):
                        raise SceneError(f"line {line}: a loop needs two ordinary numbers, such as 0..9")
                    if int(high) - int(low) >= self.LIMIT:
                        raise SceneError(f"line {line}: that loop is too long. The limit is {self.LIMIT} rounds")
                    items = range(int(low), int(high) + 1)
                else:
                    items = [value(r, env, line) for r in rest[2:]]
                free_name(rest[0], line)
                for item in items:
                    out += self.run(raw.children, {**env, rest[0]: item}, depth + 1)
            elif word == "if":
                if value("(" + " ".join(rest) + ")", env, line):
                    out += self.run(raw.children, env, depth + 1)
            elif word == "children" and "__slot__" in env:
                inside, outer = env["__slot__"]
                env["__used__"][0] = True
                out += self.run(inside, dict(outer), depth + 1)
            elif word in self.parts:
                params, body = self.parts[word]
                inner, used = {"__random__": env["__random__"]}, 0
                named = {n for n, _ in params}
                for r in list(rest):
                    name, eq, given = r.partition("=")
                    if eq and name in named:
                        inner[name] = value(given, env, line)
                        rest.remove(r)
                for name, default in params:
                    if name in inner:
                        continue
                    given = value(rest[used], env, line) if used < len(rest) else None
                    if given is not None and not isinstance(given, Word):
                        inner[name] = given
                        used += 1
                    elif default is None:
                        raise SceneError(f"line {line}: '{word}' needs {name}. It takes: " +
                                         " ".join(n if d is None else f"{n}={d}" for n, d in params))
                    else:
                        inner[name] = value(default, inner, line)
                node = Node("group", arguments(word, rest[used:], env, line), line)
                inner |= {"__slot__": (raw.children, env), "__used__": [False]}
                node.children = self.run(body, inner, depth + 1)
                if not inner["__used__"][0]:
                    node.children += self.run(raw.children, dict(env), depth + 1)
                if "name" not in node.args:
                    node.args += [Word("name"), Word(word)]
                out.append(node)
            else:
                node = Node(word, arguments(word, rest, env, line), line, block=raw.block)
                if raw.block is not None:
                    node.block = re.sub(r"\$\{(\w+)\}", lambda m: show(env[m[1]]) if m[1] in env else m[0], raw.block)
                node.children = self.run(raw.children, dict(env), depth + 1)
                out.append(node)
        return out
