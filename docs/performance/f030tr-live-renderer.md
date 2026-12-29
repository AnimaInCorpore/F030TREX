# Live rendering on the Falcon030

F030TR uses the Ridge list, the MIX variant of the span loop and the 256×240 Videl mode. These results are from **F030TR only**. They have not been measured on the demo executables or on a physical Falcon.

## Fill the remaining background after opaque geometry

For indoor views with a solid background, omit the page clear. Append an opaque screen-covering quad to the very end of the near-to-far list. Put all four UVs at zero and set the texture's copy bit. Point its table entry at 256 consecutive words of the background colour. Long C_COPY spans walk the source, so a single word is insufficient. Overscan the corners by a few pixels and reserve the last depth bucket. In MIX the deferred surfaces are composited after this pass. This keeps holes, shadows and the edges of sprites correct.

In F030TR the quad costs one matrix, one slot and two list words. A full table falls back to clearing. The title and inventory retain their own background. For a varying sky, use an exact screen-space mapping or keep the current path. A mainly empty picture can cost more this way. For T-Rex or manta compare against the existing band clear first. The best candidates are dense indoor or vehicle scenes with a uniform clear and a list renderer.

The sibling checkout has the implementation in `src/render.cpp` and the A/B run in `python tools/compare.py`. That script builds one executable, runs it twice with the same three logic ticks per picture and tests every RGB565 word. Caves, 36 pictures, no audio, corrected cycle-exact Hatari a305097b, 16 MHz, RGB, Videl contention, 14 MiB ST-RAM, TOS 4.02. The 200 Hz timestamps exclude delivery of the framebuffer dumps to disk.

| Mean per picture | Page clear | Last quad |
|---|---:|---:|
| Game update and page acquisition | 27.64 ms | 27.92 ms |
| Clear and list construction | 73.61 ms | 54.44 ms |
| Host transfer | 1.81 ms | 1.39 ms |
| Overlapped DSP and 030 drawing | 111.81 ms | 114.17 ms |
| Whole picture | 220.42 ms | 203.33 ms |

All 2,211,840 pixels were identical. The end-to-end saving was 17.08 ms. The clocks resolve 5 ms, so small individual differences are noisy.

The final F030TR revision repeated this experiment after adding guards for malformed files and limiting deferred span writes. It went from 221.25 to 204.58 ms, again with zero pixel differences. A separate build drained the DSP with `picture_done` before `draw` on exactly these 36 pictures. Waiting for the final DSP words including SSI drain averaged **81.94 ms**, and drawing the completed span stream took **103.19 ms** on the 030. Overlapped drawing took **113.61 ms**. All serialized pictures matched. The paired measurements favor trying contiguous and repeated texel writes first on this workload. Compare with your own stream, since the demo scenes have different coverage and span lengths.

Reproduce in F030TR with `python tools/build.py BENCH=36 SILENT DUMP PROFILE_SPLIT` and `python tools/test.py 1650`. The two columns of `build/split.csv` are milliseconds for production and consumption respectively, excluding list upload. Keep the existing overlap for playback.

## Two experiments worth measuring

* **Extend contiguous copies to ordinary textures.** For a single surviving run of an opaque surface, a sufficient test is integer U step +1, zero fractional U step and zero V step in the actual quantized span recurrence. Split or reject runs crossing the U wrap. Reuse C_COPY only for runs large enough to amortize dispatch. Count qualifying pixels before adding a branch to the common path. For constant UVs try a repeated-colour longword store. Compare against both C_PAIR and the short loop.
* **Reuse projected corners in Ridge.** Compute the hit rate for exact pairs of matrix ID and source XYZ in the original list order. Try a small direct-mapped DSP cache, resetting validity for each picture. Store the rounded screen coordinates that the edge walker consumes. Keep UVs per corner of the current face. Test the cost of misses and include matrix reloads and slot replacements. Do not reorder transparent faces. This only helps if the DSP remains on the critical path.

For both, compare all framebuffer words over a full camera run and measure the overlapped total as well as serial CPU and DSP costs. The two processors run concurrently, so adding their isolated savings overstates the gain.
