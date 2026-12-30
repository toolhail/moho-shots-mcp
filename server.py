"""MCP server that turns plain prompts into Moho animations."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from mohokit import project as projects, recipes, render, shots
from mohokit.config import GUIDE, OUT, moho, valid_name
from mohokit.lang import SceneError

mcp = MCPServer("moho_shots_mcp", instructions="""Turn plain-language requests into 2D animation in Moho: drawing, characters, rigs, motion, effects, titles.
The person writes a prompt. You translate it into a short scene text, and they never need to see that text.
1. moho_start(request) returns everything needed: the format, the closest working examples, the ready-made parts and a guide page.
2. Write the scene, with their request kept in its prompt line, and send it to moho_make_shot. It checks, builds and returns
   pictures across the whole shot in one call, usually within a few seconds.
3. Look at the pictures. Fix what does not match the request, then show the result and describe it in plain words.
4. moho_explore compares looks. For other changes send a new version of the scene.
5. moho_render_movie makes the final mp4 or gif. The .moho file opens in Moho as a normal, editable project.
Moho works in the background, so an open Moho window is never touched.
Ask at most one question before the first picture. Pick sensible defaults and say what you picked.
For someone's own project use moho_inspect, and bring its layers into a scene with 'use'.""")

READ = {"readOnlyHint": True, "openWorldHint": False}
EDIT = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}
Shot = Annotated[str, Field(description="Shot name, or the full path of any .moho file")]
jobs: dict[str, dict] = {}


async def run(function, *args, **kwargs):
    try:
        return await asyncio.to_thread(function, *args, **kwargs)
    except (SceneError, render.RenderError, ValueError, OSError, subprocess.TimeoutExpired) as error:
        raise ToolError(str(error)) from None


def as_json(value) -> str:
    return json.dumps(value, indent=1, ensure_ascii=False)


def picture(images, name, width, columns=3):
    path = OUT / "_pictures" / f"{name}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    render.sheet(images, width, columns).save(path, quality=88)
    return Image(path=path)


def spread(first, last, count=6):
    return sorted({round(first + (last - first) * i / (count - 1)) for i in range(count)})


@mcp.tool(name="moho_start", annotations={"title": "Start from a plain request", **READ})
async def start_here(
    request: Annotated[str, Field(description="What the person wants, in their own words, e.g. 'a fox runs through a snowy forest'",
                                  max_length=4000)],
    examples: Annotated[int, Field(description="How many full examples to return", ge=1, le=4)] = 2,
) -> str:
    """Call this first. Turns a plain-language request into everything needed to write the scene in one go.

    Returns the scene format, the ready-made parts, the closest working examples with their prompts, and a matching guide page.
    """
    found = await run(recipes.start, request, examples)
    blocks = [found["language"], "# Ready-made parts\n" + shots.catalogue()]
    blocks += [f"# Example: {name}\n```\n{source.strip()}\n```" for name, source in found["examples"].items()]
    blocks += list(found["guide"].values())
    blocks.append("# More\nmoho_read_shot: " + as_json(found["other_examples"]) + "\nmoho_guide: " + ", ".join(found["other_guides"]))
    return "\n\n".join(blocks)


@mcp.tool(name="moho_make_shot", annotations={"title": "Make a shot in one step", **EDIT, "destructiveHint": True})
async def make_shot(
    shot: Annotated[str, Field(description="Short name for the shot. An earlier version with this name is replaced")],
    source: Annotated[str, Field(description="Scene text; the format comes from moho_start", max_length=400_000)],
    frames: Annotated[list[int] | None, Field(description="Frames to picture; defaults to 6 across the shot", max_length=12)] = None,
    width: Annotated[int, Field(description="Width of each picture", ge=160, le=1280)] = 480,
):
    """Check a scene, save it as a Moho project and return pictures of it, all in one call. The quickest way to iterate."""
    began = time.time()
    built = await run(shots.make, shot, source)
    path = await run(shots.project, shot)
    images, notes = await run(render.stills, path, [f for f in frames or spread(1, built.end) if f >= 1], width <= 640)
    return [as_json({"seconds": round(time.time() - began, 1), "project": str(path), "frames": built.end, "fps": built.fps,
                     "controls": built.controls, "problems": notes}), await run(picture, images, shot, width)]


@mcp.tool(name="moho_render_stills", annotations={"title": "Render stills", **EDIT})
async def render_stills(
    shot: Shot,
    frames: Annotated[list[int], Field(description="Frames to render, e.g. [1, 24, 25]", min_length=1, max_length=12)],
    width: Annotated[int, Field(description="Width of each picture", ge=160, le=1920)] = 960,
):
    """Render chosen frames of a shot or of any .moho file. Use neighbouring frames to judge motion, or one large frame for detail."""
    path = await run(shots.project, shot)
    images, notes = await run(render.stills, path, frames, width <= 640)
    return [as_json({"problems": notes}), await run(picture, images, "stills", width, 2 if width > 640 else 3)]


@mcp.tool(name="moho_explore", annotations={"title": "Compare variations", **EDIT})
async def explore(
    shot: Annotated[str, Field(description="Shot name")],
    variations: Annotated[list[dict[str, Any]], Field(description="New values for the scene's top 'let' lines, one set per picture, e.g. "
                                                      "[{\"sky\": \"#223\"}, {\"sky\": \"#fa8\", \"count\": 40}]", min_length=2, max_length=9)],
    frame: Annotated[int, Field(ge=1)],
    width: Annotated[int, Field(ge=160, le=960)] = 480,
):
    """Render one frame with several sets of values and return them on one sheet. The shot itself does not change."""
    text = await run(shots.source, shot)

    def work():
        images, notes = {}, []
        OUT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="_explore_", dir=OUT) as temp:
            for i, values in enumerate(variations, 1):
                path = Path(temp) / str(i) / f"{valid_name(shot)}.moho"
                shots.make(shot, text, values, path)
                made, trouble = render.stills(path, [frame], width <= 640)
                images[i] = made[frame]
                notes += [f"{i}: {t}" for t in trouble]
        return images, notes
    images, notes = await run(work)
    return [as_json({"order": dict(enumerate(variations, 1)), "problems": notes}), await run(picture, images, f"{shot}_explore", width)]


async def _movie(job, path, first, last, kind, half):
    began, folder = time.time(), path.parent / "renders" / job["id"]
    try:
        document = await asyncio.to_thread(projects.read_project, path)
        made = await asyncio.to_thread(render.movie_frames, path, folder, first, last, half, job)
        if made is None:
            job["state"] = "cancelled"
        elif kind == "png":
            job.update(state="finished", frames_folder=str(folder))
        else:
            out = folder.parent / f"{path.stem}_{job['id']}.{kind}"
            job["state"] = "joining frames"
            shift = (first - 1) / document["project_data"]["fps"]
            sound = [{**s, "seconds": s["seconds"] - shift} for s in projects.sounds(document, path.parent)]
            await asyncio.to_thread(render.movie, made, document["project_data"]["fps"], out, sound)
            for frame in made.values():
                frame.unlink()
            folder.rmdir()
            job.update(state="finished", movie=str(out))
    except Exception as error:
        job.update(state="failed", error=str(error))
    finally:
        job["seconds"] = round(time.time() - began, 1)


@mcp.tool(name="moho_render_movie", annotations={"title": "Render a movie", **EDIT})
async def render_movie(
    shot: Shot,
    format: Annotated[Literal["mp4", "gif", "png"], Field(description="png keeps the frames, with a clear background if the scene has none")] = "mp4",
    first: Annotated[int | None, Field(description="Defaults to the first frame", ge=1)] = None,
    last: Annotated[int | None, Field(description="Defaults to the last frame", ge=1)] = None,
    half: Annotated[bool, Field(description="Half size, for quick previews and small gifs")] = False,
    wait: Annotated[int, Field(description="Seconds to wait for it before returning a job to follow", ge=0, le=50)] = 40,
) -> str:
    """Render the finished movie, with its sounds. Short shots finish within this call; longer ones go on in the background."""
    path = await run(shots.project, shot)
    data = (await run(projects.read_project, path))["project_data"]
    first, last = first or data["start_frame"], last or data["end_frame"]
    if last < first:
        raise ToolError("last must be the same as or after first.")
    if any(j["state"] in ("running", "joining frames") for j in jobs.values()):
        raise ToolError("A movie is already rendering. Wait for it, or cancel it with moho_movie_status.")
    job_id = time.strftime("%Y%m%d_%H%M%S")
    job = jobs[job_id] = {"id": job_id, "state": "running", "shot": path.stem, "done": 0, "total": last - first + 1, "cancel": False}
    job["task"] = asyncio.create_task(_movie(job, path, first, last, format, half))
    await asyncio.wait([job["task"]], timeout=wait)
    return as_json({k: v for k, v in job.items() if k not in ("task", "cancel")})


@mcp.tool(name="moho_movie_status", annotations={"title": "Movie progress", **EDIT})
async def movie_status(job: Annotated[str, Field(description="Job id from moho_render_movie")],
                       cancel: Annotated[bool, Field(description="Stop this render")] = False,
                       wait: Annotated[int, Field(description="Seconds to wait for it to finish", ge=0, le=50)] = 20) -> str:
    """Show a movie render's progress, or stop it."""
    if job not in jobs:
        raise ToolError(f"No job '{job}' since this server started. Known: {sorted(jobs)}.")
    jobs[job]["cancel"] |= cancel
    await asyncio.wait([jobs[job]["task"]], timeout=wait)
    return as_json({k: v for k, v in jobs[job].items() if k not in ("task", "cancel")})


@mcp.tool(name="moho_list_shots", annotations={"title": "List shots", **READ})
async def list_shots() -> str:
    """List the example scenes and the person's own shots, with the prompt each came from."""
    return as_json({name: shots.prompt(path.read_text(encoding="utf-8")) for name, path in (await run(shots.files)).items()})


@mcp.tool(name="moho_read_shot", annotations={"title": "Read a shot", **READ})
async def read_shot(shot: Annotated[str, Field(description="Name from moho_list_shots")]) -> str:
    """Return a shot's scene text, to learn from it or change it."""
    return await run(shots.source, shot)


@mcp.tool(name="moho_guide", annotations={"title": "Scene format and animation guide", **READ})
async def guide(topic: Annotated[str | None, Field(description="Topic name; leave out to list them")] = None) -> str:
    """Read the scene format, the list of ready-made parts, or advice on characters, motion, looks and Lua."""
    topics = {p.stem: p for p in sorted(GUIDE.glob("*.md"))}
    if topic == "parts":
        return shots.catalogue()
    if topic not in topics:
        listing = {n: p.read_text(encoding="utf-8").splitlines()[0].lstrip("# ") for n, p in topics.items()} | {"parts": "Ready-made parts"}
        return as_json({"topics": listing, **({"error": f"no topic '{topic}'"} if topic else {})})
    return topics[topic].read_text(encoding="utf-8")


@mcp.tool(name="moho_inspect", annotations={"title": "Look inside a Moho project", **READ})
async def inspect(path: Shot):
    """List a project's layers, bones, media and movement, with pictures. Opens .moho files without changing them.

    A project from elsewhere that contains Lua is listed but not rendered, because its scripts would run on this computer.
    """
    file = await run(shots.project, path)
    document = await run(projects.read_project, file)
    data, text = document["project_data"], await run(projects.outline, document)
    try:
        images, notes = await run(render.stills, file, spread(data["start_frame"], min(data["end_frame"], data["start_frame"] + 239), 3), True)
    except ToolError as error:
        return [text, f"No picture: {error}"]
    return [text + ("\n" + "\n".join(notes) if notes else ""), await run(picture, images, "inspect", 400)]


@mcp.tool(name="moho_library", annotations={"title": "Search Moho's own library", **READ})
async def library(search: Annotated[str, Field(description="Words in the file or folder name, e.g. 'dog'. Empty lists the folders")] = "") -> str:
    """Find characters, props and scenes that came with the installed Moho. Put one in a scene with: use "path" at 0,0 scale 0.5"""
    def work():
        home = moho().parent
        found = [p for p in home.rglob("*.moho") if all(w in str(p.relative_to(home)).lower() for w in search.lower().split())]
        if not search:
            counts = {}
            for p in found:
                counts[str(p.parent.relative_to(home))] = counts.get(str(p.parent.relative_to(home)), 0) + 1
            return {"folders": counts}
        return {"found": len(found), "files": [p.as_posix() for p in sorted(found)[:60]]}
    return as_json(await run(work))


@mcp.tool(name="moho_open", annotations={"title": "Open in Moho", **EDIT})
async def open_shot(shot: Shot) -> str:
    """Open a finished shot in the Moho window, so the person can keep working by hand."""
    path = await run(shots.project, shot)

    def work():
        if sys.platform == "win32":
            listed = subprocess.run(["tasklist", "/fi", f"imagename eq {moho().name}", "/nh"], capture_output=True, text=True,
                                    errors="replace", **render.QUIET).stdout
            if moho().name.lower() in listed.lower():
                return f"Moho is already open, so nothing was changed in it. In Moho choose File > Open: {path}"
        subprocess.Popen([str(moho()), str(path)], cwd=path.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opening {path}"
    return await run(work)


@mcp.tool(name="moho_status", annotations={"title": "Moho status", **READ})
async def status() -> str:
    """Show which Moho is used and where shots are saved."""
    return as_json({"moho": str(await run(moho)), "shots": str(OUT), "lua": os.environ.get("MOHO_SHOTS_LUA") != "0"})


JOBS = {
    "scene": ("Animate a scene", "Animate a complete scene with a setting, characters or objects, movement and a camera idea"),
    "character": ("Make a character", "Design this character, rig it with bones and give it a short performance that shows who it is"),
    "drawing": ("Draw something", "Draw this as clean vector art with a clear silhouette, a small palette and light from one side"),
    "effect": ("Make an effect", "Animate this effect. Check neighbouring frames for popping"),
    "title": ("Animate a title", "Animate this title or logo. Keep it readable for most of the shot and end on a clean hold"),
    "talk": ("Make someone talk", "Animate a character saying this, with lip movement, blinks and small head moves"),
}


def _prompt(job: str, title: str, aim: str):
    @mcp.prompt(name=job, title=title, description=f"{title} in Moho from a plain description")
    def ask(request: Annotated[str, Field(description="Say what you want in your own words")]) -> str:
        return (f"{aim}, in Moho, from this request:\n\n{request}\n\nCall moho_start with the request, write the scene, "
                "send it to moho_make_shot, look at the pictures and improve it until it matches. Explain the result in "
                "plain words, without showing code unless I ask.")


for _job, (_title, _aim) in JOBS.items():
    _prompt(_job, _title, _aim)


if __name__ == "__main__":
    mcp.run()
