========================================
  T-REX  -  Atari Falcon030
  The PlayStation demo, 256x240
========================================

The T-Rex of the PlayStation disc
"Demo One" (SCES-00048, 1995) on a
Falcon030: the same camera, motion,
light, fog, music and controls.  The
picture is 256 columns wide instead of
640, and there are fewer of them.


FILES
-----
  TREX.TOS    the demo
  TREX.SND    the music
  README.TXT  this file

Keep the files together.  Without
TREX.SND the demo is silent.


REQUIREMENTS
------------
Atari Falcon030 with 4 MB of ST RAM,
RGB/TV or VGA.  No accelerator needed.

TOS 4.02 or 4.04.  Both were tested in
the Hatari emulator only.


KEYS
----
  Arrows    move (D-pad)
  W, S      tilt (triangle, cross)
  A, D      turn (square, circle)
  Q, E      L1, R1
  1, 3      L2, R2
  Q+S, E+W  nearer, farther
  Esc       quit (Select)
  Space     every step / keep time
  M         music off / on

The show runs by itself until you press
a button.  Without input it ends after
100 seconds, like the original.


WHAT IT DOES TO THE MACHINE
---------------------------
It claims the DSP and the sound system
while it runs: the DSP sends its spans
through the sound DMA.  Video mode,
sound registers and TOS's DSP loader
are put back at the end.  Nothing is
written to disk.


UNDER THE HOOD
--------------
Mesh
  1376 vertices and 2724 triangles,
  the original's.

DSP56001
  Morph, transform, projection, back
  faces, three lights per corner, fog,
  and every span down to the texel.

68030
  Motion, depth sort, and copying the
  texels to a true colour page.


SPEED
-----
Hatari, set to a stock 16 MHz Falcon
with exact timing: 6.6 pictures a
second with music, 7.4 without.  It
has not run on a real Falcon yet, so
expect a different number there.  The
show keeps its pace by skipping
pictures.


CREDITS
-------
PS1 forensics and programming
  ChatGPT 5.6, Claude Opus 5, Claude
  Opus 5.6 and Claude Fable 5

Direction and ideas
  Sascha Springer

Model, animation, textures and music
  Sony "Demo One" (SCES-00048),
  extracted for this port

Video timing (horizontal)
  Screenspain, Chris/AURA and
  Scandion/Mugwumps

Source and documentation
  github.com/AnimaInCorpore/F030TREX

A non commercial hobby port.  The
original PS1 assets belong to their
owners.
