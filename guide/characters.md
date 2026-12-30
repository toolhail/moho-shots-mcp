# Characters: design, rig, walk, talk, act

- Start from `person` (side view) or `face` (front view) when they fit. Change colours, scale, `flip x`, and add things in the block:
  shapes in a person's block sit behind the body, `bone head` attaches a hat.
- Read the silhouette first: fill everything black in your mind and check that the pose still tells the story.
- For your own rig, draw the rest pose straight and slightly apart, then place each bone from joint to joint. Bones start where they turn.
- One-piece arms and legs: `limb` in a `layer` with `flex upper,lower`. Hard things (hats, shoes, robots): `bone name`.
- Overlap parts at the joints, and draw far limbs first, near limbs last.
- Eyes: white circle with `mask`, pupil group on top with small `at` keys. Look first, then turn the head.
- Mouths: closed, open and o already read as speech. With nine shapes it looks finished.
- Walk travel is about 1.4 times leg length per cycle. Feet slide when a camera or group moves the figure at another speed, so use `travel`.
- Give each performance a start, a main pose held for at least half a second, and an end. `idle` keeps a held pose alive.
- Heavy creatures on two legs: see the example forest_beast. Paint body and tail as one watercolor that flexes, limbs and head on top.
- Animals: a body bone, neck, head, tail in two or three `springy` or `sway` bones with later phases, and legs with keyed turns.
  A trot moves diagonal legs together. A gallop gathers and stretches the back.
- Birds: two bones per wing, the outer one a quarter cycle late. Body rises as the wings go down.
