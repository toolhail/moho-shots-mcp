# Scene format

One statement per line. `{ }` holds what belongs to it, `;` separates statements on one line, `//` starts a comment.
The frame is 2 units high with 0,0 in the middle: y runs from -1 to 1, x from -1.78 to 1.78 at 16:9. Later lines are drawn in front.
Line widths, blurs and shadow distances are in pixels of a 720p frame. Angles are degrees, counter-clockwise.
Times: `1.5s` is seconds, a bare number is a frame. Colours: `#rrggbb`, `#rrggbbaa` or a name.

```
prompt "the person's request in their own words"
size 1280 720
fps 24
length 4s
background #9fd4ff #eaf7ff        // top colour, optional bottom colour; none = clear
camera { at 0s:0,0 4s:0.6,0 ; zoom 0s:1 4s:1.2 }     // also roll, dolly, shake 0.01 (still camera only)
```

## Shapes
`circle x,y r` `ellipse x,y rx,ry angle` `box x,y w,h round` `poly x,y x,y ...` `lines ...` (open) `curve ...` (smooth, open)
`blob ...` (smooth, closed) `star x,y r inner points` `ngon x,y r sides` `line x,y x,y` `limb x,y x,y width width2` (rounded)
`arc x,y r from to`. Add `!` to a point for a sharp corner: `0.2,0.1!`
`path "M0 0 C..."` reads SVG path data with y up. For real SVG art add its viewBox, place and height: `path "..." 0,0,24,24 0.5,0 0.4`
`shape fill #222 { circle 0,0 0.3 ; circle 0,0 0.2 }` joins outlines into one shape; overlaps become holes.

Paint: `fill #f80` or `fill none`, `line #000 3`, `gradient linear #a #b angle` (90 = first colour at the bottom), `gradient radial #inside #outside`,
`soft 8`, `tone #00000040 14 8 315` (shading inside the edge: colour, distance, blur, angle), `taper 0.2 1 0` (line width along the line),
`sketchy 2`, `crayon 4`, `halo #ff0 6 10`, `picture "paper.png"`, `wobble 0.004` (hand-drawn boil), `caps flat`.
`fill 0s:#f00 1s:#00f` animates. `morph 1s box 0,0 0.3,0.3` then `morph 2s start` turns one shape into another with as many points.

## Watercolor
```
watercolor leaf at 0.5,0 defocus 6 {                          // defocus blurs it like a camera; quality 0.5 paints faster
  blob -0.4,0 0,0.3 0.4,0 0,-0.3 blend #2f6b4f #a8b84a 60 edge 0.15 soft 3
  ellipse 0.1,0 0.2,0.1 fill #1c4a55 strength 0.5 soft 20 inside
}
```
Closed shapes become washes of paint on one transparent picture: pigment grain, darker drying edges, soft bleeds, no hard lines.
Per wash: `fill` or `blend` (2+ colours and an angle), `strength 0-1`, `soft 3` (bleed), `edge 0.35` (dark rim), `grain 0.3`, `flow 0.5`
(uneven pigment), `ragged 7` (uneven outline), `dry 0.3` (paper shows through), `inside` (only on the first wash). Paint does not animate.
Move the whole watercolor, or bend it with bones: `flex upper,lower mesh 0.05`. Use `quality 0.5` for blurred backgrounds.

## Layers
A bare shape is its own layer, turning and scaling around its centre. `layer name { shapes }` keeps shapes together,
`group name { layers }` nests anything. Both pivot on 0,0 of their contents unless `pivot x,y` says otherwise.

Place and look: `at x,y` `scale 1.2` or `1,0.8` `turn 30` `opacity 0.5` `blur 6` `shear 0.3` `flip x` `visible 0s:no 1s:yes` `hidden`
`shadow #0006 12 10 315` `castshadow` `outline #fff 6` `shade #0004 14 12` `tint #f008` `trail 6` (motion blur)
`blend multiply|screen|add|overlay|softlight|...` `static` (ignores the camera) `name word`
`depth -4` is farther, up to 1.6 is nearer: it slides less or more when the camera moves, at unchanged size.
Masks: in a group, mark one layer `mask` and the rest only shows inside it. `cut` removes instead.

Animate any of them with keys: `at 0s:-1,0 1s:0.5,0 2s:0.5,0.4`. One easing for all goes at the end (`out`), or per key: `1s:0.5,0~bounce`.
Easings, describing the way to the next key when attached to a key: `smooth` (default) `linear` `in` `out` `ease` `step` `bounce` `elastic`.
Add `loop` to repeat; the last key must equal the first.
Ready moves: `sway 5 2s 0.3` (degrees, time, phase 0-1) `bob 0.03 2s` or `bob 0.1,0 2s` `spin 3s` (or `-3s`) `pulse 0.05 1s` `shake 0.01`
`blink 3s` `popin 0.5s` `fadein 0s 1s` `fadeout 3s 4s`. One layer takes one mover per property; nest groups to combine.

## Bones
```
rig hero at 0,-0.5 scale 1 {
  bone hip from 0,0.4 to 0,0.5
  bone arm from 0,0.8 to 0.3,0.8 parent hip turn 0s:0 1s:60 loop     // degrees away from the drawn pose
  bone tail from 0,0.4 to -0.3,0.4 parent hip springy                 // follows by itself; sway 5 2s also works
  limb 0,0.8 0.3,0.8 0.05 fill #fa6 bone arm                          // moves stiffly with one bone
  layer sleeve flex arm,fore { ... }                                  // bends smoothly across bones
  walk 1s travel                                                      // performances, below
}
```
More for bones: `shift` keys (moves it), `stretch`, `limits -40 90`, `follow otherbone 0.5`, `target bone`, `strength 0.1`.
Performances need bones named hip, spine, head, arm_l, fore_l, thigh_l, shin_l, foot_l and the same with _r, on a figure facing right:
`lumber 1.4s from 1s travel stride 0.6` is a heavy walk with planted feet: it winds up, sinks on every step, and bones named belly, neck,
head, jaw, tail1.., ear1.., scarf1.. (each the child of the one before) follow through. Needs hip, thigh, shin and foot bones, ground at 0.
`walk 1s` `run 0.6s` (add `travel` to move forward) `wave` `point` `nod` `jump` `idle`. All take `from 1s to 3s`; wave and point take `left`.
Use `flip x` on the outside group to face left.

## Switches and speech
`switch mouth { layer closed {...} layer open {...} show 0s:closed 1s:open }` shows one layer at a time.
`talk 0.5s "Hello there" 1.2s` inside a switch picks mouths from the spelling. Best names: closed mbp ai e o u etc fv l. Two are enough.

## Text
`text "Hello" font "Arial Bold" size 0.2 at 0,0 align left fill #222` centred on `at`; size is the height of a capital letter.
Letters are drawn as shapes, so any installed font works everywhere. `spacing 0.1`. `reveal type|pop|rise|fade 0.5s 0.05s` (start, step per letter).

## Particles
```
particles sparks at 0,0 { count 60; life 1s; area 0.2,0.05; speed 1 0.3; direction 90 40; gravity 1.5; circle 0,0 0.01 fill #fc6 }
```
Second numbers are the random spread. Also `wind`, `drag`, `aim` (turn along the path), `from 1s`, `until 3s`, `burst 1s` (all at once).
Keys inside start at each particle's birth: `scale 0s:0.3 1s:2 opacity 0s:1 1s:0`.

## Other
`image "photo.png" size 1` (height), `sound "voice.wav" start 0.5s volume 0.8`, `use "file.moho" "Layer name" scale 0.5` brings in layers of
another project, `script name { Lua }` draws with code (guide: scripts), `note "text"`.

## Repeating and values
```
let sky = #335                      // top-level lets are the controls moho_explore can change
for i in 0..9 { circle (-1+i*0.2),(0.1*sin(i)) (rand(0.02,0.05)) fill sky }
for c in #f00 #0f0 { ... }
if (i % 2 == 0) { ... }
def lamp glow=#ffd high=0.5 { ... children ... }      // then: lamp glow=#f00 at 1,0 { extra layers }
seed 4                              // another random arrangement
```
Arithmetic always goes in brackets and needs no spaces around it: `(i*0.2),0.5` or `(i*0.3)s`. In text and names, `{i}` inserts a value.
Top-level values are not visible inside a def, so pass them in. A def's names can't be attribute words such as size, line, fill, at or scale.
