---
name: moho-shots
description: Turn plain requests into 2D animation in Moho with the moho-shots MCP server. Use for drawing, characters, rigs, walk cycles, lip sync, effects, titles, explainers and loops in Moho, and for looking inside .moho projects.
---

# Moho Shots

Needs the `moho-shots` MCP server (tools named `moho_...`).

The person speaks in plain words. Answer in plain words too, and show code only if asked.

1. Call `moho_start` with their request. It returns the format, ready-made parts, close examples and a guide page.
2. Pick sensible defaults instead of asking many questions, and say what you picked.
3. Write the scene, keep their request in its `prompt` line, and send it to `moho_make_shot`. Look at the pictures.
4. Fix what does not match. Judge movement on neighbouring frames with `moho_render_stills`, and detail at width 960 or more.
5. Put doubtful colours and numbers in top `let` lines and compare them with `moho_explore`.
6. Finish with `moho_render_movie`, and offer `moho_open` for work by hand.

- Block the shot first: background, main shape, main move. Add detail once that reads.
- Keep each moving thing in its own named group, so it is easy to find in Moho.
- Never overwrite the person's own projects. Bring them in with `use`.
