/* The PC's side of machine.h: everything goes to the reference machine in host.cpp */
extern u32 sp;
u32 host_rd32(u32 a); u32 host_rd16(u32 a); u32 host_rd8(u32 a);
void host_wr32(u32 a, u32 v); void host_wr16(u32 a, u32 v); void host_wr8(u32 a, u32 v);
u32 host_at(u32 a, u32 low, const char *file, int line);		/* complains if A's last two bits are not LOW */
#define LW(a) host_rd32(host_at(a, 0, __FILE__, __LINE__))
#define LH(a) ((u32)(s32)(s16)host_rd16(a))
#define LHU(a) host_rd16(a)
#define LB(a) ((u32)(s32)(s8)host_rd8(a))
#define LBU(a) host_rd8(a)
#define SW(a, v) host_wr32(host_at(a, 0, __FILE__, __LINE__), v)
#define SH(a, v) host_wr16(a, v)
#define SB(a, v) host_wr8(a, v)
#define HOST_AT(a, n) host_at(a, n, __FILE__, __LINE__)
#define LH_AT0(a) LH(HOST_AT(a, 0))
#define LH_AT2(a) LH(HOST_AT(a, 2))
#define LHU_AT0(a) LHU(HOST_AT(a, 0))
#define LHU_AT2(a) LHU(HOST_AT(a, 2))
#define SH_AT0(a, v) SH(HOST_AT(a, 0), v)
#define SH_AT2(a, v) SH(HOST_AT(a, 2), v)
#define LB_AT0(a) LB(HOST_AT(a, 0))
#define LB_AT1(a) LB(HOST_AT(a, 1))
#define LB_AT2(a) LB(HOST_AT(a, 2))
#define LB_AT3(a) LB(HOST_AT(a, 3))
#define LBU_AT0(a) LBU(HOST_AT(a, 0))
#define LBU_AT1(a) LBU(HOST_AT(a, 1))
#define LBU_AT2(a) LBU(HOST_AT(a, 2))
#define LBU_AT3(a) LBU(HOST_AT(a, 3))
#define SB_AT0(a, v) SB(HOST_AT(a, 0), v)
#define SB_AT1(a, v) SB(HOST_AT(a, 1), v)
#define SB_AT2(a, v) SB(HOST_AT(a, 2), v)
#define SB_AT3(a, v) SB(HOST_AT(a, 3), v)
#define LW_IO host_rd32
#define LH_IO(a) ((u32)(s32)(s16)host_rd16(a))
#define LHU_IO host_rd16
#define LB_IO(a) ((u32)(s32)(s8)host_rd8(a))
#define LBU_IO host_rd8
#define SW_IO host_wr32
#define SH_IO host_wr16
#define SB_IO host_wr8
u32 host_any(u32 a); void host_any_set(u32 a, u32 v);
#define LW_ANY host_any
#define SW_ANY host_any_set
#define LWL(a, t) host_lwl(a, t)
#define LWR(a, t) host_lwr(a, t)
#define SWL(a, t) host_swl(a, t)
#define SWR(a, t) host_swr(a, t)
u32 host_lwl(u32 a, u32 t); u32 host_lwr(u32 a, u32 t); void host_swl(u32 a, u32 t); void host_swr(u32 a, u32 t);
void host_gte(u32 op); u32 host_gte_get(u32 n); void host_gte_set(u32 n, u32 v); u32 host_gte_control(u32 n); void host_gte_set_control(u32 n, u32 v);
#define GTE host_gte
#define GTE_GET host_gte_get
#define GTE_SET host_gte_set
#define GTE_CONTROL host_gte_control
#define GTE_SET_CONTROL host_gte_set_control
#define THROUGH machine_through
void host_enter(u32 at, u32 a0, u32 a1, u32 a2, u32 a3);
#define ENTER host_enter
void host_step(void); void host_pass(int instructions, const char *who);
#define PASS(n) host_pass(n, __func__)
#define LOOP(n) host_pass(n, __func__)
#define WAITS()
