# Moho Shots

Describe an animation in plain words and let your AI agent build it in Moho: characters, rigs, movement, effects and titles.

In Claude Code: `claude plugin install moho-shots --marketplace toolhail/moho-shots-mcp` ([other apps and requirements](#setup))

![Fox trotting through snow](media/fox.gif)

You write a prompt:

> A little orange fox trots through falling snow at dusk, then stops and winks.

The agent draws it, rigs it, animates it, looks at the pictures and fixes what is off. Six pictures across a shot usually
take 2 to 5 seconds. Then keep talking: *"bigger tail"*, *"slower"*, *"show me four skies"*, *"make the movie"*.

![Nine finished examples](media/shots.jpg)

Painted characters work too. This one is watercolor bent by bones, with a heavy walk, a tail that follows through, and a blurred waterfall:

![Heavy watercolor beast walking through a forest](media/beast.gif)

Other prompts that ship with their finished scenes:

- A girl with a ponytail walks through a misty forest at sunrise, the trees slide past at different speeds.
- A friendly presenter says: Hi! Today we draw a fox in three easy steps. Show the steps as cards.
- A lonely noodle bar on a rainy night street, neon sign flickering.
- A retro rocket blasts off from a small moon base, lots of smoke, the ground shakes.
- An animated bar chart of our bakery's bread sales, with the best day highlighted.

You get a normal `.moho` project with named layers, bones and keys, and an mp4 or gif. Open it in Moho and keep working by hand.

## What it can do

- Watercolor painting with grain, soft bleeds and camera blur, bent by bones
- Vector drawing, gradients, shading, soft edges, sketchy and crayon looks, SVG paths, text in any installed font
- Bones, smooth bending, springy parts, walk, heavy walk with planted feet, run, jump, wave, nod and point
- Lip sync guessed from the words, blinking, switch layers
- Particles: rain, snow, smoke, fire, explosions, or your own
- Camera moves, parallax depth, masks, blend modes, morphs, loops, sound
- Lua drawing for patterns and tentacles
- Characters and scenes that came with your Moho, or your own projects

Moho works in the background, so a window you have open is left alone. No plugin is needed.

The agent writes a short text for each scene. You never have to read it, but you can: [guide/language.md](guide/language.md).

## Setup

Needs Moho Pro 13.5 with a licence, [uv](https://docs.astral.sh/uv/), and an agent that supports MCP. Built and tested on
Windows with Moho Pro 13.5.2. Newer versions should open the projects, and macOS paths are included, but neither is tested.

**Claude Code:** with `uv` and Python 3.11 or newer already installed, run

```
claude plugin install moho-shots --marketplace toolhail/moho-shots-mcp
```

then restart Claude Code. If it does not know `--marketplace`, update Claude Code, or run `claude plugin marketplace add toolhail/moho-shots-mcp`
and `claude plugin install moho-shots@moho-shots`. If the tools are missing the first time, the download was still running: open `/mcp` and
reconnect. Get new versions with `claude plugin marketplace update moho-shots` and `claude plugin update moho-shots@moho-shots`.

**Apps that open `.mcpb` files, such as Claude Desktop:** download the file from
[Releases](https://gitlab.com/naokioleo/moho-shots-mcp/-/releases) and open it.

**Everything else:**

1. `git clone https://gitlab.com/naokioleo/moho-shots-mcp.git`, then run in that folder: `uv sync`
2. Add the server to your agent. For Claude Code:
   `claude mcp add --scope user moho-shots -- uv run --directory <this folder> server.py`
3. Optional, for Claude: copy `skills/moho-shots` to `~/.claude/skills/`.

| Setting | Does |
|---|---|
| `MOHO_SHOTS_APP` | Path to the Moho program, if it is not found |
| `MOHO_SHOTS_OUT` | Where shots are saved. Default: `Moho Shots` in your home folder |
| `MOHO_SHOTS_LUA=0` | Refuse scenes and projects that contain Lua |
| `MOHO_SHOTS_NETWORK=1` | Allow files on other computers (`\\server\share`), which are refused by default |

## Tools

| Tool | Does |
|---|---|
| `moho_start` | Turn a plain request into the examples and notes needed to build it |
| `moho_make_shot` | Check, build and picture a scene in one call |
| `moho_explore` | One frame with several colours or numbers, on one sheet |
| `moho_render_stills` | Chosen frames of a shot or any `.moho` file |
| `moho_render_movie`, `moho_movie_status` | mp4, gif or png frames, with sound |
| `moho_inspect`, `moho_library` | Look inside a project, search the artwork that came with Moho |
| `moho_open` | Open the result in Moho |
| `moho_guide`, `moho_list_shots`, `moho_read_shot`, `moho_status` | Reference and housekeeping |

Agents that show MCP prompts also get six starters: `scene`, `character`, `drawing`, `effect`, `title` and `talk`.

## Limits

- Smart bone actions, mesh warps and 3D models can be used from existing projects, but not created.
- Lip sync follows the spelling. It suits cartoons, not close matching to a recording.
- Changes made by hand in Moho don't flow back into the scene text. If the shot is made again, your version is kept beside it.
- A painted scene takes 10 to 20 seconds the first time. Paint does not animate by itself, only through bones and layers.
- `.anme` files must be saved again in Moho 12 or newer first.

## What it runs and sends

- Starts one small server on your computer with `uv`. The first start downloads the Python packages pinned in `uv.lock` from PyPI.
- Starts your own Moho in the background to render, and the ffmpeg that comes with one of those packages to make movies.
- Saves projects and movies in `Moho Shots` in your home folder.
- Sends nothing to us or anyone else: no account, no tracking. The agent you use sees your prompts and the pictures.

## Safety

Lua in scenes and in `.moho` files runs with your rights when Moho renders. So `.moho` files from elsewhere that contain Lua are listed but
not rendered, until you move them into the shots folder. Read scenes from strangers first, or set `MOHO_SHOTS_LUA=0` to refuse all Lua.
Paths to other computers are refused. The server itself makes no network connections.

## Tests

`check_language.py`, `check_walk.py` and `check_safety.py` (hostile and damaged input) in `tests` need no Moho. `uv run tests/check_mcp.py --render` does.

Problems or questions: hello@toolhail.com

MIT licence. Not affiliated with Lost Marble. Moho is their trademark.
