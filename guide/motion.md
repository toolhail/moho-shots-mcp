# Motion: timing, weight, loops, bounce and camera

- Slow in and out is the default. Use `out` for arrivals, `in` for falling and leaving, `linear` only for machines, spins and steady travel.
- Before a big move, move a little the other way for 3 to 6 frames. After it, go past the goal and settle.
- Squash and stretch: scale x up when y goes down, with `pivot` where the object touches the ground. One or two frames are enough.
- Bounce: every hop is lower and shorter. Up uses `~out`, down uses `~in`. Keep sideways travel in an outer group.
- Offset things: give neighbours a different phase or start 2 to 3 frames later. Nothing alive moves in step.
- Perfect loops: every loop time must divide the length. The final frame then leads into frame 1.
- Fast objects: 2 to 4 frames across the screen, plus `trail`.
- Camera: one idea per shot. Slow push `zoom 1 to 1.08`, follow with `linear` keys, or parallax with `depth`. Extend backgrounds past the frame.
- Check two neighbouring frames for jumps, and the first and last for loops.
- Weight: long steps, a fast drop after contact, a slow push up. The body sinks before it starts (wind-up), soft parts arrive late and swing past.
  `lumber` does all of that. Follow it with camera keys that start a little after the body does.
- Titles: readable for at least two seconds after the last letter lands.
