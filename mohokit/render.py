"""Renders projects with Moho in the background. An open Moho window is never touched."""
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

from .config import moho, safe_project

QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


class RenderError(Exception):
    pass


def frames(project, folder, first, last, half=False, timeout=600):
    """Render first..last to numbered PNG files in folder. Returns {frame: path}."""
    folder = Path(folder)
    safe_project(project)
    folder.mkdir(parents=True, exist_ok=True)
    command = [str(moho()), "-r", str(project), "-f", "PNG", "-start", str(first), "-end", str(last), "-v",
               "-halfsize", "yes" if half else "no", "-o", str(folder)]
    done = subprocess.run(command, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=timeout, **QUIET)
    said = done.stdout + done.stderr
    made = {int(m[1]): p for p in folder.glob("*.png") if (m := re.search(r"_(\d{5})\.png$", p.name)) and first <= int(m[1]) <= last}
    trouble = [line.strip() for line in said.splitlines() if re.search(r"error|unable|\.lua", line, re.I)]
    if len(made) < last - first + 1:
        raise RenderError(f"Moho rendered {len(made)} of {last - first + 1} frames. " + (" ".join(trouble) or said[-500:] or f"exit code {done.returncode}"))
    return made, trouble


def stills(project, wanted, half=False):
    """Render chosen frames. Returns ({frame: image}, messages)."""
    wanted, images, notes = sorted(set(wanted)), {}, []
    with tempfile.TemporaryDirectory(prefix="moho_shots_") as temp:
        def one(f):
            made, trouble = frames(project, Path(temp) / str(f), f, f, half, 180)
            with Image.open(made[f]) as picture:
                picture = picture.convert("RGBA")
                return f, Image.alpha_composite(Image.new("RGBA", picture.size, "white"), picture).convert("RGB"), trouble
        with ThreadPoolExecutor(4) as pool:
            for f, image, trouble in pool.map(one, wanted):
                images[f] = image
                notes += [t for t in trouble if t not in notes]
    for log in (Path(project).parent / "media").glob("*.lua.log"):
        notes.append(f"Lua in {log.name[:-8]}: {log.read_text(encoding='utf-8', errors='replace').strip()}")
    if images and all(max(high - low for low, high in i.getextrema()) < 4 for i in images.values()):
        notes.append("Every picture is one flat colour. Something is off screen, hidden, or the same colour as the background")
    return images, notes


def movie_frames(project, folder, first, last, half, job, workers=3):
    """Render a long range as a few Moho processes side by side, reporting progress into job."""
    safe_project(project)
    folder.mkdir(parents=True, exist_ok=True)
    total = last - first + 1
    workers = min(workers, max(1, total // 12))
    edges = [first + total * i // workers for i in range(workers + 1)]
    running = [subprocess.Popen([str(moho()), "-r", str(project), "-f", "PNG", "-start", str(a), "-end", str(b - 1), "-halfsize",
                                 "yes" if half else "no", "-o", str(folder)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, **QUIET) for a, b in zip(edges, edges[1:])]
    moved = time.time()
    try:
        while any(p.poll() is None for p in running):
            if job["cancel"]:
                return None
            time.sleep(0.3)
            done = sum(1 for _ in folder.glob("*.png"))
            if done != job.get("done"):
                moved = time.time()
            elif time.time() - moved > 600:
                raise RenderError(f"Moho has not finished a frame for ten minutes, so the render was stopped at {done} of {total}")
            job["done"] = done
    finally:
        for p in running:
            if p.poll() is None:
                p.terminate()
    made = {int(p.stem[-5:]): p for p in folder.glob("*_?????.png")}
    missing = [f for f in range(first, last + 1) if f not in made]
    if missing:
        raise RenderError(f"Moho did not render {len(missing)} of {total} frames, starting at {missing[0]}")
    job["done"] = total
    return made


def sheet(images, width=480, columns=3):
    """One labelled picture with all the frames on it."""
    first = next(iter(images.values()))
    columns = min(columns, len(images))
    height = round(width * first.height / first.width)
    rows = -(-len(images) // columns)
    page = Image.new("RGB", (columns * (width + 6) + 6, rows * (height + 6) + 6), (40, 40, 40))
    draw = ImageDraw.Draw(page)
    for i, (frame, image) in enumerate(sorted(images.items())):
        x, y = 6 + i % columns * (width + 6), 6 + i // columns * (height + 6)
        page.paste(image.resize((width, height), Image.LANCZOS), (x, y))
        draw.rectangle((x, y, x + 8 + 7 * len(str(frame)), y + 14), fill=(0, 0, 0))
        draw.text((x + 4, y + 1), str(frame), fill=(255, 255, 255))
    return page


def movie(numbered, fps, out, audio=()):
    """Join numbered frames into an mp4 or gif, with sound."""
    import imageio_ffmpeg
    out = Path(out)
    first = numbered[min(numbered)]
    pattern = str(first.parent).replace("%", "%%") + os.sep + re.sub(r"_\d{5}\.png$", "_%05d.png", first.name.replace("%", "%%"))
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-framerate", f"{fps:g}", "-start_number",
               str(min(numbered)), "-i", pattern]
    if out.suffix == ".gif":
        command += ["-vf", "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4"]
    else:
        for one in audio:
            command += ["-protocol_whitelist", "file", "-i", one["path"]]
        if audio:
            parts = [f"[{i + 1}:a]adelay={round(one['seconds'] * 1000)}:all=1,volume={one['volume']}[a{i}]" for i, one in enumerate(audio)]
            mix = "".join(f"[a{i}]" for i in range(len(audio))) + f"amix=inputs={len(audio)}:normalize=0[out]"
            command += ["-filter_complex", ";".join(parts + [mix]), "-map", "0:v", "-map", "[out]", "-c:a", "aac", "-b:a", "192k"]
        command += ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", "-t", f"{len(numbered) / fps:.4f}"]
    done = subprocess.run(command + [str(out)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=1200, **QUIET)
    if done.returncode:
        raise RenderError("the frames rendered, but joining them failed: " + done.stderr[-600:])
    return out
