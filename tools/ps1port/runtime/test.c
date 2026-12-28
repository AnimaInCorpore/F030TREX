/* Only with TEST (build.py -DTEST=seconds [-DTEST_SHOWS=n] [-DTEST_PAGES=n]): what a run did, for tools/ps1port/falcon_test.py.
 * Everything stays in the memory behind the image until the game is over; then TEST.BIN is written. */
#include "system.h"
#include "gpu.h"
#ifdef TEST
#ifndef TEST_SHOWS
#define TEST_SHOWS 1000000
#endif
#ifndef TEST_PAGES
#define TEST_PAGES 8
#endif
#ifndef TEST_EVERY
#define TEST_EVERY 1
#endif
#ifndef TEST_FROM
#define TEST_FROM 0
#endif
#ifndef TEST_WATCH_FROM
#define TEST_WATCH_FROM 0
#endif
#ifndef TEST_PROFILE
#define TEST_PROFILE 0
#endif
extern volatile u32 ticks; extern u32 crash_registers[18], drawn_at[3], ticks_missed, unknown_calls, unknown_call, disc_missing, disc_missed; extern u16 crash_vector;
extern u8 test_place[], disc_place[], image_text_end[], crashed;	/* build.py makes room between those two */
void game_exit(void) __attribute__((noreturn));
void file_put(const char *name, const void *at, u32 n, u32 more);
enum { MOST_DRAWS = 4096, SHOWS = 4096, SAMPLES = 32768 };
struct Report {
	u32 magic, seconds, shows, draws, samples, pages, ticks, missed, crashed, vector, registers[18], unknown[2], disc[2], stack, exit_from[4]; char said[4096];
	u32 draw[MOST_DRAWS][12], show[SHOWS][2], sample[SAMPLES], page_show[16];
};
void hardware_say(void); void test_say(const char *what, u32 v);
#define report ((struct Report*)test_place)
static u32 started, over;
extern u32 test_mixing[4];
#ifdef TEST_SOUND						/* -DTEST_SOUND=from,seconds: what the mixer made */
static const u32 sound_part[] = {TEST_SOUND}; static u32 sound_n; static s16 *const sound_kept = (s16*)(test_place + sizeof(struct Report) + PAGE_W * PAGE_H * 2 * TEST_PAGES);
void test_sound(const s16 *mix) { u32 i; if (!started || over || ticks - started < sound_part[0] * 200 || sound_n + 128 > sound_part[1] * 12800) return; if (!sound_n) { test_say("sound from tick", ticks - started); for (i = 0; i < 4; i++) test_mixing[i] = 0; } for (i = 0; i < 128; i++) sound_kept[sound_n++] = mix[i]; }
#endif
u32 test_count[8], test_mixing[4];
/* Is the program's code still what it was?  Pieces of 4 KB, and those that are not go into TEST.COD */
extern u8 image_start[]; static u32 sums[1024];
static u32 code_sum(u32 k) { const u32 *p = (const u32*)(((u32)image_start & ~3u) + 4096 * k); u32 i, n = 0; for (i = 0; i < 1024 && (u32)(p + i) < (u32)image_text_end; i++) n = (n << 1 | n >> 31) + p[i]; return n; }
#define PIECES (((u32)image_text_end - (u32)image_start + 4095) / 4096)
static void code_check(u32 end) {
	u32 k, n = 0;
	for (k = 0; k < PIECES && k < 1024; k++) if (!end) sums[k] = code_sum(k); else if (code_sum(k) != sums[k]) { u32 at = ((u32)image_start & ~3u) + 4096 * k; if (n < 16) test_say("code changed", at), file_put("TEST.COD", (void*)at, 4096, n > 0); n++; }
	if (end) test_say("pieces of code changed", n);
}
void test_start(void) { u32 i; for (i = 0; i < sizeof(struct Report) / 4; i++) ((u32*)report)[i] = 0; report->magic = 0x54455354; report->seconds = TEST; started = ticks; code_check(0);
#ifdef TEST_SHIFT						/* begin so many times 100 us later: against the clock's interrupt nothing has a fixed place on a real machine */
	{ u32 t = machine_fine(); while (machine_fine() - t < TEST_SHIFT * 1000 / 76) ; started = ticks; }
#endif
#ifdef TEST_GTE
	{ void test_gte(void); test_gte(); }
#endif
#ifdef TEST_PASS
	{ void test_pass(void); test_pass(); }
#endif
#ifdef TEST_PIXELS
	{ void pixels_start(void); void test_pixels(void); pixels_start(); test_pixels(); }
#endif
}
/* Who has called whom: what looks like a return address on the stack */
static void test_calls(const char *what) {
	extern u8 image_start[]; u32 here, *p = &here, i, n = 0;
	for (i = 0; i < 1500 && n < 24; i++) {
		u32 v = p[i]; const u16 *c = (const u16*)v;
		if (v < (u32)image_start + 8 || v >= (u32)image_text_end || v & 1) continue;
		if (c[-3] == 0x4eb9 || c[-3] == 0x61ff || c[-2] == 0x6100 || c[-2] == 0x4eba || (c[-1] & 0xfff8) == 0x4e90 || (c[-1] & 0xff00) == 0x6100) test_say(what, v), n++;
	}
}
#ifdef TEST_DMA						/* the last transfers of the channels in this mask (8: the disc) until something unknown is called: channel and words, address, tick, sector */
#ifndef TEST_DMAS
#define TEST_DMAS 4096
#endif
static u32 transfer[TEST_DMAS][4], transfers;
void test_dma(u32 c, u32 at, u32 n, u32 sector) { if (TEST_DMA >> c & 1 && !unknown_calls) { u32 *t = transfer[transfers++ % TEST_DMAS]; t[0] = c << 24 | n; t[1] = at; t[2] = ticks - started; t[3] = c == 3 ? sector : sp; } }
#endif
void test_lost(u32 at) { static u32 n; if (n++) return; test_say("first unknown call to", at); test_say("  at tick", ticks - started); test_calls("lost"); test_say("sp", sp); for (n = 0; n < 16; n++) test_say("  stack", LW((sp & ~3u) - 48 + 4 * n)); }
void test_sample(u32 at) {
	if (!started || over) return;
#ifdef TEST_WATCH					/* -DTEST_WATCH=address,...: when words of the program's memory change, and where it is then */
	{
		static const u32 places[] = {TEST_WATCH}; static u32 was[sizeof places / 4], n; u32 i;
		for (i = 0; i < sizeof places / 4 && n < 7; i++) if (LW(places[i]) != was[i]) { if (ticks - started < TEST_WATCH_FROM * 200) { was[i] = LW(places[i]); continue; } n++; test_say("watch", places[i]); test_say("  is", was[i] = LW(places[i])); test_say("  at tick", ticks - started); if (at < 0x800000) test_say("lost", at); test_calls("lost"); }
	}
#endif
	if (report->samples < SAMPLES && ticks - started >= TEST_PROFILE * 200) report->sample[report->samples++] = at;	/* 164 s of them */
	if (ticks - started > TEST * 200) { over = 1; report->stack = sp; test_calls("call"); game_exit(); }
}
void test_draw(u32 n) { u32 *d; if (report->draws < MOST_DRAWS) { d = report->draw[report->draws++]; d[0] = drawn_at[0] - started; d[1] = drawn_at[1] - started; d[2] = drawn_at[2] - started; d[3] = n; for (n = 0; n < 8; n++) d[4 + n] = test_count[n], test_count[n] = 0;
#ifdef TEST_IO
	{ extern u32 io_seen[256]; static u32 seen; if (d[3] > 300) seen++; if (seen == TEST_IO) for (n = 0; n < 256; n++) io_seen[n] = 0; else if (seen == TEST_IO + 1) { hardware_say(); test_say("ticks", ticks - started); over = 1; game_exit(); } }
#endif
	} }
void test_show(u32 page) {
	u32 n = report->shows, i;
	extern u32 test_steps;
	if (n < SHOWS) { report->show[n][0] = ticks - started; report->show[n][1] = page | test_steps << 8; }
	report->shows++;
	if (n >= TEST_FROM && !((n - TEST_FROM) % TEST_EVERY) && report->pages < TEST_PAGES && (u32)(report + 1) + PAGE_W * PAGE_H * 2 * (report->pages + 1) <= (u32)disc_place) {
		u32 *to = (u32*)((u8*)(report + 1) + PAGE_W * PAGE_H * 2 * report->pages); const u32 *from = (const u32*)page_memory(page);
		report->page_show[report->pages++] = n; for (i = 0; i < PAGE_W * PAGE_H / 2; i++) to[i] = from[i];
	}
	if (report->shows >= TEST_SHOWS) { over = 1; game_exit(); }
}
/* The player: TEST_PAD=second/10,buttons,second/10,buttons,... each until the next one; 0x10000 is the key M, 0x20000 Esc.
 * With TEST_PAD_PICTURES the times are pictures of the game, as in demos.py's plans */
u32 test_pad(void) {
	extern volatile u8 scancodes[];
#ifdef TEST_PAD
	static const u32 plan[] = {TEST_PAD}; static u32 i, b; u32 t = (ticks - started) / 20;	/* goes on where it was: a long plan took 6 % of all time */
#ifdef TEST_PAD_PICTURES
	extern u32 picture_flips; t = picture_flips;
#endif
	if (!started) t = 0;
	for (; i + 1 < sizeof plan / 4 && t >= plan[i]; i += 2) b = plan[i + 1];
#ifdef TEST_POKE					/* first and last of these times, address, word: as psx.exe's `poke=` */
	{ static const u32 poke[] = {TEST_POKE}; if (t >= poke[0] && t <= poke[1]) SW(poke[2], poke[3]); }
#endif
	scancodes[0x32] = b >> 16 & 1; scancodes[1] = b >> 17 & 1;
	return b & 0xffff;
#else
	return 0;
#endif
}
static u32 said;
#ifdef TEST_TRACE					/* -DTEST_TRACE=from,to: steps, lists and changes of the display between these steps, each with its tick */
void test_trace(const char *what, u32 a, u32 b, u32 c, u32 d) {
	static const u32 range[] = {TEST_TRACE}; extern u32 test_steps;
	if (!what || test_steps < range[0] || test_steps > range[1] || !(*what == 'S' || *what == 'L')) return;
	test_say(what, ticks - started); test_say("  ", a << 24 | (b & 0xfff) << 12 | (c & 0xfff));
}
#endif
#ifdef TEST_KEYS					/* what the program gets to see of the controller, and when */
void test_buttons(u32 b) { static u32 was; if (b != was && started && !over) { test_say("b", (ticks - started) / 20 << 16 | b); was = b; } }
#endif
void test_say(const char *what, u32 v) {
	u32 i;
	if (said > 2000) return;
	while (*what && said < 4076) report->said[said++] = *what++;
	report->said[said++] = ' '; for (i = 0; i < 8; i++) report->said[said++] = "0123456789abcdef"[v >> (28 - 4 * i) & 15];
	report->said[said++] = '\n';
}
#ifdef TEST_GTE						/* the DSP's perspective against gte.c's, TEST_GTE times */
void gte_rtps_c(void); void gte_rtpt_c(void); void gte_ncs_c(void); void gte_nct_c(void); void gte_nccs_c(void); void gte_ncct_c(void); void gte_ncds_c(void); void gte_ncdt_c(void);
static u32 seed = 12345;
static u32 any(void) { seed = seed * 0x41c64e6du + 0x3039; return seed >> 16 | seed << 16; }
static s32 within(s32 n) { return (s32)(any() % (2 * n + 1)) - n; }
void test_gte(void) {
	u32 i, k, bad = 0, first = 0, d[32], f, was[32], t0, t1, wide, cross, crossed;
	for (i = 0; i < TEST_GTE; i++) {
		wide = i % 3 == 2;
		if (i % 4 == 0) {
			for (k = 0; k < 8; k++) gte_set_control(k, wide ? any() : k < 5 ? ((u32)within(4096) << 16 | (within(4096) & 0xffff)) : (u32)within(k == 7 ? 20000 : 8000));
			gte_set_control(24, wide ? any() : 160 << 16); gte_set_control(25, wide ? any() : 120 << 16); gte_set_control(26, any() % (wide ? 65536 : 1000)); gte_set_control(27, any()); gte_set_control(28, any());
		}
		for (k = 0; k < 6; k++) gte_set(k, wide ? any() : (u32)within(3000) << 16 | (within(3000) & 0xffff));
		for (k = 12; k < 20; k++) gte_set(k, any());
		for (k = 0; k < 32; k++) was[k] = gte_data[k];
		if (i & 1) gte_rtps_c(); else gte_rtpt_c();
		for (k = 0; k < 32; k++) d[k] = gte_data[k]; f = gte_control[31];
		for (k = 0; k < 32; k++) gte_data[k] = was[k];
		if (i & 1) gte_rtps(); else gte_rtpt();
		cross = gte_data[24]; crossed = gte_crossed;
		if (i & 2) gte_rest(); FRESH(7);
		if (gte_control[31] != f) { if (!bad++) first = i << 8 | 63; if (bad < 4) { test_say("flags", gte_control[31]); test_say("should be", f); } }
		else for (k = 0; k < 32; k++) if (gte_data[k] != d[k]) { if (!bad++) first = i << 8 | k; if (bad < 4) { test_say("case and register", i << 8 | k); test_say("is", gte_data[k]); test_say("should be", d[k]); } break; }
		if (crossed != !(i & 1) * 255u) { if (!bad++) first = i << 8 | 61; }
		if (!(i & 1)) { gte_nclip(); if (cross != gte_data[24]) { if (!bad++) first = i << 8 | 62; } }
	}
	for (i = 0; i < TEST_GTE; i++) {
		static void (*const theirs[])(void) = {gte_ncs_c, gte_nct_c, gte_nccs_c, gte_ncct_c, gte_ncds_c, gte_ncds_c, gte_ncdt_c, gte_ncdt_c}, (*const ours[])(void) = {gte_ncs, gte_nct, gte_nccs, gte_ncct, gte_ncds, gte_ncds, gte_ncdt, gte_ncdt};
		wide = i % 3 == 2;
		if (i % 5 == 0) for (k = 8; k < 13; k++) gte_set_control(k, wide ? any() : (u32)within(4096) << 16 | (within(4096) & 0xffff));
		if (i % 7 == 0) for (k = 13; k < 24; k++) gte_set_control(k, wide ? any() & (k < 16 || k > 20 ? 0x3ffffff : ~0u) : k < 16 || k > 20 ? any() & 0xfff : (any() & 0x0fff0fff));
		for (k = 0; k < 6; k++) gte_set(k, wide ? any() : (u32)within(4096) << 16 | (within(4096) & 0xffff));
		gte_set(6, any()); for (k = 20; k < 23; k++) gte_set(k, any());
		k = i % 8; if (k == 5 || k == 7) gte_set(8, any() % 4097); else gte_rtps();
		if (i & 8) gte_fog();
		for (k = 0; k < 32; k++) was[k] = gte_data[k]; wide = *(volatile u8*)&gte_stale;
		theirs[i % 8]();
		if (i % 8 == 4 || i % 8 == 6) for (k = 8; k < 32; k += 16) was[k] = gte_data[k], wide = *(volatile u8*)&gte_stale;	/* it has asked for these */
		for (k = 0; k < 32; k++) d[k] = gte_data[k];
		for (k = 0; k < 32; k++) gte_data[k] = was[k];
		gte_stale = (u8)wide;
		ours[i % 8](); cross = gte_stale & 5; if (i & 16) FRESH(7); else FRESH(2);
		for (k = 0; k < 32; k++) if (gte_data[k] != d[k] && !(cross && !(i & 16) && (k == 8 || k == 24)) && !(k == 8 || k == 24)) { if (!bad++) first = i << 8 | k; if (bad < 4) { test_say("light case and register", i << 8 | k); test_say("is", gte_data[k]); test_say("should be", d[k]); } break; }
	}
	for (i = 0; i < 4 * TEST_GTE; i++) {				/* falcon/gte_short.s */
		void gte_nclip_c(void); void gte_mvmva_c(u32 op); void gte_avsz3_c(void); void gte_avsz4_c(void); void gte_gpf_c(u32 op);
		static void (*const theirs[])(void) = {gte_nclip_c, gte_avsz3_c, gte_avsz4_c}, (*const ours[])(void) = {gte_nclip, gte_avsz3, gte_avsz4}; u32 op = 0x4a000012 | (any() & 0x1fe400) | (i & 31 ? 1u << 19 : 0);
		wide = i % 5 == 4;
		if (i % 16 == 0) for (k = 0; k < 31; k++) gte_set_control(k, wide ? any() : (k & 7) < 5 ? (u32)within(4096) << 16 | (within(4096) & 0xffff) : (u32)within(200000));
		for (k = 0; k < 28; k++) if (k != 15) gte_set(k, wide ? any() : (u32)within(3000) << 16 | (within(3000) & 0xffff));
		gte_stale = 0; gte_crossed = 0; for (k = 0; k < 32; k++) was[k] = gte_data[k];
		if (i % 7 == 3) op = 0x4a00003d | (any() & 1u << 19) | (any() & 1u << 10);
		if (i % 7 == 3) gte_gpf_c(op); else if (i & 3) gte_mvmva_c(op); else theirs[i / 4 % 3]();
		for (k = 0; k < 32; k++) d[k] = gte_data[k], gte_data[k] = was[k];
		f = gte_control[31]; gte_control[31] = 0x5555;
		if (i % 7 == 3) gte_gpf(op); else if (i & 3) gte_mvmva(op); else ours[i / 4 % 3]();
		if (gte_control[31] != f) { if (!bad++) first = i << 8 | 63; if (bad < 4) { test_say("short: case, op", i); test_say("flags", gte_control[31]); test_say("should be", f); } }
		else for (k = 0; k < 32; k++) if (gte_data[k] != d[k]) { if (!bad++) first = i << 8 | k; if (bad < 4) { test_say("short: case and register", i << 8 | k); test_say("op", op); test_say("is", gte_data[k]); test_say("should be", d[k]); } break; }
	}
	test_say("gte cases", TEST_GTE); test_say("gte wrong", bad); test_say("gte first", first);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_rtpt(); t1 = machine_fine(); test_say("1000 rtpt in 7.56 us", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_rtps(); t1 = machine_fine(); test_say("1000 rtps", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 100; i++) gte_rtpt_c(); t1 = machine_fine(); test_say("100 rtpt in C", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_ncs(); t1 = machine_fine(); test_say("1000 ncs in 7.56 us", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_ncct(); t1 = machine_fine(); test_say("1000 ncct", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_ncds(); t1 = machine_fine(); test_say("1000 ncds", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_ncdt(); t1 = machine_fine(); test_say("1000 ncdt", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 100; i++) gte_ncdt_c(); t1 = machine_fine(); test_say("100 ncdt in C", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 100; i++) gte_ncct_c(); t1 = machine_fine(); test_say("100 ncct in C", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) { gte_crossed = 0; gte_nclip(); } t1 = machine_fine(); test_say("1000 nclip", t1 - t0);
	{ void gte_nclip_c(void); void gte_mvmva_c(u32 op); for (k = 12; k < 15; k++) gte_data[k] = 0x100020 * k & 0x3ff03ff; for (k = 0; k < 6; k++) gte_data[k] = 0x01000040; for (k = 0; k < 8; k++) gte_control[k] = 0x04000200;
	t0 = machine_fine(); for (i = 0; i < 1000; i++) { gte_crossed = 0; gte_nclip_c(); } t1 = machine_fine(); test_say("1000 nclip in C", t1 - t0);
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_mvmva(0x4a486012); t1 = machine_fine(); test_say("1000 mvmva", t1 - t0);
	gte_data[8] = 0x800; for (k = 9; k < 12; k++) gte_data[k] = 0x300 * k & 0xfff; gte_stale = 0;
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_gpf(0x4a08003d); t1 = machine_fine(); test_say("1000 gpf", t1 - t0);
	{ void gte_gpf_c(u32 op); for (k = 9; k < 12; k++) gte_data[k] = 0x300 * k & 0xfff; t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_gpf_c(0x4a08003d); t1 = machine_fine(); test_say("1000 gpf in C", t1 - t0); }
	t0 = machine_fine(); for (i = 0; i < 1000; i++) gte_mvmva_c(0x4a486012); t1 = machine_fine(); test_say("1000 mvmva in C", t1 - t0); }
	for (i = 0; i < 32; i++) gte_data[i] = gte_control[i] = 0;
	gte_dirty = gte_unlit = 3;
}
#endif
void hardware_say(void); extern volatile u32 status_register; extern u32 in_interrupt; extern u8 in_tick, in_nested;
#ifdef TEST_ENTER
u32 entered[4096][2], entered_n;
void test_entered(u32 at) { if (!unknown_calls) { u32 *e = entered[entered_n++ & 4095]; e[0] = at; e[1] = sp; } }
#endif
void test_end(void) {						/* TOS is there again */
	u32 i;
	over = 1;
	report->ticks = ticks - started; report->missed = ticks_missed; report->crashed = crashed; report->vector = crash_vector;
	for (i = 0; i < 18; i++) report->registers[i] = crash_registers[i];
	report->unknown[0] = unknown_calls; report->unknown[1] = unknown_call; report->disc[0] = disc_missing; report->disc[1] = disc_missed;
	code_check(1);
	if (crashed) { extern u32 crash_frame[3]; test_say("frame", crash_vector); test_say("  status", crash_frame[0]); test_say("  pipe", crash_frame[1]); test_say("  address", crash_frame[2]); }
#ifdef TEST_LISTS
	{ extern u32 lists_done, lists_wrong, lists_what[8]; test_say("polygons both ways", lists_done); test_say("wrong ones", lists_wrong); for (i = 0; i < 4; i++) test_say("  first", lists_what[i]); }
#endif
	{ extern u32 unknown_from; if (unknown_calls) test_say("unknown call from", unknown_from); }
	test_say("mixing, 7.56 us", test_mixing[0]); test_say("pieces", test_mixing[1]); test_say("notes", test_mixing[2]); test_say("with music", test_mixing[3]);
	{ void gpu_say(void); gpu_say(); }
#ifdef TEST_DMA
	test_say("transfers", transfers); file_put("TEST.DMA", transfer, sizeof transfer, 0);
#endif
	hardware_say(); test_say("in_interrupt", in_interrupt); test_say("status", status_register); test_say("in_tick", in_tick); test_say("in_nested", in_nested);
#ifdef TEST_PEEK					/* words of the program's memory: -DTEST_PEEK=0x80012340u,... */
	{ static const u32 peek[] = {TEST_PEEK}; for (i = 0; i < sizeof peek / 4; i++) test_say("at", peek[i]), test_say("  is", LW(peek[i])); }
#endif
	{ extern u32 exit_from[4]; for (i = 0; i < 4; i++) report->exit_from[i] = exit_from[i]; if (!report->stack) report->stack = sp; }
	file_put("TEST.BIN", report, sizeof(struct Report) + PAGE_W * PAGE_H * 2 * report->pages, 0);
#ifdef TEST_SOUND
	file_put("TEST.SND", sound_kept, sound_n * 2, 0);
#endif
#ifdef TEST_ENTER
	{ static u32 last[4096][2]; for (i = 0; i < 4096; i++) last[i][0] = entered[entered_n + i & 4095][0], last[i][1] = entered[entered_n + i & 4095][1]; file_put("TEST.FUN", last, sizeof last, 0); }
#endif
#ifdef TEST_VRAM
	file_put("TEST.VRM", vram, 1024 * 1024, 0);
#endif
	file_put("TEST.END", report, 4, 0);
}
#endif
