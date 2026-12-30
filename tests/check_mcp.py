"""The server over MCP, as an agent uses it. uv run tests/check_mcp.py (add --render to use Moho)"""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
TEMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client


async def main():
    server = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], env={**os.environ, "MOHO_SHOTS_OUT": TEMP.name})
    async with Client(stdio_client(server)) as client:
        async def call(name, **args):
            result = await client.call_tool(name, args)
            text = "\n".join(c.text for c in result.content if c.type == "text")
            assert not result.is_error, f"{name}: {text}"
            return text, [c for c in result.content if c.type == "image"]
        tools = (await client.list_tools()).tools
        assert len(tools) == 13 and all(t.description and t.annotations for t in tools), len(tools)
        assert len((await client.list_prompts()).prompts) == 6
        start, _ = await call("moho_start", request="a dog walks in a park")
        assert "# Scene format" in start and "person" in start and "# Example" in start
        assert "forest_walk" in (await call("moho_list_shots"))[0]
        bad = await client.call_tool("moho_make_shot", {"shot": "bad", "source": "circle 0,0"})
        assert bad.is_error and "radius" in bad.content[0].text, bad
        out = await client.call_tool("moho_make_shot", {"shot": "../bad", "source": "circle 0,0 1"})
        assert out.is_error and "file name" in out.content[0].text
        if "--render" in sys.argv:
            text, images = await call("moho_make_shot", shot="ball", source="length 1s\nlet c = #f00\ncircle 0s:0,0 0.3 fill c".replace("0s:0,0", "0,0"))
            assert len(images) == 1 and json.loads(text)["problems"] == [], text
            _, images = await call("moho_explore", shot="ball", variations=[{"c": "#0f0"}, {"c": "#00f"}], frame=1)
            assert images
            for kind in ("mp4", "gif", "png"):
                job = json.loads((await call("moho_render_movie", shot="ball", format=kind, half=True))[0])
                assert job["state"] == "finished", job
                where = Path(job.get("movie") or job["frames_folder"])
                assert where.exists() and (where.is_dir() or where.stat().st_size > 1000), job
                await asyncio.sleep(1.1)
            text, images = await call("moho_inspect", path=str(Path(TEMP.name) / "ball" / "ball.moho"))
            assert "Mesh 'circle'" in text and images
            assert "folders" in (await call("moho_library"))[0]
    print("ok")

asyncio.run(main())
