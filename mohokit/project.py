"""Reading existing Moho projects."""
import json
import zipfile
from pathlib import Path

REFS = {"image_fileref": "image_path", "audio_fileref": "audio_path", "layer_script_fileref": "layer_script_path",
        "SS_Texture2FileRef": "path", "external_model_fileref": "external_model_path"}


def read_project(path):
    path = Path(path)
    if path.suffix.lower() == ".anme" or not zipfile.is_zipfile(path):
        raise ValueError("only .moho files (Moho 12 and newer) can be read; open older ones in Moho and save them again")
    with zipfile.ZipFile(path) as z:
        if z.getinfo("Project.mohoproj").file_size > 400_000_000:
            raise ValueError("the project is too large")
        return json.loads(z.read("Project.mohoproj"))


def repath(value, folder):
    """Point relative file links at their real place, so layers can move to another project."""
    if isinstance(value, dict):
        for ref, plain in REFS.items():
            link = value.get(ref)
            if isinstance(link, dict) and link.get("relativeTo") == "Project" and link.get("path"):
                full = (Path(folder) / link["path"]).as_posix()
                value[ref] = {"relativeTo": "Absolute", "path": full}
                if plain in value:
                    value[plain] = full
        for v in value.values():
            repath(v, folder)
    elif isinstance(value, list):
        for v in value:
            repath(v, folder)


def sounds(document, folder):
    """Every sound in a project, with its start and volume, for the movie's audio track."""
    found, fps = [], document["project_data"]["fps"]
    def walk(layers, shift):
        for l in layers:
            at = shift + l.get("timing_offset", 0)
            if l["type"] == "AudioLayer" and l.get("visible", True):
                link = l.get("audio_fileref") or {"path": l.get("audio_path", "")}
                path = Path(link["path"])
                path = path if path.is_absolute() else Path(folder) / path
                if path.is_file():
                    found.append({"path": str(path), "seconds": max(0, at) / fps, "volume": l["audio_level"]["val"][0]})
            walk(l.get("layers", []), at)
    walk(document["layers"], 0)
    return found


def outline(document, depth=6):
    """A short description of what is in a project."""
    data = document["project_data"]
    lines = [f"{data['width']}x{data['height']}, {data['fps']:g} fps, frames {data['start_frame']}-{data['end_frame']}"]
    def last_key(v):
        inside = v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()
        own = [w for w in v.get("when", []) if isinstance(w, int)] if isinstance(v, dict) else []
        return max([0, *own, *map(last_key, inside)])
    def walk(layers, level):
        for l in reversed(layers):
            extra = []
            if "mesh" in l and "shapes" in l["mesh"]:
                extra.append(f"{len(l['mesh']['shapes'])} shapes, {len(l['mesh']['points'])} points")
            if l.get("skeleton", {}).get("bones"):
                bones = [b["name"] for b in l["skeleton"]["bones"]]
                extra.append(f"{len(bones)} bones: {', '.join(bones[:30])}{' ...' if len(bones) > 30 else ''}")
            if l.get("image_path"):
                extra.append(l["image_path"])
            end = last_key(l["transforms"])
            if end > 0:
                extra.append(f"moves until frame {end}")
            lines.append("  " * level + f"{l['type'].removesuffix('Layer')} '{l['name']}'" + (f" ({'; '.join(extra)})" if extra else "")
                         + ("" if l.get("visible", True) else " hidden"))
            if level < depth:
                walk(l.get("layers", []), level + 1)
    walk(document["layers"], 1)
    return "\n".join(lines[:400]) + ("\n..." if len(lines) > 400 else "")
