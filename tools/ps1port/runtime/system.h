/* What the parts of the runtime know of each other (docs/ps1port.md) */
#ifndef SYSTEM_H
#define SYSTEM_H
#include "machine.h"
#ifdef __cplusplus
extern "C" {
#endif
#ifdef HOST
void host_say(const char *what, u32 a, u32 b);		/* something the runtime does not know */
void host_drive(u32 now, u32 c, u32 first, u32 sector);
#define SAY host_say
void host_text(u32 at, u32 n);				/* what it prints */
#define TEXT host_text
#else
#define TEXT(at, n)
#define SAY(what, a, b)
#endif
#ifdef HOST						/* what the assembler parts look at, too */
#define SHARED static
#else
#define SHARED
#endif

/* sound.c: 49,170 Hz / SOUND_FRAMES is the rate.  Blocks of music (64 samples) in 65536 sectors of the disc */
#ifndef SOUND_FRAMES
#define SOUND_FRAMES 6
#endif
#ifndef SOUND_NOTES							/* at once */
#define SOUND_NOTES 4
#endif
#define MUSIC_RATE (671273u / SOUND_FRAMES)

/* kernel.c: interrupts, events and the BIOS's functions */
enum { IRQ_VBLANK = 1, IRQ_GPU = 2, IRQ_CD = 4, IRQ_DMA = 8, IRQ_TIMER0 = 16, IRQ_TIMER1 = 32, IRQ_TIMER2 = 64, IRQ_PAD = 128, IRQ_SPU = 512 };
extern volatile u32 i_stat, i_mask, status_register;
/* The tick changes i_stat, too, whatever it comes upon: so in one instruction */
#ifdef HOST
#define STAT_SET(bits) (i_stat |= (bits))
#define STAT_KEEP(bits) (i_stat &= (bits))
#else
#define STAT_SET(bits) do { u32 b_ = (bits); __asm__ volatile ("or.l %1,%0" : "+m" (i_stat) : "d" (b_) : "cc"); } while (0)
#define STAT_KEEP(bits) do { u32 b_ = (bits); __asm__ volatile ("and.l %1,%0" : "+m" (i_stat) : "d" (b_) : "cc"); } while (0)
#endif
void kernel_start(void);
void deliver_interrupts(void);				/* now, if the program lets them through */
void kernel_vblank(void);				/* fifty times a second: what the BIOS answers late */
void interrupt_handler(void);				/* the program's, from translate.py */
extern u32 *const kept_registers[];			/* globals of the translated code that an interrupt must not change */

/* hardware.c */
void hardware_start(void);
void hardware_tick(u32 time);				/* at least 50 times a second; time in 1/200 s */
void hardware_vblank(void);
u32 timer_due(u32 i); void timer_again(u32 i, u32 n);
u32 hardware_busy(void);
u32 io_read(u32 a, u32 size); void io_write(u32 a, u32 v, u32 size);
extern volatile u32 pad_buttons;			/* as the digital controller sends them: 0 = pressed */
extern u32 pads_connected;

/* mdec.c: the film decoder; the two DMAs, and its registers */
void mdec_start(void);
void mdec_take(u32 at, u32 n); void mdec_give(u32 at, u32 n); void mdec_stop(u32 c);
void mdec_put(u32 w); u32 mdec_get(void); u32 mdec_status(void); void mdec_control(u32 w);

/* gpu.c */
void gpu_start(void);
void gpu_words(u32 at, u32 n, u32 step);		/* N words of the program's memory */
void gpu_word(u32 w);
void gpu_list(u32 at);					/* a list of primitives */
void gpu_fetch(u32 at, u32 n);				/* and back: a part of the video memory */
void gpu_control(u32 w);
u32 gpu_read(void); u32 gpu_status(void);
void gpu_vblank(void);

/* sound.c */
u32 spu_read(u32 a); void spu_write(u32 a, u32 v);
u32 program_exec(u32 header, u32 count, u32 arguments);	/* main.c: another program instead of this one */
void spu_put(u32 at, u32 n); void spu_get(u32 at, u32 n);	/* N words by DMA */
void sound_track(u32 sector, u32 end); void sound_silence(void);	/* CD audio */
void sound_stream(u32 from, u32 to);
void sound_start(void); void sound_tick(u32 time); void sound_feed(void); void sound_room(u8 *at, u32 bytes); extern volatile u32 sound_off;

/* The disc (disc.c): 2352 bytes of a sector, 0 if it is not there */
const u8 *disc_sector(u32 sector); u32 disc_has(u32 sector);
extern u32 disc_tracks, disc_track[17];

/* The machine (port.s and main.c, or host.cpp) */
u32 machine_time(void);					/* 1/200 s */
u32 machine_fine(void);					/* finer: 33.8688 MHz / 256, wraps */
void machine_exit(void);
#ifdef __cplusplus
}
#endif
#endif
