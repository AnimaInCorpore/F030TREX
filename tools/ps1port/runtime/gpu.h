/* The graphics unit's calls as surfaces for the DSP's renderer (gpu.c; docs/ps1port.md) */
#ifndef GPU_H
#define GPU_H
#include "machine.h"
#ifdef __cplusplus
extern "C" {
#endif
enum { PAGE_W = 256, PAGE_H = 256, PAGES = 4, QUADS = 1390, TEXTURES = 4096 };
/* One surface, as ridge_dsp.asm (PORT) takes it */
struct Quad {
	s16 at[8];			/* x and y in 1/16 pixel of the page, four times; x + 15/16 */
	u16 code;			/* bits 13 and 12: its triangles 1 2 3 and 0 1 2 show; 11: it waits until all else is drawn, and
					   bits 0 to 2 say what is done then, show.s; 3 to 10: its texels are those this many 1/256
					   pixels to the left;
					   14: no surface, but the edges for those before it: AT is left, top, right, bottom in pixels,
					   without the last ones.  Each has at least one of 12 to 14: the DSP gets nothing empty */
	u16 texture;			/* in texture_at; bit 15: one texel per pixel along a row */
	u16 uv[4];			/* U << 8 | V */
};
extern const u16 *texture_at[TEXTURES];
/* The machine's: draws surfaces, the last one being the nearest, onto a page */
void picture_draw(u16 *page, const struct Quad *q, u32 n);	/* up to QUADS + 2 */
u16 *page_memory(u32 page);
void page_show(u32 page);		/* from the next blank on */
#ifdef TEST
void test_show(u32 page); void test_draw(u32 n);		/* test.c */
#define TEST_SHOW test_show
#define TEST_DRAW test_draw
#else
#define TEST_SHOW(page)
#define TEST_DRAW(n)
#endif
#ifndef OWN_GPU_H
extern u16 vram[512][1024];
#endif
#ifdef __cplusplus
}
#endif
#endif
