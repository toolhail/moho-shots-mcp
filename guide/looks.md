# Looks: light, night, glow, shadow, paper, comp and colour

- Pick 4 to 6 colours before drawing: a sky pair, a ground, two accents, a dark. Shade with a hue shift, not with grey.
- Depth in air: far layers take the sky colour, near layers go dark and simple. Add a wide `soft` ellipse as mist between them.
- Light from one side: the same `tone` angle on every object. A light edge is `tone #ffffff60 6 4` with the opposite angle.
- Glow: the same shape three times: wide line with `blur 14` and `opacity 0.8`, medium line in the colour, thin near-white line on top.
  A big `gradient radial #ff4f8b40 #ff4f8b00` circle spills light on the wall.
- Night: dark blue instead of black, few lit windows with different `opacity`, one warm light.
- Wet ground: repeat the lights below as tall soft boxes, `opacity 0.5`, with dark thin stripes moving over them.
- Paper cut-out: no lines, `shadow #00000055 6 6` on every layer, slightly uneven shapes.
- Pencil or storybook: `line #333 3 sketchy 2 wobble 0.003`, `crayon 4` fills, off-white background.
- Watercolor storybook: `watercolor` layers with `edge 0.1` to `0.2`, big first wash, then two or three `inside` washes: light belly, violet
  shadow, one cool accent. Cover the shot with `watercolor paper static blend multiply opacity 0.5 { box 0,0 3.9,2.3 fill #efe6d2 grain 1.1 }`.
- Camera focus: `defocus 14` far away, 8 in the middle, 2 near the subject, 15 on leaves in front. Only the subject is sharp.
- Whole-picture grade: a last `box 0,0 4,2.2 fill #ff9a5030 blend overlay static`. Vignette: a radial gradient from clear to dark on top.
