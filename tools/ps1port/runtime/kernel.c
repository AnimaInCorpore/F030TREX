/* The BIOS as far as the programs use it: interrupts, events, controllers, strings and its heap.
 * What a program finds in the lowest 64 KB of the original's memory it has no way to see here. */
#include "system.h"

volatile u32 i_stat, i_mask, status_register;
static u32 epc_, cause_;
u32 in_interrupt;
static u32 clear_counter[4], clear_pad, own_exit, own_stack;	/* of its interrupts, in the program's memory: DMA may go there */
static u32 chain[4];
static struct Event { u32 class, status, spec, mode, call; } event[32];
static struct Late { u32 class, spec; } late[8]; static u32 late_n;
static u32 pad_at[2], pad_size[2], pads_started, old_pads, old_pads_at, random_seed;
static u32 heap, heap_end;
/* Programs look up functions of the BIOS in its tables and change them.  Here they get tables whose entries all
   point behind them, where this does no harm. */
#ifdef HOST
#define PATCHED 0x80008000u
#define THREADS 0x8000a000u
#else
u32 patched[0x800]; static u32 thread_blocks[4 * 48 + 32];
#define PATCHED ((u32)patched)
#define THREADS ((u32)thread_blocks)
#endif
/* Threads: four blocks as the BIOS has them (192 bytes: +0 whether it is used, +0x88 where it goes on, +0x94 the status register), behind
 * them that of the process, whose first word says which block runs, and what a program finds from 0x100 to 0x140: pointers to all this */
#define BLOCK(n) (THREADS + 192 * (n))
#define PROCESS BLOCK(4)
#define POINTERS (PROCESS + 16)
static u32 thread_now; static void *thread_stack[4]; u32 threads_changed;
/* and from 0xdf80 on the code for the pads that Sony's libraries put there, which begins where 0x13c says (translate.py) */
u32 machine_low(u32 a) { return a < 0x8000 ? POINTERS + (a & 0x3c) : PATCHED + 0x1000 + (a & 0x7c); }

void kernel_start(void) {
	u32 i;
	status_register = 0x40000401u; i_stat = i_mask = 0; in_interrupt = 0; own_exit = own_stack = 0; late_n = 0; pads_started = old_pads = 0;
	for (i = 0; i < 4; i++) chain[i] = 0, clear_counter[i] = 1;
	for (i = 0; i < 32; i++) event[i].status = 0;
	clear_pad = 1; heap = heap_end = 0; random_seed = 0;
	for (i = 0; i < 4 * 192 + 128; i += 4) SW(THREADS + i, 0);
	for (i = 0; i < 4; i++) SW(BLOCK(i), i ? 0x1000 : 0x4000), SW(BLOCK(i) + 0x94, 0x40000404u);
	thread_now = 0; SW(PROCESS, BLOCK(0)); SW(machine_low(0x108), PROCESS); SW(machine_low(0x10c), 4); SW(machine_low(0x110), BLOCK(0)); SW(machine_low(0x114), 4 * 192); SW(machine_low(0x13c), machine_low(0xdf80));
	/* the pointers through which programs find these tables are not kept: what they patch is not here */
}

/* ---- Events ------------------------------------------------------------------------------------ */
static u32 deliver_event(u32 class, u32 spec) {
	u32 i, called = 0;
	for (i = 0; i < 32; i++) if (event[i].status == 0x2000 && event[i].class == class && event[i].spec == spec) {
		if (event[i].mode == 0x1000) { if (event[i].call) machine_through(event[i].call, 0, 0, 0, 0), called = 1; }
		else event[i].status = 0x4000;
	}
	return called;
}
static void later(u32 class, u32 spec) { if (late_n < 8) { late[late_n].class = class; late[late_n].spec = spec; late_n++; } }
void kernel_vblank(void) {
	u32 i, n = late_n;
	late_n = 0;
	for (i = 0; i < n; i++) deliver_event(late[i].class, late[i].spec);
}

/* ---- Interrupts -------------------------------------------------------------------------------- */
enum { LONG = 5292 };						/* 40 ms, in machine_fine's 1/132300 s */
static void read_pads(void) {
	u32 b = pads_connected ? pad_buttons & 0xffff : 0xffff;
	if (pads_started) {
		if (pad_at[0]) { SB(pad_at[0], pads_connected ? 0 : 0xff); if (pads_connected) { SB(pad_at[0] + 1, 0x41); SB(pad_at[0] + 2, b); SB(pad_at[0] + 3, b >> 8); } }
		if (pad_at[1]) SB(pad_at[1], 0xff);
	}
	if (old_pads && old_pads_at) SW(old_pads_at, 0xffff0000u | (b >> 8 & 0xff) | (b << 8 & 0xff00));
}
/* The BIOS's own part of an interrupt, then what the program has hung into its chains, then the program's exit */
static void exception(void) {
	u32 p, i, was = status_register, wanted = i_stat & i_mask, again[3] = {0, 0, 0};
	COUNT(6, 1);
	status_register = (was & ~0x3fu) | (was << 2 & 0x3f);
	for (p = 0; p < 4; p++) {
		u32 e = chain[p];
		while (e) {
			u32 next = LW(e), act = LW(e + 4), look = LW(e + 8), found = 0;
			if (look) found = FIRST(machine_through(look, 0, 0, 0, 0));
			if (found && act) machine_through(act, found, 0, 0, 0);
			e = next;
		}
		if (p == 1) {
			if (wanted & IRQ_VBLANK) { read_pads(); deliver_event(0xf2000003u, 2); if (clear_counter[3]) STAT_KEEP(~IRQ_VBLANK); }
			for (i = 0; i < 3; i++) if (wanted & IRQ_TIMER0 << i) {
				/* several at once, if it is by an event.  But Tekken 3 draws its pictures in one: a timer does not wait for that long */
				u32 n = timer_due(i), t = machine_fine(), called = deliver_event(0xf2000000u + i, 2);
				if (called && machine_fine() - t > LONG) { timer_due(i); n = 1; }
				while (--n && called) deliver_event(0xf2000000u + i, 2);
				if (clear_counter[i]) STAT_KEEP(~(IRQ_TIMER0 << i));
				again[i] = n;
			}
			if ((wanted & IRQ_VBLANK) && (pads_started || old_pads) && clear_pad) STAT_KEEP(~IRQ_VBLANK);
		}
	}
	if (own_exit) interrupt_handler();
	for (i = 0; i < 3; i++) timer_again(i, again[i]);
	status_register = was;
}
void deliver_interrupts(void) {
	u32 keep[32], i, guard = 0, stack = sp;
	if (in_interrupt || (status_register & 0x401) != 0x401 || !(i_stat & i_mask)) return;
	in_interrupt = 1;
	for (i = 0; kept_registers[i]; i++) keep[i] = *kept_registers[i];
	if (own_stack) sp = own_stack;
	while ((i_stat & i_mask) && guard++ < 16) exception();
	for (i = 0; kept_registers[i]; i++) *kept_registers[i] = keep[i];
	sp = stack; in_interrupt = 0;
}

/* ---- Threads ------------------------------------------------------------------------------------ */
void *thread_new(u32 n, u32 stack); void thread_switch(void **leaves, void *to);	/* port.s and port_host.cpp: a stack of the machine for each */
void thread_begin(void) { sp = LW(BLOCK(thread_now) + 8 + 4 * 29); deliver_interrupts(); machine_through(LW(BLOCK(thread_now) + 0x88), 0, 0, 0, 0); SAY("a thread has ended", thread_now, 0); machine_exit(); }
static u32 thread_open(u32 at, u32 stack) {
	u32 n;
	for (n = 1; n < 4; n++) if (LW(BLOCK(n)) != 0x4000) {
		SW(BLOCK(n), 0x4000); SW(BLOCK(n) + 0x88, at); SW(BLOCK(n) + 8 + 4 * 29, stack); thread_stack[n] = thread_new(n, stack);
		return 0xff000000u | n;
	}
	return ~0u;
}
static u32 thread_change(u32 n) {
	u32 stack = sp, was = thread_now;
	if (n == was || LW(BLOCK(n)) != 0x4000) return n == was;
	SW(BLOCK(was) + 0x94, (status_register & ~0x3fu) | (status_register << 2 & 0x3f));
	thread_now = n; SW(PROCESS, BLOCK(n)); n = LW(BLOCK(n) + 0x94); status_register = (n & ~0xfu) | (n >> 2 & 0xf);
	threads_changed++; thread_switch(&thread_stack[was], thread_stack[thread_now]);
	sp = stack; deliver_interrupts();
	return 1;
}

u32 machine_cop0(u32 n) { return n == 12 ? status_register : n == 13 ? cause_ | (i_stat & i_mask ? 0x400 : 0) : n == 14 ? epc_ : n == 15 ? 2 : 0; }
void machine_cop0_set(u32 n, u32 v) { if (n == 12) { status_register = v; deliver_interrupts(); } else if (n == 13) cause_ = v & 0x300; }
u32 machine_syscall(u32 a0, u32 a1, u32 a2, u32 a3) {
	u32 was = (status_register & 0x401) == 0x401;
	if (a0 == 1) { status_register &= ~0x401u; return was; }
	if (a0 == 2) { status_register |= 0x401; deliver_interrupts(); return 0; }
	return 0;
}
void machine_break(u32 code) { SAY("break", code, 0); machine_exit(); }

/* ---- Memory and strings ------------------------------------------------------------------------ */
static void copy(u32 to, u32 from, u32 n) {
	if (!((to | from) & 3)) for (; n >= 4; n -= 4, to += 4, from += 4) SW(to, LW(from));
	for (; n; n--, to++, from++) SB(to, LBU(from));
}
static void move_back(u32 to, u32 from, u32 n) { while (n--) SB(to + n, LBU(from + n)); }
static void fill(u32 to, u32 v, u32 n) {
	v &= 0xff;
	for (; n && (to & 3); n--, to++) SB(to, v);
	for (; n >= 4; n -= 4, to += 4) SW(to, v * 0x01010101u);
	for (; n; n--, to++) SB(to, v);
}
static u32 length(u32 s) { u32 n = 0; if (s) while (LBU(s + n)) n++; return n; }
static u32 compare(u32 a, u32 b, u32 n, u32 text) {
	if (!a || !b) return a == b ? 0 : a ? 1 : ~0u;
	for (; n; n--, a++, b++) { u32 x = LBU(a), y = LBU(b); if (x != y) return x - y; if (text && !x) break; }
	return 0;
}

/* The heap: each block has its size in front, bit 0 = in use */
static u32 allocate(u32 n) {
	u32 b = heap;
	n = (n + 7 & ~3u);
	while (b && b < heap_end) {
		u32 size = LW(b);
		if (!(size & 1)) {
			while (b + size < heap_end && !(LW(b + size) & 1)) size += LW(b + size);
			if (size >= n) {
				if (size - n >= 8) { SW(b + n, size - n); size = n; }
				SW(b, size | 1);
				return b + 4;
			}
			SW(b, size);
		}
		b += size & ~1u;
	}
	SAY("no memory", n, 0);
	return 0;
}
static void release(u32 at) { if (at) SW(at - 4, LW(at - 4) & ~1u); }

/* ---- The functions ----------------------------------------------------------------------------- */
static u32 table_a(u32 n, u32 a0, u32 a1, u32 a2, u32 a3) {
	u32 x, y;
	switch (n) {
	case 0x0e: case 0x0f: return (s32)a0 < 0 ? 0 - a0 : a0;
	case 0x10: case 0x11: for (x = 0, y = 0; LBU(a0) == ' '; a0++); if (LBU(a0) == '-') y = 1, a0++; while (LBU(a0) - '0' < 10) x = x * 10 + LBU(a0++) - '0'; return y ? 0 - x : x;
	case 0x13: SW(a0 + 4, sp); return 0;				/* setjmp: who comes back is called as interrupt_handler */
	case 0x15: copy(a0 + length(a0), a1, length(a1) + 1); return a0;
	case 0x17: return compare(a0, a1, ~0u, 1);
	case 0x18: return compare(a0, a1, a2, 1);
	case 0x19: copy(a0, a1, length(a1) + 1); return a0;
	case 0x1a: for (x = 0; x < a2; x++) { y = LBU(a1 + x); SB(a0 + x, y); if (!y) break; } for (; x < a2; x++) SB(a0 + x, 0); return a0;
	case 0x1b: return length(a0);
	case 0x1c: case 0x1e: for (;; a0++) { x = LBU(a0); if (x == (a1 & 0xff)) return a0; if (!x) return 0; }
	case 0x1d: case 0x1f: for (y = 0;; a0++) { x = LBU(a0); if (x == (a1 & 0xff)) y = a0; if (!x) return y; }
	case 0x24: x = length(a1); for (; LBU(a0); a0++) if (!compare(a0, a1, x, 1)) return a0; return 0;
	case 0x25: return a0 - 'a' < 26 ? a0 - 32 : a0;
	case 0x26: return a0 - 'A' < 26 ? a0 + 32 : a0;
	case 0x27: copy(a1, a0, a2); return a0;
	case 0x28: fill(a0, 0, a1); return a0;
	case 0x29: case 0x2d: return compare(a0, a1, a2, 0);
	case 0x2a: if ((s32)a2 > 0) copy(a0, a1, a2); return a0;
	case 0x2b: if ((s32)a2 > 0) fill(a0, a1, a2); return a0;
	case 0x2c: if ((s32)a2 > 0) { if (a0 - a1 < a2) move_back(a0, a1, a2); else copy(a0, a1, a2); } return a0;
	case 0x2e: for (; (s32)a2 > 0; a2--, a0++) if (LBU(a0) == (a1 & 0xff)) return a0; return 0;
	case 0x2f: random_seed = random_seed * 0x41c64e6du + 0x3039;
#ifdef HOST
		SW(0x80009010u, random_seed);			// where the BIOS has it: to compare it with the original's
#endif
		return random_seed >> 16 & 0x7fff;
	case 0x30: random_seed = a0; return 0;
	case 0x33: return allocate(a0);
	case 0x34: release(a0); return 0;
	case 0x37: x = allocate(a0 * a1); if (x) fill(x, 0, a0 * a1); return x;
	case 0x38: if (!a0) return allocate(a1); if (!a1) { release(a0); return 0; } x = allocate(a1); if (x) { y = (LW(a0 - 4) & ~1u) - 4; copy(x, a0, y < a1 ? y : a1); release(a0); } return x;
	case 0x39: heap = a0; heap_end = a0 + (a1 & ~3u); SW(heap, a1 & ~3u); return 0;
	case 0x3c: return a0;
	case 0x3f: TEXT(a0, length(a0)); return 0;			/* printf */
	case 0x43: return program_exec(a0, a1, a2);
	case 0x44: return 0;						/* there are no new instructions to be seen */
	case 0x49: gpu_word(a0); return 0;
	case 0x70: case 0x72: case 0x9f: case 0xad: return 0;
	case 0xa0: machine_exit(); return 0;
	case 0xab: case 0xac: later(0xf4000001u, 0x100); return 1;		/* no memory card */
	}
	SAY("BIOS A", n, a0);
	return 0;
}
static u32 table_b(u32 n, u32 a0, u32 a1, u32 a2, u32 a3) {
	u32 i;
	switch (n) {
	case 0x07: deliver_event(a0, a1); return 0;
	case 0x08: for (i = 0; i < 32; i++) if (!event[i].status) { event[i].class = a0; event[i].spec = a1; event[i].mode = a2; event[i].call = a3; event[i].status = 0x1000; return 0xf1000000u | i; } return ~0u;
	case 0x09: event[a0 & 31].status = 0; return 1;
	case 0x0a: {
		struct Event *e = event + (a0 & 31);
		if (e->status == 0x4000) { e->status = 0x2000; return 1; }
		if (e->status != 0x2000) return 0;
		while (*(volatile u32*)&e->status == 0x2000) PASS(16);
		e->status = 0x2000; return 1; }
	case 0x0b: if (event[a0 & 31].status == 0x4000) { event[a0 & 31].status = 0x2000; return 1; } return 0;
	case 0x0c: if (event[a0 & 31].status) event[a0 & 31].status = 0x2000; return 1;
	case 0x0d: if (event[a0 & 31].status) event[a0 & 31].status = 0x1000; return 1;
	case 0x0e: return thread_open(a0, a1);
	case 0x0f: if (a0 & 3) SW(BLOCK(a0 & 3), 0x1000); return 1;
	case 0x10: return thread_change(a0 & 3);
	case 0x12: pad_at[0] = a0; pad_size[0] = a1; pad_at[1] = a2; pad_size[1] = a3; if (a0) fill(a0, 0, a1); if (a2) fill(a2, 0, a3); if (a0) SB(a0, 0xff); if (a2) SB(a2, 0xff); return 1;
	case 0x13: pads_started = 1; i_mask |= IRQ_VBLANK; status_register |= 0x401; clear_pad = 1; return 1;
	case 0x14: pads_started = old_pads = 0; return 1;
	case 0x15: old_pads = 1; old_pads_at = a1; if (a1) SW(a1, ~0u); i_mask |= IRQ_VBLANK; status_register |= 0x401; return 2;
	case 0x16: read_pads(); return old_pads_at ? LW(old_pads_at) : ~0u;
	case 0x17: return 0;						/* back from an interrupt: exception() sees to that */
	case 0x18: own_exit = 0; return 0;
	case 0x19: own_exit = 1; i = LW(a0 + 4); if (i - 0x80010000u < 0x1f0000 && !(i & 3)) own_stack = i; return 0;
	case 0x20: for (i = 0; i < 32; i++) if (event[i].status == 0x4000 && event[i].class == a0 && event[i].spec == a1) event[i].status = 0x2000; return 0;
	case 0x35: if (a0 == 1) { TEXT(a1, a2); return a2; }
		SAY("file", n, a0); return ~0u;
	case 0x32: case 0x34: case 0x36: case 0x37: SAY("file", n, a0); return ~0u;
	case 0x38: machine_exit(); return 0;
	case 0x3d: case 0x3f: return 0;
	case 0x40: case 0x41: case 0x42: case 0x43: return 0;
	case 0x47: case 0x48: case 0x4a: case 0x4b: return 1;
	case 0x4e: case 0x4f: later(0xf0000011u, 0x100); return 1;
	case 0x50: return 0;
	case 0x56: case 0x57:
		for (i = 0; i < 96; i++) SW(PATCHED + 4 * i, PATCHED + 0x200);
		SW(PATCHED + 0x270, PATCHED + 0x1080 >> 16); SW(PATCHED + 0x274, PATCHED + 0x1080 & 0xffff);	/* two instructions of the exception's handler, whose constants are the address of the next place that is changed */
		return PATCHED;
	case 0x5b: i = clear_pad; clear_pad = a0; return i;
	}
	SAY("BIOS B", n, a0);
	return 0;
}
static u32 table_c(u32 n, u32 a0, u32 a1) {
	u32 i;
	switch (n) {
	case 0x02: SW(a1, chain[a0 & 3]); chain[a0 & 3] = a1; return 0;
	case 0x03: if (chain[a0 & 3] == a1) chain[a0 & 3] = LW(a1); else for (i = chain[a0 & 3]; i; i = LW(i)) if (LW(i) == a1) { SW(i, LW(a1)); return a1; } return a1;
	case 0x0a: i = clear_counter[a0 & 3]; clear_counter[a0 & 3] = a1; return i;
	}
	SAY("BIOS C", n, a0);
	return 0;
}
u64 machine_bios(u32 table, u32 number, u32 a0, u32 a1, u32 a2, u32 a3) {
	u32 v = table == 0xa0 ? table_a(number, a0, a1, a2, a3) : table == 0xb0 ? table_b(number, a0, a1, a2, a3) : table_c(number, a0, a1);
	return PAIR(v, 0);
}
