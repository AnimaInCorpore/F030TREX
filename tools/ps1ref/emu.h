#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdarg>
#include <cstdlib>
#include <cstring>
#include <algorithm>
typedef uint8_t u8; typedef int8_t s8; typedef uint16_t u16; typedef int16_t s16; typedef uint32_t u32; typedef int32_t s32; typedef uint64_t u64; typedef int64_t s64;
union PAIR { struct{u8 l,h,h2,h3;}b; struct{u16 l,h;}w; struct{s8 l,h,h2,h3;}sb; struct{s16 l,h;}sw; u32 d; s32 sd; };
#define ATTR_PRINTF(a,b)
#define ARRAY_LENGTH(x) (sizeof(x)/sizeof(x[0]))
#define logerror(...) fprintf(stderr,__VA_ARGS__)
#define popmessage(...) fprintf(stderr,__VA_ARGS__)
