/* The disc: build.py puts the files that a game reads into one of ours, each sector with its first 24 bytes and 2048
 * of data; what follows them on the disc is not needed.  If all of it fits into the memory above the texture store it
 * is read at the start, else in pieces when they are asked for. */
#include "system.h"
extern u32 high_end; extern u8 disc_place[];
extern const u32 disc_runs, disc_run[][3];			/* first sector, how many, the first one's number in the file */
extern const u32 disc_sectors; extern const char disc_name[]; extern const u32 disc_track_list[], disc_track_count;
s32 file_read(const char *name, u32 from, void *at, u32 n); void game_exit(void) __attribute__((noreturn));
extern const u32 music_sectors, music_blocks; enum { MUSIC_LEAST = 768 * 1024 };
enum { STRIDE = 2072, PIECE = 64, PIECES = 64 };		/* sectors in a piece: a read costs 0.2 s for TOS's return, whatever its length */
static u32 pieces, piece_used[PIECES], clock; static s32 piece[PIECES];
u32 disc_missing, disc_missed, disc_reads;

static const u8 *sector_at(u32 k) {
	u32 want = k / PIECE, i, oldest = 0;
	for (i = 0; i < pieces; i++) if (piece[i] == (s32)want) { piece_used[i] = ++clock; return disc_place + (i * PIECE + k % PIECE) * STRIDE; }
	for (i = 1; i < pieces; i++) if (piece_used[i] < piece_used[oldest]) oldest = i;
	disc_reads++;
	piece[oldest] = (s32)want; piece_used[oldest] = ++clock;
	file_read(disc_name, want * PIECE * STRIDE, disc_place + oldest * PIECE * STRIDE, PIECE * STRIDE);
	return disc_place + (oldest * PIECE + k % PIECE) * STRIDE;
}
void disc_open(void) {
	u32 i, space = high_end - (u32)disc_place, music = (music_blocks ? music_blocks : (u32)((u64)music_sectors * MUSIC_RATE >> 16) + 1) * 34;	/* sound.c */
	disc_tracks = disc_track_count; for (i = 0; i <= disc_tracks + 1; i++) disc_track[i] = disc_track_list[i];
	/* the music gets what is left, but at least a part of two minutes */
	if (!music_sectors && !music_blocks) music = 0; else if (music > space || disc_sectors * STRIDE > space - music) { u32 left = disc_sectors * STRIDE < space ? space - disc_sectors * STRIDE : 0; if (left < MUSIC_LEAST) left = MUSIC_LEAST; if (music > left) music = left; }
	space = space - music & ~3u; sound_room(disc_place + space, music);
	pieces = disc_sectors * STRIDE <= space ? 0 : space / (PIECE * STRIDE);
	if (!pieces && disc_sectors * STRIDE > space) game_exit();	/* a test that keeps too much for itself */
	if (pieces > PIECES) pieces = PIECES;
	for (i = 0; i < PIECES; i++) piece[i] = -1, piece_used[i] = 0;
	if (disc_sectors && !pieces) file_read(disc_name, 0, disc_place, disc_sectors * STRIDE);
}
u32 disc_has(u32 n) { u32 i; for (i = 0; i < disc_runs; i++) if (n - disc_run[i][0] < disc_run[i][1]) return 1; return 0; }
/* What build.py has put behind them, in as many words as a sector has here */
void disc_words(u32 k, u32 *to, u32 n) {
	for (; n; k++) { const u32 *from = (const u32*)(pieces ? sector_at(k) : disc_place + k * STRIDE); u32 i = n < STRIDE / 4 ? n : STRIDE / 4; for (n -= i; i; i--) *to++ = *from++; }
}
const u8 *disc_sector(u32 n) {
	u32 i;
	for (i = 0; i < disc_runs; i++) if (n - disc_run[i][0] < disc_run[i][1]) {
		u32 k = disc_run[i][2] + n - disc_run[i][0];
		return pieces ? sector_at(k) : disc_place + k * STRIDE;
	}
	/* a drive that reads on behind a file: an empty sector in the right place */
	disc_missing++; disc_missed = n;
	{
		static u8 empty[STRIDE] __attribute__((aligned(4)));
		u32 t = n + 150, f = t % 75, s = t / 75 % 60, m = t / 4500;
		empty[12] = (u8)(m / 10 * 16 + m % 10); empty[13] = (u8)(s / 10 * 16 + s % 10); empty[14] = (u8)(f / 10 * 16 + f % 10); empty[15] = 2; empty[18] = 8; empty[22] = 8;
		return empty;
	}
}
