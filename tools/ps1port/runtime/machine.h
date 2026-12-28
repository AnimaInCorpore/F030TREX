/* What the C made by translate.py expects of its surroundings (docs/ps1port.md).
 *
 * The program's memory keeps its addresses.  On the Falcon 0x80010000 is the ST-RAM at 0x10000, as the
 * upper eight address lines go nowhere, and every 32 bits lie in the 68030's order.  So a word is read
 * as it is, while a half word is found at its address ^ 2 and a byte at ^ 3.  With HOST the same C runs
 * on a PC against the reference machine (host.cpp).
 */
#ifndef MACHINE_H
#define MACHINE_H
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef unsigned long long u64;
typedef signed char s8; typedef short s16; typedef int s32; typedef long long s64;
#ifdef __cplusplus
extern "C" {
#endif

typedef u64 (*Shape)(u32, u32, u32, u32);		/* of all that is called through pointers */
struct Known { u32 at; Shape call; };
extern const struct Known known[];
extern const struct Wide { u32 at; void (*call)(void); u32 both; } wide_calls[];	/* of code that is called with all registers as they are; both: and in the usual way, too */
void machine_wide(u32 at);
extern const u32 known_functions, known_at_start;	/* the first are there for good; the others may come and go, and find out themselves what is there */

/* The compiler for the 68030 returns the upper half of 64 bits in D0 */
#ifdef HOST
#define PAIR(a, b) ((u64)(b) << 32 | (a))
#define FIRST(x) ((u32)(x))
#define SECOND(x) ((u32)((x) >> 32))
#else
#define PAIR(a, b) ((u64)(a) << 32 | (b))
#define FIRST(x) ((u32)((x) >> 32))
#define SECOND(x) ((u32)(x))
#endif

/* Both quotient and remainder; what the original leaves for a divisor of 0 */
#define DIV(a, b, q, r) do { s32 n_ = (s32)(a), d_ = (s32)(b); if (d_ == 0) { r = (u32)n_; q = n_ < 0 ? 1u : ~0u; } \
	else if (d_ == -1) { q = -(u32)n_; r = 0; } else { q = (u32)(n_ / d_); r = (u32)(n_ % d_); } } while (0)
#define DIVU(a, b, q, r) do { u32 n_ = (a), d_ = (b); if (d_ == 0) { r = n_; q = ~0u; } else { q = n_ / d_; r = n_ % d_; } } while (0)

u64 machine_bios(u32 table, u32 number, u32 a0, u32 a1, u32 a2, u32 a3);
u64 machine_through(u32 at, u32 a0, u32 a1, u32 a2, u32 a3);
u64 machine_lost(u32 at);			/* none of the code that the translator has seen there */
void machine_exit(void);			/* the program has ended */
u32 machine_low(u32 a);				/* where the words are that the BIOS keeps from 0x100 to 0x140 */
u32 machine_syscall(u32 a0, u32 a1, u32 a2, u32 a3);
void machine_break(u32 code);
u32 machine_cop0(u32 number);
void machine_cop0_set(u32 number, u32 value);
#define BIOS machine_bios
#define SYSCALL machine_syscall
#define BREAK machine_break
#define COP0_GET machine_cop0
#define COP0_SET machine_cop0_set
#define ELSEWHERE machine_through

#if defined TEST && !defined HOST
extern u32 test_count[8];				/* since the last picture (test.c) */
#define COUNT(i, n) (test_count[i] += (n))
#else
#define COUNT(i, n) ((void)0)
#endif

/* translate.py --skip: a function that is called once per step, and those that do nothing but draw (gpu.c) */
extern u32 steps_each, step_skips, step_draws, step_skipped, step_late; extern const u32 program_marked; void program_step(void);
#define STEP program_step
#ifdef HOST
int host_draws(void);
#define DRAWS if (host_draws())
#else
#define DRAWS step_draws = 1; if (step_skips)
#endif
#define HELPS if (step_skips)			/* its step is complete without it */
#define LATE if (step_skipped) step_late = 0; else step_late = 1; if (step_skipped)	/* called after the step, but its list belongs to the picture before */

#ifdef HOST
#include "host.h"
#else
#include "falcon.h"
#endif

#ifdef __cplusplus
}
#endif
#endif
