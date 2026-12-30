# Lua scripts: patterns, waves, tentacles and other generated drawing

`script name { ... }` runs Lua in Moho on every frame, also in background renders. Use it when keys and loops can't say it.

Ready values: `time` (seconds from the first frame), `frame`, `fps`, `mesh`, `moho`.

- `draw(points, look)`: points are `{ {x,y}, {x,y}, ... }`. look: `fill = {r,g,b,a}`, `line = {r,g,b,a}`, `width = 4`, `smooth = 0.3`
  (0 = corners), `widths = {1, 0.5, 0}` along the line. Colours run from 0 to 1. A filled shape closes itself.
- `circle(x, y, r, look)`

```
script wave {
  for row = 0, 5 do
    local p = {}
    for i = 0, 40 do p[#p+1] = {-1.8 + i*0.09, -0.3 - row*0.12 + 0.04*math.sin(i*0.5 + time*2 + row)} end
    draw(p, {line = {1,1,1,0.6}, width = 3})
  end
}
```
The layer starts empty on each frame, so work everything out from `time`, not from the last frame. Keep it under a few thousand points.
`${name}` inserts a scene value. Define `function LayerScript(moho) ... end` yourself for the full Moho scripting interface; then no helpers are added.
Saving or opening files from a script crashes background renders. Mistakes come back in `problems` with the line in the script file.
