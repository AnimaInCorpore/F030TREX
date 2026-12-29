/* The registers from 0x1F801000 on: interrupts, DMA, timers, controllers and the disc drive.
 * A model of what the programs' libraries expect, not of the machine: whatever only takes time takes none.
 * What a register starts is done at once, and its interrupt comes with the program's next look at a register
 * or with the next tick, so never before the instruction after it. */
#include "system.h"

volatile u32 pad_buttons = 0xffff; u32 pads_connected = 1;
u32 disc_tracks, disc_track[17];
static struct { u32 address, blocks, control; } dma[7];
static u32 dma_control, dma_interrupt; SHARED u32 dma_done;	/* SHARED: with regs.s */
SHARED struct { u32 mode, target, from; } counter[3];
static u32 now;						/* 1/200 s */
static volatile u32 busy; SHARED volatile u32 missed;			/* in here already */

/* ---- The disc drive ---------------------------------------------------------------------------- */
static struct Answer { u8 kind, length, data[8]; } answer[8]; static u32 answers;
static u8 cd_index, cd_enabled, cd_flag, cd_mode, cd_parameter[16], cd_result[8], cd_parameters, cd_results, cd_taken;
static u32 cd_target, cd_moves, cd_at, cd_reading, cd_playing, cd_since, cd_next, cd_last, cd_waits, cd_asked;
static const u8 *cd_sector; static u8 cd_header[8];
static u32 cd_from, cd_to; static const u8 *cd_data;	/* what is left of the data buffer */

static u8 bcd(u32 v) { return (u8)(v / 10 * 16 + v % 10); }
static u32 binary(u8 v) { return (v >> 4) * 10 + (v & 15); }
/* Compressed sound (XA) lies between other sectors, one in 4 to 16 for each channel.  build.py has put it into the file of
 * the music; here stands where it was: first sector, how far apart, how many; file << 8 | channel; first block of music, blocks.
 * While a program plays that, the head moves in real time, whatever the program does */
extern const u32 disc_streams, disc_stream[][6];
/* After the command to read, the library asks how much is still to come, and takes 0 for a failure: it reads again, from
 * where the head is by then.  On the original the first sector never comes that soon, but here interrupts and the file may
 * take all of the 30 ms.  So the program has to have had 20 ms for itself (program_had, main.c), or a second has passed */
#if !defined HOST && !defined TEST_HASTY
extern u32 program_had;						/* 1/132300 s */
#define CD_EARLY() (cd_first && program_had - cd_began < 2646 && (s32)(now - cd_next) < 200)
#else
static u32 program_had;
#define CD_EARLY() 0
#endif
static u32 cd_first, cd_began;
static u32 cd_filter, cd_streaming, cd_base; static const u32 *cd_stream;
static const u32 *cd_sound(u32 n) {
	u32 i; const u32 *s = disc_stream[0];
	for (i = 0; i < disc_streams; i++, s += 6) { u32 d = n - s[0]; if (d < s[1] * s[2] && !(d % s[1])) return s; }
	return 0;
}
static u32 cd_near_sound(u32 n) { u32 i; for (i = 0; i < disc_streams; i++) if (n + 32 >= disc_stream[i][0] && n < disc_stream[i][0] + disc_stream[i][1] * disc_stream[i][2]) return 1; return 0; }
static u32 cd_position(void) { return cd_playing ? cd_at + (now - cd_since) * 3 / 8 : cd_at; }
static u8 *cd_answer(u32 kind, u32 n) {
	struct Answer *a = answer + (answers < 8 ? answers++ : 7);
	a->kind = (u8)kind; a->length = (u8)n; a->data[0] = (u8)(2 | (cd_reading ? 0x20 : 0) | (cd_playing ? 0x80 : 0));
	return a->data;
}
static void cd_time(u8 *to, u32 sector) { to[0] = bcd(sector / 4500); to[1] = bcd(sector / 75 % 60); to[2] = bcd(sector % 75); }
#ifdef TEST
static u32 cd_count[5];					/* sectors offered, not taken; reads begun, commands; reads from where the head was: a library that tries again? */
#define CD_COUNT(n) (cd_count[n]++)
#else
#define CD_COUNT(n) ((void)0)
#endif
static void cd_command(u32 c) {
	u32 n = cd_parameters, i, t; u8 *p = cd_parameter, *a;
	cd_parameters = 0; cd_last = c; CD_COUNT(3); if (c == 6 || c == 0x1b) CD_COUNT(2);
#ifdef TEST_CD
	{ void test_say(const char *what, u32 v); if (now > TEST_CD) test_say(c == 2 ? "to" : "cd", c == 2 && n >= 3 ? (binary(p[0]) * 60 + binary(p[1])) * 75 + binary(p[2]) - 150 : c << 24 | cd_at); }
#endif
#ifdef HOST
	host_drive(now, c, n ? p[0] : 0, c == 2 && n >= 3 ? (binary(p[0]) * 60 + binary(p[1])) * 75 + binary(p[2]) - 150 : cd_at);
#endif
	switch (c) {
	case 0x02: if (n >= 3) cd_target = (binary(p[0]) * 60 + binary(p[1])) * 75 + binary(p[2]) - 150, cd_moves = 1; cd_answer(3, 1); break;
	case 0x03:
		if (n && p[0]) { t = binary(p[0]); cd_target = disc_track[t <= disc_tracks ? t : 1]; cd_moves = 1; }
		if (cd_playing && !cd_moves) { cd_answer(3, 1); break; }		/* it just goes on */
		if (cd_moves) cd_at = cd_target;
		cd_moves = 0;
		for (t = 1; t < disc_tracks && disc_track[t + 1] <= cd_at + 74; t++);	/* places without their frames are common */
		cd_reading = 0; cd_playing = 1; cd_since = now; sound_track(cd_at, disc_track[t + 1]); sound_feed(); cd_answer(3, 1); break;
	case 0x06: case 0x1b:
		if (!cd_moves) CD_COUNT(4);
		sound_silence(); if (cd_moves) cd_at = cd_target; cd_moves = cd_playing = 0; cd_answer(3, 1); cd_reading = cd_first = 1; cd_began = program_had; cd_next = now + 6; cd_waits = 0;
		cd_streaming = cd_mode & 0x40 && cd_near_sound(cd_at); cd_stream = 0; cd_base = cd_at; cd_since = now + 6; break;
	case 0x0d: if (n > 1) cd_filter = p[0] << 8 | p[1]; cd_stream = 0; cd_answer(3, 1); break;
	case 0x08: case 0x09: sound_silence(); cd_answer(3, 1); cd_at = cd_position(); cd_reading = cd_playing = 0; cd_answer(2, 1); break;
	case 0x0a: sound_silence(); cd_reading = cd_playing = 0; cd_mode = 0; cd_answer(3, 1); cd_answer(2, 1); break;
	case 0x0e: if (n) cd_mode = p[0]; cd_answer(3, 1); break;
	case 0x10:
		if (cd_streaming && cd_at) {
			const u32 *s = cd_sound(cd_at - 1);
			cd_time(cd_header, cd_at + 149); cd_header[3] = 2;
			cd_header[4] = s ? s[3] >> 8 : 0; cd_header[5] = s ? (u8)s[3] : 0; cd_header[6] = s ? 0x64 : 8; cd_header[7] = s ? 1 : 0;
		}
		a = cd_answer(3, 8); for (i = 0; i < 8; i++) a[i] = cd_header[i]; break;
	case 0x11: {
		u32 q = cd_position();
		for (t = 1; t < disc_tracks && disc_track[t + 1] <= q + 150; t++);	/* the two seconds before a track are its index 0 */
		a = cd_answer(3, 8); a[0] = bcd(t); a[1] = q >= disc_track[t]; cd_time(a + 2, a[1] ? q - disc_track[t] : disc_track[t] - q); cd_time(a + 5, q + 150); break; }
	case 0x13: a = cd_answer(3, 3); a[1] = 1; a[2] = bcd(disc_tracks); break;
	case 0x14: { u8 m[3]; t = n ? binary(p[0]) : 0; cd_time(m, disc_track[t == 0 || t > disc_tracks ? disc_tracks + 1 : t] + 150); a = cd_answer(3, 3); a[1] = m[0]; a[2] = m[1]; break; }
	case 0x15: case 0x16: cd_at = cd_target; cd_answer(3, 1); cd_answer(2, 1); break;
	case 0x19: a = cd_answer(3, 4); a[0] = 0x94; a[1] = 9; a[2] = 0x19; a[3] = 0xc0; break;
	case 0x1a: cd_answer(3, 1); a = cd_answer(2, 8); a[0] = 2; a[1] = 0; a[2] = 0x20; a[3] = 0; a[4] = 'S'; a[5] = 'C'; a[6] = 'E'; a[7] = 'A'; break;
	case 0x07: case 0x12: case 0x1e: cd_answer(3, 1); cd_answer(2, 1); break;
	default: cd_answer(3, 1); break;
	}
}
/* Something for the program?  One answer at a time, each after it has taken the last */
u32 looked;							/* the program itself has read a register since the last sector */
#if defined HOST || !defined PATIENCE				/* build.py's -DPATIENCE=ticks; 24 for Toshinden */
enum { UNHURRIED = 0 };
#else
enum { UNHURRIED = PATIENCE };
#endif
static void cd_offer(void) {				/* the sector at the head, to the program */
	u32 i; cd_first = 0;
	CD_COUNT(0); if (cd_waits) CD_COUNT(1);
	looked = 0; cd_next = now; cd_waits = 1; cd_asked = 0;
	cd_sector = disc_sector(cd_at++);	cd_next = machine_time();		/* reading a file for it may take longer than it waits */
	if (cd_sector) for (i = 0; i < 8; i++) cd_header[i] = cd_sector[12 + i];
	cd_answer(1, 1);
}
static void cd_sounding(void) {
	s32 to = (s32)(cd_base + (s32)(now - cd_since) * (cd_mode & 0x80 ? 6 : 3) / 8);
	while ((s32)cd_at < to) {
		const u32 *s = cd_sound(cd_at);
		if (s) {
			if (s != cd_stream && (!(cd_mode & 8) || s[3] == cd_filter)) { cd_stream = s; sound_stream(s[4] + (cd_at - s[0]) / s[1] * s[5] / s[2], s[4] + s[5]); }
			cd_at++;
		} else if (cd_flag || answers || cd_waits && (s32)(now - cd_next) < 12) {
			if (disc_has(cd_at)) { cd_base = cd_at; cd_since = now; return; }		/* a film's pictures wait for the program */
			cd_at++;
		} else cd_offer();
	}
}
static void cd_go_on(u32 sectors) {
	u32 i;
	if (sectors && cd_streaming && cd_reading) { cd_sounding(); sectors = 0; }
	if (cd_flag) return;
	/* The next sector waits until the program has taken the last one, or a while if it does not want it: a 68030 takes
	   longer for that than the original's sectors are apart.  With PATIENCE it also waits that long while the program does
	   something else than to look at the machine: Toshinden still works on what the end of the file will overwrite.  Others
	   wait for a variable that their interrupt changes, and would load slowly */
	if (sectors && !answers && cd_reading && (s32)(now - cd_next) >= 0 && !(cd_waits && (s32)(now - cd_next) < 12) && (looked || (s32)(now - cd_next) >= UNHURRIED) && !CD_EARLY()) {
		cd_offer();
	}
	if (answers) {
		cd_flag = answer[0].kind; cd_results = answer[0].length; cd_taken = 0;
		for (i = 0; i < 8; i++) cd_result[i] = answer[0].data[i];
		answers--;
		for (i = 0; i < answers; i++) answer[i] = answer[i + 1];
		if (cd_enabled & cd_flag) STAT_SET(IRQ_CD);
	}
}
enum { TAKEN = 24 + 2048 };				/* nobody wants what follows, though whole sectors have it */
static u32 cd_byte(void) { if (cd_from >= cd_to || !cd_data) return 0; if (++cd_from >= TAKEN) cd_waits = 0; return cd_data[cd_from - 1]; }
static u32 cd_read(u32 a, u32 size) {
	switch (a & 3) {
	case 0: return cd_index | (cd_parameters ? 0 : 8) | 0x10 | (cd_taken < cd_results ? 0x20 : 0) | (cd_from < cd_to ? 0x40 : 0);
	case 1: return cd_taken < cd_results ? cd_result[cd_taken++] : 0;
	case 2: { u32 v = cd_byte(); if (size > 1) v |= cd_byte() << 8; return v; }
	default: return 0xe0 | (cd_index & 1 ? cd_flag : cd_enabled);
	}
}
static void cd_write(u32 a, u32 v) {
	v &= 0xff;
	switch (a & 3) {
	case 0: cd_index = v & 3; break;
	case 1: if (cd_index == 0) cd_command(v); break;
	case 2: if (cd_index == 0) { if (cd_parameters < 16) cd_parameter[cd_parameters++] = (u8)v; } else if (cd_index == 1) cd_enabled = (u8)v; break;
	case 3:
		if (cd_index == 0) {
			if (!(v & 0x80)) { cd_from = cd_to = 0; if (cd_asked) cd_waits = 0; }
			else if (cd_from >= cd_to) { cd_asked = 1; cd_data = cd_sector; cd_from = cd_mode & 0x20 ? 12 : 24; cd_to = cd_mode & 0x20 ? 2352 : 24 + 2048; }
		} else if (cd_index == 1) {
			if (cd_flag == 1 && v & 1) cd_next = machine_time();	/* from here on the sector waits: the interrupt may have been late by more than that, and Tombi does not see that one is missing */
			cd_flag &= ~(v & 31); if (v & 0x40) cd_parameters = 0;
		}
	}
}
/* N words into memory: byte by byte only where they are not in step */
static void cd_fetch(u32 at, u32 n) {
#ifdef TEST_CD_DATA
	{ void test_say(const char *what, u32 v); test_say("fetch to", at); test_say("  words, from", n << 16 | cd_from); if (cd_data) test_say("  first", *(u32*)(cd_data + cd_from)); }
#endif
	if (cd_data && !(cd_from & 3) && cd_from + 4 * n <= cd_to) {
		const u8 *p = cd_data + cd_from;
		cd_from += 4 * n; if (cd_from >= TAKEN) cd_waits = 0;
#ifndef HOST
		if (!((u32)p & 1)) {				/* the disc's order of bytes to that of memory */
			u16 *to = (u16*)at; const u16 *from = (const u16*)p; u32 lo, hi;
			for (; n; n--) { lo = *from++; hi = *from++; *to++ = (u16)(hi << 8 | hi >> 8); *to++ = (u16)(lo << 8 | lo >> 8); }
			return;
		}
#endif
		for (; n; n--, p += 4, at += 4) SW(at, p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24);
		return;
	}
	for (; n; n--, at += 4) { u32 v = cd_byte(); v |= cd_byte() << 8; v |= cd_byte() << 16; v |= cd_byte() << 24; SW(at, v); }
}

/* ---- DMA --------------------------------------------------------------------------------------- */
static void dma_ready(u32 c) {
	if (dma_interrupt >> (16 + c) & 1) { dma_interrupt |= 1u << (24 + c); if (dma_interrupt >> 23 & 1) { dma_interrupt |= 1u << 31; STAT_SET(IRQ_DMA); } }
}
void dma_over(u32 c) {
	if ((dma[c].control >> 9 & 3) == 1) dma[c].address = dma[c].address + 4 * (dma[c].blocks & 0xffff) * (dma[c].blocks >> 16) & 0xffffff;
	dma[c].control &= ~0x11000000u;
	dma_done |= 1u << c;
}
static void dma_run(u32 c) {
	u32 control = dma[c].control, at = 0x80000000u | (dma[c].address & 0x1ffffc), way = control >> 9 & 3, n = dma[c].blocks & 0xffff;
	if (way == 0) { if (!n) n = 0x10000; } else if (way == 1) n *= dma[c].blocks >> 16;
#ifdef HOST
	if (c == 3) { void host_transfer(u32 at, u32 n, u32 sector); host_transfer(at, n, cd_at - 1); }
#elif defined TEST_DMA
	{ void test_dma(u32 c, u32 at, u32 n, u32 sector); test_dma(c, at, n, cd_at - 1); }
#endif
	busy--;							/* what follows may take long, and time goes on */
	if (c < 2) { if (c) mdec_give(at, n); else mdec_take(at, n); busy++; return; }
	if (c == 6) {
#ifdef HOST
		for (at += 4; n > 1; n--) { at -= 4; SW(at, at - 4 & 0x1fffff); }
		SW(at - 4, 0xffffff);
#else
		void list_clear(u32 at, u32 n); list_clear(at, n);	/* lists.s */
#endif
	} else if (c == 2) {
		if (way == 2) { gpu_list(at); dma[c].address = 0xffffff; }
		else if (control & 1) gpu_words(at, n, 0); else gpu_fetch(at, n);
	} else if (c == 4) { if (control & 1) spu_put(at, n); else spu_get(at, n); }
	else if (c == 3) { busy++; cd_fetch(at, n); busy--; }
	busy++;
	dma_over(c);
}
static void dma_finish(void) { u32 c, d = dma_done; dma_done = 0; for (c = 0; d; c++, d >>= 1) if (d & 1) dma_ready(c); }

/* ---- Timers ------------------------------------------------------------------------------------ */
SHARED u32 pad_control, pad_clock, pad_seen;
/* Pad drivers give up a tenth of a millisecond after they have sent a byte, by this timer.  That is a few looks for the
 * PlayStation and hardly one for us, let alone when the tick comes between: while a controller is selected, the timer
 * therefore goes on by 512 clocks with each look (regs.s, too), whatever the time.  pad_clock = 0 or the bits to shift by */
static void pad_time(void) {
	u32 clock = (pad_control & 2) && !(counter[2].mode & 0x39) ? counter[2].mode & 0x200 ? 5 : 8 : 0;
	if (clock && !pad_clock) pad_seen = machine_fine() - counter[2].from;
	else if (!clock && pad_clock) counter[2].from = machine_fine() - pad_seen;
	pad_clock = clock;
}
static u32 timer_count(u32 i) {
	u32 passed, source = counter[i].mode >> 8 & 3, v;
	if (i == 2 && pad_clock) return (pad_seen += 2) << pad_clock;
	passed = machine_fine() - counter[i].from;
	if (i == 2 && (counter[i].mode & 1) && ((counter[i].mode >> 1 & 3) == 0 || (counter[i].mode >> 1 & 3) == 3)) return 0;
	if (i == 0 && source & 1) v = passed * 256 / 5; else if (i == 1 && source & 1) v = passed * 32 / 271; else if (i == 2 && source & 2) v = passed * 32; else v = passed * 256;
	return v;
}
/* VSync reads the lines' counter in pairs until both are the same, but one reading takes us about a line: so it stands
 * still for 8, whatever it counts to */
static u32 lines_at;
static u32 lines(void) {
	static u32 said; u32 now = machine_fine();
	if (now - lines_at > 8 * 271 / 32) { lines_at = now; said = timer_count(1); if (counter[1].mode & 8 && counter[1].target) said %= counter[1].target; said &= 0xffff; }
	return said;
}
static u32 timer_period(u32 i) { return counter[i].mode & 8 && counter[i].target ? counter[i].target : 0x10000; }
static u32 timer_fine(u32 i, u32 counts) {			/* and how long that many take */
	u32 source = counter[i].mode >> 8 & 3;
	if (i == 0 && source & 1) return counts * 5 / 256; if (i == 1 && source & 1) return counts * 271 / 32; if (i == 2 && source & 2) return counts / 32; return counts / 256;
}
/* A timer may come more often than the clock's interrupt, 200 times a second: then several are due at once.  Crash Bandicoot
 * counts a thousand of them a second and moves everything by that.  A picture that takes seconds would let it jump, so
 * CLOCKS (a build's option) is how many a picture may have: as many as the game itself takes into account */
static u32 timer_owed[3];
#ifdef CLOCKS
extern u32 picture_flips; static u32 clocks_flips, clocks_given;
#endif
static void timers(void) {
	u32 i;
#ifndef HOST
	extern u32 interrupts_wait; if (interrupts_wait) return;	/* main.c; what is due comes later, several at once */
#endif
	for (i = 0; i < 3; i++) if (counter[i].mode & 0x30 && i_mask & IRQ_TIMER0 << i) {
		u32 period = timer_period(i), v = timer_count(i);
		if (v >= period) {
			u32 n = 1, fine = timer_fine(i, period);
			if (v >= period * 2 && fine) n = v / period;
			counter[i].from += n * fine; counter[i].mode |= 0x800;
#ifdef CLOCKS
			if (picture_flips != clocks_flips) { clocks_flips = picture_flips; clocks_given = 0; }
			if (clocks_given >= CLOCKS) { if (now & 63) continue; n = 1; }	/* the picture has had its share */
			else if (n > CLOCKS - clocks_given) n = CLOCKS - clocks_given;
			clocks_given += n;
#endif
			timer_owed[i] += n; if (timer_owed[i] > 256) timer_owed[i] = 256;
			STAT_SET(IRQ_TIMER0 << i);
		}
	}
}
/* So many are due.  Who asks has them; the kernel hands them over */
u32 timer_due(u32 i) { u32 n = timer_owed[i]; timer_owed[i] = 0; return n ? n : 1; }
void timer_again(u32 i, u32 n) { if (n) { timer_owed[i] += n; STAT_SET(IRQ_TIMER0 << i); } }

/* ---- Controllers by the serial port ------------------------------------------------------------ */
static u32 pad_mode, pad_step; SHARED u32 pad_rate, pad_byte, pad_due, pad_state = 5;	/* 2: a byte is there, $200: it has been acknowledged */
/* The controller asks for the next byte a moment after it has had one, and drivers rely on that: they clear the
   interrupt's flag once more after they have sent.  So it comes when the byte has been read, when somebody has looked
   for it a few times, or with the tick.  Coming as soon as they have cleared that flag, Tomb Raider III loads for longer.
   And when a tick has come between the sending and the clearing, the driver would clear the answer itself and wait in vain
   (after a few of those Tomb Raider III takes the controller for pulled out, and pauses): it comes once more then. */
enum { PAD_UNSEEN = 0x100 };
static void pad_acknowledge(void) { pad_due = 0; pad_state |= 0x200; if (pad_control & 0x1000) STAT_SET(IRQ_PAD); }
static void pad_looked(void) { if (pad_due & PAD_UNSEEN) pad_due = 0; else if (pad_due && ++pad_due > 4) pad_acknowledge(); }
static void pad_tick(void) { if (pad_due && !(pad_due & PAD_UNSEEN)) { pad_acknowledge(); if ((pad_control & 0x1000) && !(i_mask & IRQ_PAD)) pad_due = PAD_UNSEEN; } }
static void pad_cleared(void) { if (pad_due & PAD_UNSEEN) pad_due = 1; }
static u32 pad_status(void) { pad_looked(); return pad_state; }
SHARED void pad_send(u32 v) {
	u32 more = 0;
	pad_byte = 0xff;
	if ((pad_control & 2) && !(pad_control & 0x2000) && pads_connected) switch (pad_step) {
	case 0: if (v == 1) more = pad_step = 1; else pad_step = 9; break;
	case 1: if (v == 0x42) { pad_byte = 0x41; more = 1; pad_step = 2; } else pad_step = 9; break;
	case 2: pad_byte = 0x5a; more = 1; pad_step = 3; break;
	case 3: pad_byte = pad_buttons & 255; more = 1; pad_step = 4; break;
	case 4: pad_byte = pad_buttons >> 8 & 255; pad_step = 5; break;
	}
	pad_state |= 2;
	pad_due = more;
}

SHARED void pad_command(u32 v) {
	if (v & 0x10) pad_state &= ~0x200u;
	if (v & 0x40) { pad_step = pad_due = 0; pad_state = 5; v &= ~0x40u; }
	if (!(v & 2) || ((v ^ pad_control) & 0x2002)) pad_step = 0;
	pad_control = v & 0xffef;
	if ((v >> 1 & 1) != (pad_clock != 0)) pad_time();
}

/* ---- The registers ----------------------------------------------------------------------------- */
static u32 cache_control;
static u32 read_register(u32 a, u32 size) {
	if (a >= 0x1f801c00u && a < 0x1f802000u) return size == 4 ? spu_read(a) | spu_read(a + 2) << 16 : spu_read(a);
	if (a >= 0x1f801080u && a < 0x1f8010f0u) {
		u32 c = (a >> 4 & 15) - 8, v = (a & 12) == 0 ? dma[c].address : (a & 12) == 4 ? dma[c].blocks : dma[c].control;
		return v >> (a & 3) * 8;
	}
	if (a >= 0x1f801100u && a < 0x1f801130u) {
		u32 i = a >> 4 & 3, v;
		if ((a & 12) == 0) { if (i == 1) return lines(); v = timer_count(i); return counter[i].mode & 8 && counter[i].target ? v % counter[i].target : v & 0xffff; }
		if ((a & 12) == 4) { v = counter[i].mode | 0x400; counter[i].mode &= ~0x1800u; return v; }
		return counter[i].target;
	}
	switch (a & ~3u) {
	case 0x1f801070: pad_looked(); return i_stat >> (a & 3) * 8;
	case 0x1f801074: return i_mask >> (a & 3) * 8;
	case 0x1f8010f0: return dma_control >> (a & 3) * 8;
	case 0x1f8010f4: return dma_interrupt >> (a & 3) * 8;
	case 0x1f801810: return gpu_read();
	case 0x1f801814: return gpu_status();
	case 0x1f801820: return mdec_get();
	case 0x1f801824: return mdec_status();
	case 0x1f801060: return 0xb88;
	case 0x1f801014: return 0x200931e1;
	case 0x1f801040: if (a & 3) return 0; pad_state &= ~2u; if (pad_due && !(pad_due & PAD_UNSEEN)) pad_acknowledge(); return pad_byte;
	case 0x1f801044: return pad_status();
	case 0x1f801048: return a & 2 ? pad_control : pad_mode;
	case 0x1f80104c: return a & 2 ? pad_rate : 0;
	case 0x1f801800: return cd_read(a, size);
	}
	return 0;
}
static u32 merged(u32 old, u32 a, u32 v, u32 size) {
	u32 shift = (a & 3) * 8, mask = size == 4 ? ~0u : (size == 2 ? 0xffffu : 0xffu) << shift;
	return (old & ~mask) | (v << shift & mask);
}
static void write_register(u32 a, u32 v, u32 size) {
	u32 w = a & ~3u;
	if (a >= 0x1f801c00u && a < 0x1f802000u) { spu_write(a, v & 0xffff); if (size == 4) spu_write(a + 2, v >> 16); return; }
	if (a >= 0x1f801080u && a < 0x1f8010f0u) {
		u32 c = (a >> 4 & 15) - 8;
		if (size < 4) v <<= (a & 3) * 8;
		if ((a & 12) == 0) dma[c].address = v & 0xffffff;
		else if ((a & 12) == 4) dma[c].blocks = v;
		else {
			dma[c].control = c == 6 ? (v & 0x51000000) | 2 : v;
			if ((v >> 24 & 1) && (dma_control >> (c * 4 + 3) & 1) && ((v >> 9 & 3) || (v >> 28 & 1))) dma_run(c);
			else if (c < 2) mdec_stop(c);
		}
		return;
	}
	if (a >= 0x1f801100u && a < 0x1f801130u) {
		u32 i = a >> 4 & 3;
		if (i == 1) lines_at = machine_fine() - 100;
		if ((a & 12) == 0) { counter[i].from = machine_fine() - timer_fine(i, v & 0xffff); if (i == 2) pad_seen = timer_fine(2, v & 0xffff); }
		else if ((a & 12) == 4) { counter[i].mode = v & 0x3ff; counter[i].from = machine_fine(); if (i == 2) { pad_clock = 0; pad_time(); } }
		else counter[i].target = v & 0xffff;
		return;
	}
	switch (w) {
	case 0x1f801070: v = merged(~0u, a, v, size); STAT_KEEP(v); if (!(v & IRQ_PAD)) pad_cleared(); return;
	case 0x1f801074: i_mask = merged(i_mask, a, v, size) & 0x7ff; return;
	case 0x1f8010f0: dma_control = merged(dma_control, a, v, size); return;
	case 0x1f8010f4: {
		u32 flags; v = merged(dma_interrupt & 0xffffff, a, v, size); flags = dma_interrupt & 0x7f000000 & ~v;
		dma_interrupt = (v & 0xff803f) | flags;
		if ((dma_interrupt & 0x8000) || ((dma_interrupt >> 23 & 1) && ((dma_interrupt >> 16) & (dma_interrupt >> 24) & 0x7f))) dma_interrupt |= 1u << 31;
		return; }
	case 0x1f801810: busy--; gpu_word(v); busy++; return;
	case 0x1f801814: gpu_control(v); return;
	case 0x1f801820: mdec_put(v); return;
	case 0x1f801824: mdec_control(v); return;
	case 0x1f801040: if (!(a & 3)) pad_send(v & 0xff); return;
	case 0x1f801048:
		if (!(a & 2)) { pad_mode = v; return; }
		pad_command(v); return;
	case 0x1f80104c: if (a & 2) pad_rate = v; return;
	case 0x1f801800: cd_write(a, v); if (answers) cd_go_on(0); return;	/* programs wait for answers, some of them in interrupts */
	}
}

/* Also for memory: the translator marks instructions that may meet either.  What programs look at all the time comes
 * first, without the care that the rest needs: the drive's registers do not change behind one's back (cd_go_on waits
 * for the program to clear cd_flag), and the others are only read. */
#ifdef HOST
#define TO_DELIVER 1
extern u32 in_interrupt;
#define LOOKED ((void)0)
#else
extern u32 in_interrupt;
#define LOOKED (looked |= !in_interrupt)
#define TO_DELIVER ((i_stat & i_mask) && !in_interrupt)		/* most of what deliver_interrupts looks at */
#endif
#ifdef TEST_IO
u32 io_seen[256];
#define SEEN(n) (io_seen[p >> 2 & 255] += (n))
#define SEEN_AT(a) (io_seen[(a) >> 2 & 255]++)
#else
#define SEEN(n) ((void)0)
#define SEEN_AT(a) ((void)0)
#endif
static u32 other_read(u32 a, u32 size) {
	u32 v, p = a & 0x1fffffff;
	if (p < 0x1f801000u || a >= 0xfffe0000u) {
		if (a >= 0xfffe0000u) return cache_control;
		if (p >= 0x1f000000u && p < 0x1f800000u) return size == 4 ? ~0u : size == 2 ? 0xffff : 0xff;
		return size == 4 ? LW(a) : size == 2 ? LHU(a) : LBU(a);
	}
	busy++;
	if (dma_done) dma_finish();
	v = read_register(p, size);
	busy--;
	if (missed && !busy) { missed = 0; hardware_tick(machine_time()); }
	deliver_interrupts();
	return size == 4 ? v : size == 2 ? v & 0xffff : v & 0xff;
}
static __attribute__((noinline)) u32 usual_read(u32 a, u32 size);
u32 io_read(u32 a, u32 size) {				/* drivers wait for the interrupts' flags */
	LOOKED;
	if ((a & 0x1fffffff) == 0x1f801070 && !(dma_done | pad_due | missed)) { u32 v = i_stat; SEEN_AT(a); if (!(v & i_mask) || in_interrupt) return v; }
	return usual_read(a, size);
}
#ifndef HOST
/* What regs.s leaves over: a tick has come while somebody was in here, or an interrupt is due */
void io_after(void) { if (missed && !busy) { missed = 0; hardware_tick(machine_time()); } deliver_interrupts(); }
#endif
static u32 usual_read(u32 a, u32 size) {
	u32 v, p = a & 0x1fffffff;
	if (p < 0x1f801000u) { if (p < 0x1f000000u || p >= 0x1f800000u) return size == 4 ? LW(a) : size == 2 ? LHU(a) : LBU(a); }
	else if (!dma_done) {
		if (p >= 0x1f801800u && p < 0x1f801804u) v = cd_read(p, size);
		else if (p == 0x1f801814) v = gpu_status();
		else if (p == 0x1f801070) { pad_looked(); v = i_stat; }
		else if (p == 0x1f801074) v = i_mask;
		else if (p == 0x1f801044) v = pad_status();
		else if (p == 0x1f801110) v = lines();
		else if (p == 0x1f801120 && !(counter[2].mode & 8)) v = timer_count(2) & 0xffff;
		else if (p == 0x1f80104a) v = pad_control;
		else goto other;
		SEEN(1);
		if (missed && !busy && (p < 0x1f801800u || p > 0x1f801803u)) {	/* the drive's stay as they are, but all else goes on while somebody waits */
		 missed = 0; hardware_tick(machine_time()); }
		if (TO_DELIVER) deliver_interrupts();
		return v;
	}
other:	SEEN(1);
	return other_read(a, size);
}
void io_write(u32 a, u32 v, u32 size) {
	u32 p = a & 0x1fffffff;
	if (p < 0x1f801000u || a >= 0xfffe0000u) {
		if (a >= 0xfffe0000u) cache_control = v;
		else if (p >= 0x1f000000u && p < 0x1f800000u) return;
		else if (size == 4) SW(a, v); else if (size == 2) SH(a, v); else SB(a, v);
		return;
	}
	SEEN(0x10000);
	if (!dma_done) {
		if (p == 0x1f801800) { cd_index = v & 3; return; }
		if (p == 0x1f801074) { i_mask = v & 0x7ff; return; }
		if (p == 0x1f801070 && size > 1) { STAT_KEEP(v); if (pad_due && !(v & IRQ_PAD)) pad_cleared(); if (missed && !busy) { missed = 0; hardware_tick(machine_time()); deliver_interrupts(); } return; }
		if (p == 0x1f801048) { pad_mode = v; return; }
		if (p == 0x1f80104e) { pad_rate = v; return; }
	}
	if (dma_done) { busy++; dma_finish(); busy--; deliver_interrupts(); }
	busy++;
	write_register(p, v, size);
	busy--;
	if (missed && !busy) { missed = 0; hardware_tick(machine_time()); deliver_interrupts(); }
}

void hardware_start(void) {
	u32 i;
	dma_control = 0x07654321; dma_interrupt = dma_done = 0;
	for (i = 0; i < 3; i++) counter[i].mode = counter[i].target = counter[i].from = 0;
	cd_enabled = 0x1f; cd_flag = 0; cd_streaming = 0; answers = cd_first = cd_reading = cd_playing = cd_from = cd_to = cd_parameters = cd_results = 0;
	busy = missed = 0; now = machine_time(); mdec_start();
	pad_control = pad_clock = pad_due = pad_step = 0; pad_state = 5;
}
/* The clock's turn.  Interrupts are the caller's business */
void hardware_tick(u32 time) {
	if (busy) { missed = 1; return; }
	busy++;
#ifdef TEST_LATE						/* so many ticks go by after each command to read, before the program goes on */
	if (cd_first == 1) { u32 t = machine_time(); while (machine_time() - t < TEST_LATE) ; cd_first = 2; }
#endif
	now = time;
	if (dma_done) dma_finish();
	timers();
	pad_tick();
	cd_go_on(1);
	busy--;
}
u32 hardware_busy(void) { return busy; }			/* the program is in here: its interrupts wait until it has left */
void hardware_vblank(void) { STAT_SET(IRQ_VBLANK); gpu_vblank(); kernel_vblank(); }
#ifdef TEST
void test_say(const char *what, u32 v);
void hardware_say(void) {
#ifdef TEST_IO
	{ u32 i; for (i = 0; i < 256; i++) if (io_seen[i]) test_say("register", i << 2), test_say("  writes, reads", io_seen[i]); }
#endif
	test_say("busy", busy); test_say("missed", missed); test_say("now", now); test_say("i_stat", i_stat); test_say("i_mask", i_mask); test_say("dma_done", dma_done); test_say("dma_interrupt", dma_interrupt);
	test_say("answers", answers); test_say("cd_index", cd_index); test_say("cd_enabled", cd_enabled); test_say("cd_flag", cd_flag); test_say("cd_mode", cd_mode); test_say("cd_parameters", cd_parameters);
	test_say("cd_results", cd_results); test_say("cd_taken", cd_taken); test_say("cd_target", cd_target); test_say("cd_at", cd_at); test_say("cd_reading", cd_reading); test_say("cd_playing", cd_playing); test_say("cd_next", cd_next);
	test_say("cd_from", cd_from); test_say("cd_to", cd_to); test_say("last command", cd_last); test_say("sectors", cd_count[0]); test_say("not taken", cd_count[1]); test_say("reads", cd_count[2]); test_say("commands", cd_count[3]); test_say("read on", cd_count[4]);
}
#endif
