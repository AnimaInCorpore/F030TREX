/* The Falcon's side of machine.h: the program's memory is the machine's own */
register u32 sp asm("a5");				/* the program's stack; compile everything with -ffixed-a5 */
#define LW(a) (*(u32*)(a))
#define SW(a, v) (*(u32*)(a) = (v))
#define LH_AT0(a) ((u32)(s32)*(s16*)((a) + 2))
#define LH_AT2(a) ((u32)(s32)*(s16*)((a) - 2))
#define LHU_AT0(a) ((u32)*(u16*)((a) + 2))
#define LHU_AT2(a) ((u32)*(u16*)((a) - 2))
#define SH_AT0(a, v) (*(u16*)((a) + 2) = (u16)(v))
#define SH_AT2(a, v) (*(u16*)((a) - 2) = (u16)(v))
#define LB_AT0(a) ((u32)(s32)*(s8*)((a) + 3))
#define LB_AT1(a) ((u32)(s32)*(s8*)((a) + 1))
#define LB_AT2(a) ((u32)(s32)*(s8*)((a) - 1))
#define LB_AT3(a) ((u32)(s32)*(s8*)((a) - 3))
#define LBU_AT0(a) ((u32)*(u8*)((a) + 3))
#define LBU_AT1(a) ((u32)*(u8*)((a) + 1))
#define LBU_AT2(a) ((u32)*(u8*)((a) - 1))
#define LBU_AT3(a) ((u32)*(u8*)((a) - 3))
#define SB_AT0(a, v) (*(u8*)((a) + 3) = (u8)(v))
#define SB_AT1(a, v) (*(u8*)((a) + 1) = (u8)(v))
#define SB_AT2(a, v) (*(u8*)((a) - 1) = (u8)(v))
#define SB_AT3(a, v) (*(u8*)((a) - 3) = (u8)(v))
#define LH(a) ((u32)(s32)*(s16*)((a) ^ 2))
#define LHU(a) ((u32)*(u16*)((a) ^ 2))
#define SH(a, v) (*(u16*)((a) ^ 2) = (u16)(v))
#define LB(a) ((u32)(s32)*(s8*)((a) ^ 3))
#define LBU(a) ((u32)*(u8*)((a) ^ 3))
#define SB(a, v) (*(u8*)((a) ^ 3) = (u8)(v))

/* What may be the hardware (hardware.c), or memory after all */
u32 io_read(u32 a, u32 size); void io_write(u32 a, u32 v, u32 size);
#ifdef TEST_IO
#define LW_IO(a) io_read(a, 4)
#define LHU_IO(a) io_read(a, 2)
#define LBU_IO(a) io_read(a, 1)
#define SW_IO(a, v) io_write(a, v, 4)
#define SH_IO(a, v) io_write(a, v, 2)
#define SB_IO(a, v) io_write(a, v, 1)
#else
static inline u32 reg_look(u32 a, u32 size) {		/* regs.s: the frequent ones, and the rest through io_read */
	register u32 a_ asm("a0") = a, s_ asm("d1") = size, v asm("d0");
	asm volatile ("jsr reg_look" : "=d" (v), "+a" (a_), "+d" (s_) : : "a1", "memory", "cc");
	return v;
}
static inline u32 reg_byte(u32 a) { register u32 a_ asm("a0") = a, v asm("d0"); asm volatile ("jsr reg_byte" : "=d" (v), "+a" (a_) : : "d1", "a1", "memory", "cc"); return v; }
#define REG_PUT(name) static inline void name(u32 a, u32 x) { register u32 a_ asm("a0") = a, v asm("d0") = x; asm volatile ("jsr " #name : "+a" (a_), "+d" (v) : : "d1", "a1", "memory", "cc"); }
REG_PUT(reg_put4) REG_PUT(reg_put2) REG_PUT(reg_put1)
#define LW_IO(a) reg_look(a, 4)
#define LHU_IO(a) reg_look(a, 2)
#define LBU_IO reg_byte
#define SW_IO reg_put4
#define SH_IO reg_put2
#define SB_IO reg_put1
#endif
#define LH_IO(a) ((u32)(s32)(s16)LHU_IO(a))
#define LB_IO(a) ((u32)(s32)(s8)LBU_IO(a))

/* Words that lie anywhere */
u32 load_any(u32 a); void store_any(u32 a, u32 v);
u32 load_left(u32 a, u32 t); u32 load_right(u32 a, u32 t); void store_left(u32 a, u32 t); void store_right(u32 a, u32 t);
#define LW_ANY load_any
#define SW_ANY store_any
#define LWL load_left
#define LWR load_right
#define SWL store_left
#define SWR store_right

#include "gte.h"
#define GTE gte_do
#define GTE_GET gte_get
#define GTE_SET gte_set
#define GTE_CONTROL(n) gte_control[n]
#define GTE_SET_CONTROL gte_set_control

/* Calls through pointers: the first word of each function holds its counterpart (port.c), which begins on an even
   address below 16 MB, while no instruction of the original does */
#define THROUGH machine_through
#if defined TEST_ENTER && TEST_ENTER == 3		/* every one with its stack pointer, and that after each call, until something unknown is called */
void test_entered(u32 at);				/* a call, as a long program has no room for more */
#define ENTERED(at) test_entered(at)
#define ENTER(at, a0, a1, a2, a3) ENTERED(at)
#define PASS(n) ENTERED(1)
#elif defined TEST_ENTER				/* the last functions, for tools/ps1port/falcon_test.py */
extern u32 entered[4096][2], entered_n, in_interrupt;
#define ENTER(at, a0, a1, a2, a3) do { if ((TEST_ENTER > 1 || !in_interrupt) && entered[entered_n - 1 & 4095][0] != (at) && entered[entered_n - 2 & 4095][0] != (at) && entered[entered_n - 3 & 4095][0] != (at)) { u32 *e_ = entered[entered_n++ & 4095]; e_[0] = (at); e_[1] = (a0); } } while (0)
#else
#define ENTER(at, a, b, c, d)
#endif
#ifndef PASS
#define PASS(n)
#endif
extern u32 program_waits, in_interrupt;
#define WAITS() do { if (!in_interrupt) program_waits = 1; } while (0)	/* the program itself does nothing else than to wait for an interrupt */
#define LOOP(n) asm volatile("" : : : "memory")		/* what an interrupt may have changed is read again */
