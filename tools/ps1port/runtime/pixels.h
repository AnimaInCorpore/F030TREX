/* What gpu.c does to pixels in great numbers: falcon/pixels.s, or pixels.c on a PC */
#ifndef PIXELS_H
#define PIXELS_H
#include "machine.h"
enum { LIGHT_PLAIN = 8 | 8 << 5 | 8 << 10 };
void pixels_start(void);
/* N longs of the program's memory to the video memory, and back */
#ifdef HOST
void row_in(u16 *to, u32 at, u32 n); void row_out(u32 at, const u16 *from, u32 n);
#else
void swap_row(void *to, const void *from, u32 n);
#define row_in(to, at, n) swap_row(to, (const void*)(at), n)
#define row_out(at, from, n) swap_row((void*)(at), from, n)
#endif
/* The original's colours as screen words.  LOOK: bits 0 to 14 light, five for each colour in 1/8; 15 and 16 how it mixes:
 * 1 = halved, 2 = a quarter.  0 stays 0 and shows nothing, and nothing else becomes it.
 * Bit 0 of what they return: one shows nothing; bit 1: one has the bit for mixing */
u32 light_row(u16 *to, const u16 *from, u32 n, u32 look);
u32 same_row(u16 *to, const u16 *from, u32 n);		/* in plain light */
void screen_row(u16 *to, const u16 *from, const u16 *offsets);	/* PAGE_W pixels at these offsets in bytes */
/* Textures, N words of the video memory in each row, to rows of 256 texels */
void make_pairs(u32 *pair, const u16 *palette);
void unpack_4(u16 *to, const u16 *from, const u32 *pair, u32 n, u32 rows);
void unpack_4_few(u16 *to, const u16 *from, const u16 *palette, u32 n, u32 rows);
void unpack_8(u16 *to, const u16 *from, const u16 *palette, u32 n, u32 rows);
#endif
