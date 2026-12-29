#!/bin/bash
# build_host.sh CODE_DIRECTORY GTE_O: translate.py's C on a PC, twice (docs/ps1port.md):
#   host.exe with the reference machine, port_host.exe with the Falcon's runtime
cd "$(dirname "$0")"; c=$1; F="-O1 -g0 -w -DHOST -fno-strict-aliasing -Iruntime -I$c"
[ -f "$c/gte.o" ] || cp "$2" "$c/gte.o"
for f in "$c"/code*.c "$c"/table.c "$c"/host_table.c; do echo "$f"; done | xargs -P 12 -I{} sh -c "gcc $F -c {} -o {}.o" || exit 1
gcc $F -include own_gpu.h -c runtime/gpu.c -o "$c/gpu.r.o" || exit 1
gcc $F -Dspu_read=own_spu_read -Dspu_write=own_spu_write -Dspu_put=own_spu_put -Dsound_track=own_sound_track -Dsound_silence=own_sound_silence -c runtime/sound.c -o "$c/sound.r.o" || exit 1
for f in kernel hardware pixels mdec; do gcc $F -c runtime/$f.c -o "$c/$f.r.o" || exit 1; done
g++ -O2 -w -std=c++17 -DHOST host.cpp "$c"/*.c.o "$c/gte.o" -static -o "$c/host.exe" || exit 1
g++ -O2 -w -std=c++17 -DHOST port_host.cpp "$c"/*.c.o "$c"/*.r.o "$c/gte.o" -static -o "$c/port_host.exe"
