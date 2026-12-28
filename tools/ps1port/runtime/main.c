/* A game on the Falcon: its program and arguments, the clock, the controller and files (port.s has the rest) */
#include "system.h"
#include "gpu.h"

extern volatile u32 ticks; extern u32 picture_flips, picture_flipped, high_end, crash_registers[18], drawn_at[3]; extern u8 scancodes[256]; extern volatile u8 joystick; extern u16 crash_vector;
extern const u8 program_image[]; extern const u32 program_sector, program_at, program_size, program_sp; void program_start(u32 count, u32 arguments, u32 stack);	/* from build.py */
extern const u32 program_arguments[], program_argument_count;
extern const u32 program_gp;
u32 timer_value(void); void game_exit(void) __attribute__((noreturn));
void tos_enter(void); void tos_leave(void); s32 gemdos_call(const void *frame, u32 bytes);
void disc_open(void);

/* ---- Files -------------------------------------------------------------------------------------- */
/* All of these swap low memory twice, about a fifth of a second */
static s32 call_1(u16 f, u16 a) { u16 w[2]; w[0] = f; w[1] = a; return gemdos_call(w, 4); }
static s32 call_name(u16 f, const char *name, u16 mode) { u16 w[4]; w[0] = f; *(const char**)(w + 1) = name; w[3] = mode; return gemdos_call(w, 8); }
static s32 call_data(u16 f, u16 handle, void *at, u32 n) { u16 w[6]; w[0] = f; w[1] = handle; *(u32*)(w + 2) = n; *(void**)(w + 4) = at; return gemdos_call(w, 12); }
static s32 call_seek(u16 handle, u32 at) { u16 w[5]; w[0] = 66; *(u32*)(w + 1) = at; w[3] = handle; w[4] = 0; return gemdos_call(w, 10); }
s32 file_read(const char *name, u32 from, void *at, u32 n) {
	s32 h, r;
	tos_enter();
	h = call_name(61, name, 0); r = h;
	if (h >= 0) { if (from) call_seek((u16)h, from); r = call_data(63, (u16)h, at, n); call_1(62, (u16)h); }
	tos_leave();
	return r;
}
s32 file_put(const char *name, const void *at, u32 n, u32 more) {	/* with TOS alive */
	s32 h = more ? call_name(61, name, 2) : call_name(60, name, 0), r = h;
	if (h >= 0) { if (more) { u16 w[5]; w[0] = 66; *(u32*)(w + 1) = 0; w[3] = (u16)h; w[4] = 2; gemdos_call(w, 10); } r = call_data(64, (u16)h, (void*)at, n); call_1(62, (u16)h); }
	return r;
}
s32 file_write(const char *name, const void *at, u32 n, u32 more) {
	s32 r;
	tos_enter(); r = file_put(name, at, n, more); tos_leave();
	return r;
}

/* ---- What the C of the translator calls ---------------------------------------------------------- */
extern u8 image_start[], image_text_end[];
u64 machine_lost(u32 at) {
	extern u32 unknown_calls, unknown_call, unknown_from; unknown_calls++; unknown_call = at; unknown_from = (u32)__builtin_return_address(0);
#ifdef TEST
	{ void test_lost(u32 at); test_lost(at); }
#endif
	return 0;
}
u64 machine_through(u32 at, u32 a0, u32 a1, u32 a2, u32 a3) {
	u32 w = LW(at);
	u32 i;
	if (w >= (u32)image_start && w < (u32)image_text_end && !(w & 1)) return ((Shape)w)(a0, a1, a2, a3);
	/* a function that the program has loaded: what was put there at the start is overwritten */
	for (i = 0; i < known_functions; i++) if (known[i].at == at) { SW(at, (u32)known[i].call); return known[i].call(a0, a1, a2, a3); }
	{ extern u32 patched[0x800]; if (at - (u32)patched < sizeof patched) return 0; }	/* the BIOS's own, which programs find by its tables */
	return machine_lost(at);
}
void machine_wide(u32 at) {
	/* The number of its row is kept in place of its first instruction, or of its second if machine_through needs the
	   first; the PlayStation has no instructions that begin with this byte */
	extern u32 r_a0, r_a1, r_a2, r_a3, r_v0, r_v1;
	u32 w = LW(at); const struct Wide *k; u64 x;
	if (w >> 24 != 0xee) w = LW(at + 4);
	if (w >> 24 == 0xee && (k = &wide_calls[w & 0xffffff])->at == at) { k->call(); return; }
	for (k = wide_calls; k->at; k++) if (k->at == at) { SW(k->both ? at + 4 : at, 0xee000000u | (k - wide_calls)); k->call(); return; }
	x = machine_through(at, r_a0, r_a1, r_a2, r_a3); r_v0 = FIRST(x); r_v1 = SECOND(x);
}
u32 unknown_calls, unknown_call, unknown_from;
u32 load_any(u32 a) { u32 k = (a & 3) * 8, b = a & ~3u; return k ? LW(b) >> k | LW(b + 4) << (32 - k) : LW(b); }
void store_any(u32 a, u32 v) { if (!(a & 3)) SW(a, v); else { SB(a, v); SB(a + 1, v >> 8); SB(a + 2, v >> 16); SB(a + 3, v >> 24); } }
u32 load_left(u32 a, u32 t) { u32 k = (a & 3) * 8, w = LW(a & ~3u); return (t & 0x00ffffffu >> k) | w << (24 - k); }
u32 load_right(u32 a, u32 t) { u32 k = (a & 3) * 8, w = LW(a & ~3u); return k ? (t & 0xffffffffu << (32 - k)) | w >> k : w; }
void store_left(u32 a, u32 t) { u32 k = (a & 3) * 8, w = LW(a & ~3u); SW(a & ~3u, (w & (k == 24 ? 0 : 0xffffff00u << k)) | t >> (24 - k)); }
void store_right(u32 a, u32 t) { u32 k = (a & 3) * 8, w = LW(a & ~3u); SW(a & ~3u, (w & (k ? (1u << k) - 1 : 0)) | t << k); }

/* ---- Time ---------------------------------------------------------------------------------------- */
u32 machine_time(void) { return ticks; }
u32 machine_fine(void) {					/* 661.5 of them in a tick, whose timer counts from 192 down */
	u32 t, c;
	do { t = ticks; c = timer_value(); } while (t != ticks);
	return t * 1323 / 2 + (192 - c) * 441 / 128;
}

/* A stack for a thread, as thread_switch in port.s leaves it: eleven registers and where it goes on */
void *thread_new(u32 n, u32 stack) {
	extern u32 thread_room[3][4096]; void thread_begin(void); u32 *p = thread_room[n - 1] + 4096 - 14, i;
	for (i = 0; i < 11; i++) p[i] = 0;
	p[11] = (u32)thread_begin;
	return p;
}

/* ---- The controller ------------------------------------------------------------------------------ */
/* Bits of the original: 0 select, 3 start, 4 to 7 up right down left, 8 to 11 L2 R2 L1 R1, 12 to 15 triangle circle cross square */
static const struct { u8 key, bit; } keys[] = {
	{0x48, 4}, {0x4d, 5}, {0x50, 6}, {0x4b, 7},		/* the arrows */
	{0x1c, 3}, {0x72, 3}, {0x0f, 0},			/* Return, Enter: start; Tab: select */
	{0x39, 14}, {0x1d, 15}, {0x38, 13}, {0x2a, 12},		/* space: cross, Control: square, Alternate: circle, left Shift: triangle */
	{0x2c, 15}, {0x2d, 14}, {0x2e, 13}, {0x1f, 12},		/* and Z X C S for them */
	{0x10, 10}, {0x11, 11}, {0x02, 8}, {0x03, 9},		/* Q W: L1 R1, 1 2: L2 R2 */
};
volatile u32 leaving;
/* The program looks at its controller once a picture, and that may be every two seconds.  So what was pressed stays so until
 * the program has made two more pictures: then it has looked at least once.  Not where no pictures follow each other */
static u32 lasting(u32 b) {
	static u32 was, stays, tick[16], flip[16]; u32 i, all = stays | (b & ~was);
	for (i = 0; all >> i; i++) if (all >> i & 1) {
		if (b & ~was & 1u << i) { tick[i] = ticks; flip[i] = picture_flips; if (ticks - picture_flipped < 1000) stays |= 1u << i; }
		else if (picture_flips - flip[i] >= 2 || ticks - tick[i] > 2000) stays &= ~(1u << i);
	}
	was = b;
	return b | stays;
}
static u32 read_controller(void) {
	u32 b = 0, i; u8 j = joystick;
	for (i = 0; i < sizeof keys / sizeof *keys; i++) if (scancodes[keys[i].key] | scancodes[keys[i].key + 128]) b |= 1u << keys[i].bit;
	{ static u8 was; i = scancodes[0x32] | scancodes[0x32 + 128]; if (i && !was) sound_off = !sound_off; was = i; }	/* M: silence, or sound again */
	for (i = 0; i < 10; i++) if (scancodes[0x3b + i] | scancodes[0xbb + i]) steps_each = i + 1;	/* F1 to F10: so many steps a picture */
	for (i = 0; i < 128; i += 4) *(u32*)(scancodes + 128 + i) = 0;
	if (j & 1) b |= 16; if (j & 2) b |= 64; if (j & 4) b |= 128; if (j & 8) b |= 32; if (j & 128) b |= 1u << 14;
	if (scancodes[0x01]) leaving = 1;			/* Esc */
#ifdef TEST
	{ u32 test_pad(void); b |= test_pad(); }
#endif
	return ~lasting(b) & 0xffff;
}

/* ---- The clock's turn (port.s) ------------------------------------------------------------------- */
/* What a program does with each blank, music and a controller's driver of its own, may take longer than the time between two of
 * them: Crash Bandicoot came to its pictures in a tenth of the time.  So the program itself gets twice as long as its interrupts:
 * these are what it is owed, in 1/132300 s, and while that is more than 40 ms, blanks are left out and timers wait.  An
 * interrupt that changes to another thread comes back much later: that does not count.  Nor does all of one that takes longer
 * than 40 ms, as that is a part of the game (Tekken 3 draws in one).  And if the program only waits, nothing is owed */
#ifndef SHARE
#define SHARE 2
#endif
enum { OWED = 5292, MOST_OWED = 132300 };
static u32 last_tick, owed, left_at; u32 interrupts_wait, program_waits, program_had;	/* program_had: its own time, for the disc drive */
void interrupt_tick(void) {
	extern u32 threads_changed; u32 n = 0, t = machine_fine() - left_at, threads;
	COUNT(7, 1);
	if (!in_interrupt) program_had += t;
	owed = owed > t && !program_waits ? owed - t : 0; program_waits = 0;
	while (last_tick != ticks && n++ < 16) {
		last_tick++;
		hardware_tick(ticks);
		if (!(last_tick & 3)) {
			pad_buttons = read_controller();
#ifdef TEST_KEYS
			{ void test_buttons(u32 b); test_buttons(~pad_buttons & 0xffff); }
#endif
			if (owed < OWED) hardware_vblank();
		}
		interrupts_wait = owed >= OWED;
		t = machine_fine(); threads = threads_changed;
		if (!hardware_busy()) deliver_interrupts();	/* else with the end of that access */
		t = machine_fine() - t; if (threads == threads_changed) owed += SHARE * (t < OWED ? t : OWED);
		if (owed > MOST_OWED) owed = MOST_OWED;
	}
	left_at = machine_fine();
	if (n >= 16) last_tick = ticks;				/* blanks that are lost */
	if (leaving) game_exit();
}
u32 exit_from[4];						/* who has ended it, for test.c */
void machine_exit(void) { u32 i; exit_from[0] = (u32)__builtin_return_address(0); for (i = 1; i < 4; i++) exit_from[i] = LW(sp + 4 * i); game_exit(); }

/* Gran Turismo is three programs that start each other.  build.py puts all of them behind the disc's sectors as they are when
 * they begin, already unpacked; FROM is where they begin on the disc.  The next one gets the machine's stack for itself, too */
extern const struct Other { u32 from, at, size, stack, sector; } program_others[]; void disc_words(u32 sector, u32 *to, u32 n); void machine_restart(void (*next)(void)) __attribute__((noreturn));
static u32 next_count, next_arguments;
static void program_next(void) { program_start(next_count, next_arguments, sp); exit_from[0] = (u32)program_next; exit_from[1] = sp; game_exit(); }
u32 program_exec(u32 header, u32 count, u32 arguments) {
	const struct Other *p = program_others; u32 i;
	while (p->from != LW(header)) if (!p++->from) return 0;
	disc_words(p->sector, (u32*)p->at, p->size >> 2);
	i = LW(header + 32) + LW(header + 36); sp = i ? i : p->stack; next_count = count; next_arguments = arguments;
	machine_restart(program_next);
}

/* ---- Start --------------------------------------------------------------------------------------- */
void port_main(void) {
	u32 i, *to = (u32*)program_at; const u32 *from = (const u32*)program_image; u32 stack = program_sp, arguments = 0;
	/* the game's memory: what the BIOS leaves is 0 */
	for (i = 0x10000; i < 0x200000; i += 4) *(u32*)(0x80000000u + i) = 0;
	for (i = 0; i < 1024; i += 4) *(u32*)(0x1f800000u + i) = 0;
	if (program_sector) { disc_open(); disc_words(program_sector, to, program_size >> 2); } else for (i = 0; i < program_size; i += 4) *to++ = *from++;
	for (i = 0; i < known_at_start; i++) if (known[i].at - program_at < program_size) SW(known[i].at, (u32)known[i].call);
	if (program_argument_count) {
		stack = (stack - 4 * program_argument_count - 32) & ~7u; arguments = stack + 24;
		for (i = 0; i < program_argument_count; i++) SW(arguments + 4 * i, program_arguments[i]);
	}
	last_tick = ticks;
#ifdef TEST
	{ void test_start(void); test_start(); }
#endif
	kernel_start(); if (!program_sector) disc_open(); hardware_start(); sound_start(); gpu_start(); gpu_control(0);
#ifdef TEST_MIX
	{ void test_mix(void); test_mix(); }
#endif
	{
		extern u32 r_gp __attribute__((weak));
		if (&r_gp) r_gp = program_gp;
	}
	sp = stack;
	asm volatile("" : : : "memory");
	program_start(program_argument_count, arguments, stack);
	exit_from[0] = (u32)program_start; exit_from[1] = sp;
	game_exit();
}
