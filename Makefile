DOSBOX=dosbox
# The model (and its trail scene) to build: a directory with model.mk,
# model.inc, the TMD/OBJ/TIM sources and the scene's backdrop_* assets.
# TREX/model is the PS1 T-Rex; tools/blender_export_model.py writes the same
# set for any Blender model (OPTIMIZATION.md 6.6h). Host sources find the
# files through vasm's include path, the DSP gets the sizes in dspconf.inc.
MODEL_DIR=./TREX/model
-include $(MODEL_DIR)/model.mk
# Optional, hand-written, and kept apart from the exported model.mk so a
# re-export does not lose it (OPTIMIZATION.md 7.4k): the model's stream
# balance for the 640x400 builds.
#   MODEL_SPAN_SHARE=256   span_stream_share, 0..256 (the host default if unset)
#   MODEL_SPAN_LIMIT=512   y:span_size_limit, twice the screen area in pixels
#                          above which a marked triangle keeps its record
#                          (8388607, i.e. off, if unset)
#   MODEL_PACE_TICKS=40    200 Hz ticks a sample in the paced viewing builds,
#                          200 / the scene's samples a second (50, 4/s, if unset)
#   MODEL_PACE_NOSKIP=1    never skip a sample: a late frame moves the clock
-include $(MODEL_DIR)/stream.mk
VASM_MODEL=-I$(MODEL_DIR) -I$(MODEL_TEXTURES) $(if $(MODEL_SPAN_SHARE),-DSPAN_STREAM_SHARE=$(MODEL_SPAN_SHARE)) $(if $(MODEL_PACE_TICKS),-DPACE_TICKS=$(MODEL_PACE_TICKS)) $(if $(MODEL_PACE_NOSKIP),-DPACE_NO_SKIP)
SPAN_SIZE_LIMIT=$(if $(MODEL_SPAN_LIMIT),$(MODEL_SPAN_LIMIT),8388607)
MODEL_KEY=$(if $(MODEL_TAG),$(MODEL_TAG),trex)$(if $(MODEL_SPAN_SHARE),-s$(MODEL_SPAN_SHARE))$(if $(MODEL_PACE_TICKS),-p$(MODEL_PACE_TICKS))$(if $(MODEL_PACE_NOSKIP),-ns)
# Names the DSP image of a non-T-Rex model; it carries the sizes, so a re-exported
# model with other counts gets a fresh dspconf.inc and image.  A size limit
# from stream.mk is part of the image too, so it is part of the name.
MODEL_ID=$(if $(MODEL_TAG),$(MODEL_TAG)$(MODEL_VERTICES)v$(MODEL_PRIMITIVES)t$(MODEL_NORMALS)n$(MODEL_NORMAL_Y)y)$(if $(MODEL_SPAN_LIMIT),l$(MODEL_SPAN_LIMIT))
MODEL_STAMP=./TREX/m68030/build/model-$(MODEL_KEY).stamp
# Assemble the DSP-side SSI transport probe (CMD_SSI_STREAM) into the .lod.
# It costs P memory the renderer needs, so the shipping and measurement builds
# leave it out; the SSI bring-up targets set it to 1.  See trex_dsp.asm's
# "SSI transport probe" block and the P:$09BF ceiling note beside it.
SSIPROBE=0
# SSIPROBE=2 is the asynchronous record transport (see OPTIMIZATION.md 7.4c).
# Assemble the cross-frame window capacity probe (2.4f).  Default OFF since
# the prelight pass (2.4k) took the program words it used to occupy.  To
# re-take a window-capacity sweep build WINPROBE=1 OBJLIGHTS=0, which ends
# at P:$09B7, eight words below the ceiling (tools/probe_units.py patches that
# variant image, not the tracked one); WINPROBE=1 alone no longer fits.
WINPROBE=0
# Assemble the host-port per-word calibration burst (CMD_PIO_BURST, 8.2a).
# Its calibration is already taken and recorded, so the default build leaves
# it out; set to 1 to re-take it.
PIOBURST=0
# Assemble the 2.3j occlusion-prepass diagnostic counters.  Default OFF since
# the prelight pass (2.4k) needed their program words; the mode-4 readout
# keeps its seven-word reply shape and reports zeros.  Rebuild with
# PREPASSDIAG=1 OBJLIGHTS=0 (P:$09A9) to re-take a 2.3j counter measurement;
# PREPASSDIAG=1 alone no longer fits.  They are write-only --
# nothing but mode 4 reads prepass_status+2..+7 -- so dropping them cannot
# change rendered output, which the frame-100 checkpoint verifies.
PREPASSDIAG=0
# Rotate the light vectors into object space once per frame instead of
# transforming every corner normal.  Pixel-identical to OBJLIGHTS=0 over the
# 321-frame hash sweep (2.4j), and 19 program words cheaper is the reason the
# SSI bring-up build takes the 0 form.
OBJLIGHTS=1
# Light each frame's survivors inside the FINISH window (prelight_run) and
# have BUILD read the results from prelight_table, instead of calling
# make_triangle_shade per survivor in the exposed packet stage
# (OPTIMIZATION.md 2.4k).  Byte-identical output by construction; 0 restores
# the BUILD-side shading and is what the SSI bring-up configuration needs to
# fit its transport probe under P:$09BF.
PRELIGHT=1
# Assemble the per-phase BUILD timing ladder (OPTIMIZATION.md 2.4l): seven
# JCLRs against phase_mask inside the per-triangle body, plus the mode word
# that sets it.  Measurement only -- the guards cost real time in the exposed
# packet stage of the image that carries them, so no timing figure of THAT
# stage may be quoted from a PHASEPROBE build, only the ladder's own bracket.
PHASEPROBE=0
# The draw-order image (OPTIMIZATION.md 4.1f), the default since 2026-11-18:
# command 10 returns one depth-bucket key per survivor and BUILD builds the
# triangles the host lists, in that order.  The occlusion sweep is not
# assembled.  ORDERED=0 is the legacy index-order image, which pairs only with
# a -DTREX_LEGACY_OT host (or one of the variants that select it) and is
# deployed as TREXLEGA.LOD so the two can never be confused.
ORDERED=1
# The span-and-offset stream image (OPTIMIZATION.md 7.4g), the default since
# 2026-11-18 (7.4h): the ORDERED image plus the row and pixel walker that
# transmits marked triangles over SSI.  It pairs with the default host, which
# is a TREX_SPAN_STREAM host.  SPANSTREAM=0 is the plain draw-order image; it
# pairs only with a -DTREX_PLAIN_ORDER host and is deployed as TREXORDR.LOD.
# It follows ORDERED unless given: the walker extends the draw-order image and
# does not assemble without it, so every ORDERED=0 variant (legacy, SSI
# pipeline and bring-up, phase ladder) is SPANSTREAM=0 by construction.
SPANSTREAM=$(ORDERED)
# 640x400 interlaced image (OPTIMIZATION.md 6.6a): the span-stream image built
# for a 640x400 render target, with a three-unit span header.  It pairs only
# with the -DTREX_HIRES host, which loads it as TREXHIRS.LOD.
HIRES=0
# No depth cue (OPTIMIZATION.md 6.6b): the 640x400 image of the backdrop
# build, whose host loads it as TREXBGND.LOD.
NOFOG=0
# 256x224 (OPTIMIZATION.md 6.6l): the HIRES=1 image at the default build's
# 256x224 size, for the -DTREX_LORES backdrop host, which loads it as
# TREXBGLO.LOD.
LORES=0

# One generator for the assembler-visible build switches, used by every DSP
# rule so a variant can never assemble against a stale or missing config.
#
# The .lod's dependency on those switches is carried by a stamp whose NAME
# encodes them.  Changing any switch names a stamp that does not exist yet, so
# the .lod rebuilds whatever the timestamps say.  That matters here: GNU make
# 3.81 (the macOS system make) compares whole seconds only, so a build that
# lands in the same second as its own source is otherwise skipped -- and before
# the stamp existed nothing tied the image to its configuration at all, so
# asking for one variant could silently leave you the previous one.
# SPANSTREAM appends a letter instead of a ninth digit, so every identity
# written down before it existed still names the same image.
DSPCONF_ID=$(SSIPROBE)$(WINPROBE)$(PIOBURST)$(PREPASSDIAG)$(OBJLIGHTS)$(PRELIGHT)$(PHASEPROBE)$(ORDERED)$(if $(filter 1,$(SPANSTREAM)),s)$(if $(filter 1,$(HIRES)),i)$(if $(filter 1,$(NOFOG)),n)$(if $(filter 1,$(LORES)),l)$(MODEL_ID)
DSPCONF_STAMP=./TREX/dsp/build/dspconf-$(DSPCONF_ID).stamp
# Each configuration assembles to its own image, so asking for one names a file
# that either exists (and is current) or does not (and is built).  Existence is
# a signal no clock granularity can lose, which timestamps here cannot promise.
# ...and the same trick for the sources, because the switches are only half the
# input.  Hashing the DSP source into the name means an edit also names a file
# that does not exist yet, so `touch`-then-build inside one second -- which the
# whole-second comparison reads as up to date -- cannot skip the assembly.
DSPSRC_ID=$(shell cat ./TREX/dsp/trex_dsp.asm ./TREX/dsp/ssi_pkt.asm ./TREX/dsp/ssi_crc.i ./src/ioequ.inc 2>/dev/null | shasum -a 256 | cut -c1-8)
DSPVARIANT=./TREX/dsp/build/trex_dsp-$(DSPCONF_ID)-$(DSPSRC_ID).lod
# The ladder image's own name, so measure_phase can never pick up the tracked
# default by accident: it is the default configuration with PHASEPROBE=1.
PHASE_LOD=./TREX/dsp/build/trex_dsp-00001110-$(DSPSRC_ID).lod
# The identity of the default: only this configuration may write the tracked
# ./TREX/dsp/trex_dsp.lod, so a variant build can never leave the wrong image
# in the tree for `make measure` or a release to pick up.
DSPCONF_DEFAULT_ID=00001101s
DSPCONF=printf 'SSIPROBE\tequ\t%s\nWINPROBE\tequ\t%s\nPIOBURST\tequ\t%s\nPREPASSDIAG\tequ\t%s\nOBJLIGHTS\tequ\t%s\nPRELIGHT\tequ\t%s\nPHASEPROBE\tequ\t%s\nORDERED\tequ\t%s\nSPANSTREAM\tequ\t%s\nHIRES\tequ\t%s\nNOFOG\tequ\t%s\nLORES\tequ\t%s\nTREX_VERTICES\tequ\t%s\nTREX_PRIMITIVES\tequ\t%s\nNORMAL_TOTAL\tequ\t%s\nNORMAL_Y_COUNT\tequ\t%s\nSPAN_SIZE_LIMIT\tequ\t%s\n' '$(SSIPROBE)' '$(WINPROBE)' '$(PIOBURST)' '$(PREPASSDIAG)' '$(OBJLIGHTS)' '$(PRELIGHT)' '$(PHASEPROBE)' '$(ORDERED)' '$(SPANSTREAM)' '$(HIRES)' '$(NOFOG)' '$(LORES)' '$(MODEL_VERTICES)' '$(MODEL_PRIMITIVES)' '$(MODEL_NORMALS)' '$(MODEL_NORMAL_Y)' '$(SPAN_SIZE_LIMIT)' > ./TREX/dsp/build/dspconf.inc
# Extra flags for the DSP assembly run.  Plain DOSBox needs none.  DOSBox-X
# opens a working-folder prompt and a menu on macOS and then never reaches
# BUILD.BAT, so it needs:
#   make DOSBOX=dosbox-x DOSBOX_FLAGS='-nopromptfolder -nogui -nomenu -defaultconf' trex_dsp
DOSBOX_FLAGS=
VASM=./tools/vasm/vasmm68k_mot
VLINK=./tools/vlink/vlink

# Timing measurements use the corrected Hatari from the sibling F030Arcade
# checkout, not a stock/Homebrew build: stock runs the Falcon DSP at twice its
# real clock, which costs this program 84 ms per frame in the packet stage
# alone (OPTIMIZATION.md 2.4b).  Override on the command line to compare.
HATARI=../F030Arcade/third_party/hatari/build/src/hatari
TOS402=../F030Arcade/third_party/tos/tos402.img
MEASURE_DIR=./TREX/m68030/measure
# 265-frame prefix on the corrected build; re-converge after any program change
# (OPTIMIZATION.md 2.4b) rather than trusting this constant.  Section 2.4m's
# cached cull brings the diagnostic to 433.7 ms/frame (previously 459.6).
# tools/measure_frames.py captures an exact prefix without a VBL search.
MEASURE_VBLS=6370
# Converged VBL budgets for the three-build rasterizer split (measure_split).
# Each has to land on the SAME frame count as MEASURE_FRAMES or the averages
# are taken over different stretches of the choreography and do not subtract;
# the profile builds are faster and therefore need fewer VBLs.  Re-converge
# all four after any program change rather than trusting these constants.
# STALE since 8.2b (the split has not been re-taken on the direct-unpack
# build); the decoder's --expect-frames refuses a mismatched run, so a stale
# budget fails loudly rather than subtracting garbage.
MEASURE_FRAMES=265
MEASURE_SPLIT_VBLS=7605
MEASURE_SPLIT_NOPIX_VBLS=6760
MEASURE_SPLIT_NOROWS_VBLS=5270

.PHONY: dspconf measure_split_run all clean ssi_dma_package fps_package prof_package trex_m68030 trex_m68030_phase measure_phase measure_phase_control trex_m68030_run trex_m68030_prepass trex_m68030_prepass_run trex_m68030_ssi_shadow trex_m68030_ssi_rows trex_m68030_ssi_hatari trex_m68030_ssi_dma ssi_dma_verify measure_split trex_ssi_loopback ssi_rows_verify ssi_hatari_verify trex_release trex_release_hires trex_release_old trex_ps1_bench trex_ps1_hires_bench trex_ps1_dsp trex_ps1_data trex_ps1_music film film_bench film_run trex_dsp ssi_stream_model_test ssi_dma_compile_test measure create_dirs

all: trex_release

trex_m68030: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_m68030.tos ./TREX/m68030/trex_dsp.lod

trex_m68030_run: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_run.tos ./TREX/m68030/trex_dsp.lod

# DSP occlusion-culling campaign binary for the one supported full mesh.
trex_m68030_prepass: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_prepass.tos trex_dsp_legacy

# DSP occlusion-culling viewing binary.  TREX_RUN suppresses diagnostic GEMDOS
# writes so the Hatari disk indicator is not hit once per frame.
trex_m68030_prepass_run: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_prepass_run.tos trex_dsp_legacy

# Per-phase BUILD timing ladder (OPTIMIZATION.md 2.4l).  The host binary is
# arm-patchable and the same for both arms; the DSP image is NOT -- arm 1
# needs the PHASEPROBE .lod and arm 2 is meant to run against one without it.
# It loads TREXPHAS.LOD, not trex_dsp.lod, so it cannot pick up a stale
# runtime image lying beside it: an image without the ladder decodes this
# binary's mode word as an ARMING mode.  The measure_phase targets place the
# intended image under that name; this target deliberately does not, so
# running the binary in place fails loudly rather than measuring the wrong
# thing.  Build the pair with:
#   make DOSBOX=... PHASEPROBE=1 trex_dsp     (the ladder image)
#   make trex_m68030_phase
trex_m68030_phase: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_phase.tos

# Optional host-shadow diagnostic: links the compact frame builder and the
# stopped ownership/read-back probe into a separate binary.
trex_m68030_ssi_shadow: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_ssi_shadow.tos trex_dsp_legacy

# Optional full-row shadow diagnostic.  It serializes the exact host packet
# setup into ROW_ABS/SET_SHADE records, but still does not start DMA.
trex_m68030_ssi_rows: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_ssi_rows.tos trex_dsp_legacy

# Hatari-only SSI loopback.  It consumes the completed full-row stream in
# memory and validates the same envelope/CRC/row accounting a DMA completion
# gate would publish; it does not touch Falcon SSI or Crossbar registers.
trex_m68030_ssi_hatari: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_ssi_hatari.tos trex_dsp_legacy

# Falcon-runnable SSI loopback package.  It exercises the complete-row
# consumer and rasterizer feed on the 68030, but deliberately does not touch
# physical SSI, Crossbar or DMA registers.  The distinct LOD name keeps the
# pair self-contained when copied to a real Falcon.
trex_ssi_loopback: create_dirs $(VASM) $(VLINK) ./TREX/m68030/TREXSSI.TOS ./TREX/m68030/TREXSSI.LOD

# Independently recompute the row DDA from the packet sidecar and compare it
# with the decoded full-row stream emitted by the optional diagnostic.
ssi_rows_verify:
	PYTHONPATH=./tools python3 ./tools/verify_ssi_rows.py ./TREX/m68030/ssi_rows.res ./TREX/m68030/ssi_rows.pkt

# Verify both the independent row DDA and the in-emulator Hatari transport
# consumer's completion sidecar.
ssi_hatari_verify:
	PYTHONPATH=./tools python3 ./tools/verify_ssi_hatari.py ./TREX/m68030/ssi_rows.res ./TREX/m68030/ssi_rows.pkt ./TREX/m68030/ssihatri.sta

# Camera-space lights A/B reference (OBJLIGHTS rewritten 1 -> 0): the
# pre-adoption per-corner rotation, kept rebuildable because it is the
# measured baseline of the 2.4e object-lights A/B.  Produces
# trex_dsp_cam.lod; rename it to trex_dsp.lod beside a diagnostic host
# binary to run it -- no host-side change exists or is needed.  The
# 321-frame TREX_FRAME_HASH sweep measured the two pixel-identical.
# Write the assembler-visible build switches, and stamp which set they are.
# Old stamps are removed so exactly one is present and it always describes the
# dspconf.inc sitting beside it.
$(DSPCONF_STAMP): | create_dirs
	@rm -f ./TREX/dsp/build/dspconf-*.stamp
	@$(DSPCONF)
	@touch $@

dspconf: $(DSPCONF_STAMP)

# One stamp per model directory, as for the DSP configuration: switching
# MODEL_DIR replaces it, so every host object rebuilds against the new model.
$(MODEL_STAMP): $(MODEL_DIR)/model.mk $(MODEL_DIR)/model.inc $(wildcard $(MODEL_DIR)/stream.mk) | create_dirs
	@rm -f ./TREX/m68030/build/model-*.stamp
	@touch $@

trex_dsp_camlights: create_dirs
	@command -v $(DOSBOX) >/dev/null 2>&1 || { echo "DOSBOX ($(DOSBOX)) not found"; exit 1; }
	cp ./TREX/dsp/trex_dsp.asm ./TREX/dsp/ssi_pkt.asm ./TREX/dsp/ssi_crc.i ./TREX/dsp/BUILD.BAT ./src/ioequ.inc ./tools/asm56k/ASM56000.EXE ./tools/asm56k/CLDLOD.EXE ./tools/asm56k/DOS4GW.EXE ./TREX/dsp/build/
	$(MAKE) --no-print-directory OBJLIGHTS=0 dspconf
	grep -q 'OBJLIGHTS	equ	0' ./TREX/dsp/build/dspconf.inc
	SDL_VIDEODRIVER=dummy $(DOSBOX) $(DOSBOX_FLAGS) -exit ./TREX/dsp/build/BUILD.BAT
	[ -s ./TREX/dsp/build/trex_dsp.lod ]
	cp ./TREX/dsp/build/trex_dsp.lod ./TREX/dsp/trex_dsp_cam.lod

# Assemble the configuration named by the switches.  Depending on $(DSPVARIANT)
# rather than on the tracked .lod is what makes a switch change reliable: the
# variant either exists or it does not, and make cannot mistake that for
# up-to-date the way it can with two files written in the same second.
trex_dsp: create_dirs
	@if ! command -v $(DOSBOX) >/dev/null 2>&1; then \
		$(MAKE) --no-print-directory ./TREX/dsp/trex_dsp.lod; \
	elif [ "$(DSPCONF_ID)" = "$(DSPCONF_DEFAULT_ID)" ]; then \
		$(MAKE) --no-print-directory $(DSPVARIANT) && \
		{ cmp -s $(DSPVARIANT) ./TREX/dsp/trex_dsp.lod || cp $(DSPVARIANT) ./TREX/dsp/trex_dsp.lod; }; \
	else \
		$(MAKE) --no-print-directory $(DSPVARIANT) && \
		{ echo "configuration $(DSPCONF_ID) assembled to $(DSPVARIANT)"; \
		  echo "  the tracked ./TREX/dsp/trex_dsp.lod is the default build and is left untouched"; }; \
	fi

ssi_stream_model_test:
	python3 ./tools/ssi_stream_model.py --self-test

# Falcon SSI transport bring-up probe. It claims the sound channel, routes
# DSP-XMIT to DMA-RECORD and starts record DMA for one burst. It
# runs one framed burst before the renderer starts and writes ssi_dma.res
# plus the raw capture ssi_dcap.res.
trex_m68030_ssi_dma: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_ssi_dma.tos ./TREX/m68030/trex_dsp.lod

# Falcon-runnable SSI/DMA transport test package (OPTIMIZATION.md 7.4b).
#
# The probe package claims the sound channel and starts the record engine;
# its DSP image is part of the protocol: CMD_SSI_STREAM
# ($40) exists only with SSIPROBE=1, and an image without it decodes $40 as
# command_reset.  The binary therefore loads TREXDMA.LOD and this target is
# what puts the right image under that name -- the tracked trex_dsp.lod is
# the WRONG one here and cannot be substituted.
#
# The DSP configuration is the documented bring-up set: the probe, and
# everything else off to fit it under P:$09BF.
#
# The packaged binary also has stats_flush_enabled patched to 0.  Its
# development default rewrites render_stats.res after every frame -- a GEMDOS
# create/write/close per frame, free under Hatari's host-side emulation and a
# real disk access on a Falcon.  It is a data longword, so the patch is
# layout-identical to the build that was validated in emulation, and
# trex_shutdown still writes the file once on a clean keypress exit.
SSI_DMA_LOD=./TREX/dsp/build/trex_dsp-10000000-$(DSPSRC_ID).lod
SSI_DMA_PKG=./TREX/m68030/ssi_dma_package

ssi_dma_package: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_ssi_dma.tos
	@$(MAKE) --no-print-directory SSIPROBE=1 WINPROBE=0 PIOBURST=0 \
	  PREPASSDIAG=0 OBJLIGHTS=0 PRELIGHT=0 ORDERED=0 trex_dsp
	@test -f $(SSI_DMA_LOD) || { echo "no SSI bring-up image at $(SSI_DMA_LOD) -- it needs DOSBOX=/path/to/DOSBox"; exit 1; }
	@rm -rf $(SSI_DMA_PKG) && mkdir -p $(SSI_DMA_PKG)
	@cp ./TREX/m68030/trex_ssi_dma.tos $(SSI_DMA_PKG)/TREXDMA.TOS
	@cp $(SSI_DMA_LOD) $(SSI_DMA_PKG)/TREXDMA.LOD
	@cp ./TREX/m68030/SSIDMA.TXT $(SSI_DMA_PKG)/README.TXT
	@python3 ./tools/patch_data_flag.py $(SSI_DMA_PKG)/TREXDMA.TOS \
	  ./TREX/m68030/build/trex_ssi_dma.lst stats_flush_enabled 0 1
	@python3 ./tools/check_ssi_dma_package.py $(SSI_DMA_PKG) \
	  ./TREX/m68030/build/trex_ssi_dma.lst
	@cd $(SSI_DMA_PKG) && zip -q -X ../TREXDMA.ZIP TREXDMA.TOS TREXDMA.LOD README.TXT
	@echo "package: ./TREX/m68030/TREXDMA.ZIP"
	@unzip -l ./TREX/m68030/TREXDMA.ZIP | tail -6

# Falcon-runnable FPS benchmark package: the release/viewing configuration,
# which draws the frame-rate field and performs NO GEMDOS writes at all --
# neither per frame nor on exit -- so the figure it shows is not being slowed
# down by the diagnostics that would otherwise measure it.  Verified by
# running it in an empty directory and checking that none appears.
FPS_PKG=./TREX/m68030/fps_package

fps_package: create_dirs $(VASM) $(VLINK) trex_release_old
	@rm -rf $(FPS_PKG) && mkdir -p $(FPS_PKG)
	@cp ./TREX/m68030/TREXOLD.TOS $(FPS_PKG)/TREX.TOS
	@cp ./TREX/m68030/TREX.LOD $(FPS_PKG)/TREX.LOD
	@cp ./TREX/m68030/FPSTEST.TXT $(FPS_PKG)/README.TXT
	@cmp -s $(FPS_PKG)/TREX.LOD ./TREX/dsp/trex_dsp.lod || { echo "TREX.LOD is not the tracked default image"; exit 1; }
	@cd $(FPS_PKG) && zip -q -X ../TREXFPS.ZIP TREX.TOS TREX.LOD README.TXT
	@echo "package: ./TREX/m68030/TREXFPS.ZIP"
	@unzip -l ./TREX/m68030/TREXFPS.ZIP | tail -6

# Falcon-runnable stage-profile package.  The diagnostic build, whose
# render_stats.res splits the frame into its six stages, with the per-frame
# flush patched off so it costs no disk traffic: trex_shutdown still writes
# the file once on a clean keypress exit, and the frame-100 framebuffer
# checkpoint still lands, which gives a hardware fb.res to SHA against the
# emulator's d89958b3...3d16.
PROF_PKG=./TREX/m68030/prof_package

prof_package: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_m68030.tos ./TREX/m68030/trex_dsp.lod
	@rm -rf $(PROF_PKG) && mkdir -p $(PROF_PKG)
	@cp ./TREX/m68030/trex_m68030.tos $(PROF_PKG)/TREXPROF.TOS
	@cp ./TREX/m68030/trex_dsp.lod $(PROF_PKG)/trex_dsp.lod
	@cp ./TREX/m68030/PROFTEST.TXT $(PROF_PKG)/README.TXT
	@python3 ./tools/patch_data_flag.py $(PROF_PKG)/TREXPROF.TOS \
	  ./TREX/m68030/build/trex_m68030.lst stats_flush_enabled 0 1
	@cd $(PROF_PKG) && zip -q -X ../TREXPROF.ZIP TREXPROF.TOS trex_dsp.lod README.TXT
	@echo "package: ./TREX/m68030/TREXPROF.ZIP"
	@unzip -l ./TREX/m68030/TREXPROF.ZIP | tail -6

# Decode and independently re-derive the transport probe's capture.
ssi_dma_verify:
	PYTHONPATH=./tools python3 ./tools/verify_ssi_dma.py ./TREX/m68030/ssi_dma.res ./TREX/m68030/ssi_dcap.res

# Whole-choreography output gate: hashes every rendered frame into
# frmhash.res (OPTIMIZATION.md 2.4e).  Compare two runs' sidecars with cmp.
# NO timing figure may be taken from this build.
trex_m68030_framehash: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_framehash.tos ./TREX/m68030/trex_dsp.lod

# Host-port per-word calibration (OPTIMIZATION.md 8.2a).  Runs four
# CMD_PIO_BURST configurations before the renderer starts and writes
# pio_cal.res; decode with tools/decode_pio_cal.py.
trex_m68030_pio_cal: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_pio_cal.tos ./TREX/m68030/trex_dsp.lod

# Compile-only Falcon SSI/DMA ownership scaffold.  It is intentionally not
# linked into the renderer until the physical owner snapshot/restore and cache
# coherency gates in OPTIMIZATION.md have been closed.
ssi_dma_compile_test: create_dirs $(VASM) ./TREX/m68030/build/ssi_dma.o
	@:

# Headless timing run of the full-mesh diagnostic build, then the report.
# The 8.3 filename matters: GEMDOS truncates trex_m68030.tos, so --auto would
# not find it.  Timers read the 200 Hz tick, so --benchmark does not distort
# the result -- it only stops Hatari waiting on the host's clock.
measure: trex_m68030
	@test -x "$(HATARI)" || { echo "no Hatari at $(HATARI) -- build it in F030Arcade (see its hatari.md) or pass HATARI=..."; exit 1; }
	@test -f "$(TOS402)" || { echo "no TOS 4.02 image at $(TOS402) -- pass TOS402=..."; exit 1; }
	@mkdir -p $(MEASURE_DIR)
	@cp ./TREX/m68030/trex_m68030.tos $(MEASURE_DIR)/TREX_M68.TOS
	@cp ./TREX/m68030/trex_dsp.lod $(MEASURE_DIR)/trex_dsp.lod
	@rm -f $(MEASURE_DIR)/render_stats.res $(MEASURE_DIR)/fb.res
	cd $(MEASURE_DIR) && "$(abspath $(HATARI))" \
	  --machine falcon --cpulevel 3 --cpuclock 16 --mmu true \
	  --patch-tos true --fast-boot true --tos "$(abspath $(TOS402))" \
	  --dsp emu --memsize 4 --ttram 0 --monitor rgb \
	  --frameskips 4 --sound off --benchmark --confirm-quit off \
	  --log-level warn --alert-level fatal \
	  --harddrive . --auto 'C:\TREX_M68.TOS' --run-vbls $(MEASURE_VBLS)
	@python3 ./tools/decode_render_stats.py $(MEASURE_DIR)/render_stats.res
	@echo "frame-100 checkpoint (expect d89958b3...3d16):"
	@shasum -a 256 $(MEASURE_DIR)/fb.res

# Per-phase BUILD timing ladder (OPTIMIZATION.md 2.4l).  Two runs of ONE host
# binary: arm 1 against the PHASEPROBE .lod walks all eight levels in every
# frame, arm 2 against the ordinary .lod repeats the top level without the
# ladder's guards, which prices the instrumentation itself.
#
# Both targets print the stage report of the same run as the ladder, because
# the sweeps sit INSIDE this build's t_packets: that stage minus the ladder's
# "all eight sweeps" line is the renderer's own packet stage, and the two
# figures only subtract when they come from one run.  No other figure of a
# PHASEPROBE build's stages may be quoted -- the guards are in BUILD's hot
# loop and the sweeps are on the critical path.
#
# MEASURE_PHASE_VBLS is NOT MEASURE_VBLS: the sweeps are extra work on the
# critical path and a frame costs several times what it does in the renderer
# alone.  The ladder's own subtractions do not depend on the budget -- every
# level shares one frame set by construction -- so this only has to be large
# enough to average.  It is converged on the standard 265-frame prefix anyway,
# so the ladder's absolute figures sit beside section 2's stage table and so
# that the control arm's top level, which has a budget of its own, subtracts.
MEASURE_PHASE_VBLS=14830
# The control arm runs ONE sweep per frame instead of eight, so its frame is
# several hundred milliseconds cheaper and it needs its own budget to land on
# the same 265 frames.  The two top-level figures are per-frame means, so they
# only subtract when both runs cover the same stretch of the choreography.
MEASURE_PHASE_CONTROL_VBLS=8672

measure_phase: trex_m68030_phase
	@test -x "$(HATARI)" || { echo "no Hatari at $(HATARI) -- build it in F030Arcade (see its hatari.md) or pass HATARI=..."; exit 1; }
	@test -f "$(TOS402)" || { echo "no TOS 4.02 image at $(TOS402) -- pass TOS402=..."; exit 1; }
	@$(MAKE) --no-print-directory PHASEPROBE=1 ORDERED=0 trex_dsp
	@test -f $(PHASE_LOD) || { echo "no ladder image at $(PHASE_LOD) -- build it with: make DOSBOX=... PHASEPROBE=1 ORDERED=0 trex_dsp"; exit 1; }
	@mkdir -p $(MEASURE_DIR)
	@python3 ./tools/patch_phase_arm.py ./TREX/m68030/trex_phase.tos $(MEASURE_DIR)/TREX_PHA.TOS 1
	@rm -f $(MEASURE_DIR)/TREXPHAS.LOD
	@cp $(PHASE_LOD) $(MEASURE_DIR)/TREXPHAS.LOD
	@rm -f $(MEASURE_DIR)/phas_sta.res $(MEASURE_DIR)/render_stats.res $(MEASURE_DIR)/fb.res
	cd $(MEASURE_DIR) && "$(abspath $(HATARI))" \
	  --machine falcon --cpulevel 3 --cpuclock 16 --mmu true \
	  --patch-tos true --fast-boot true --tos "$(abspath $(TOS402))" \
	  --dsp emu --memsize 4 --ttram 0 --monitor rgb \
	  --frameskips 4 --sound off --benchmark --confirm-quit off \
	  --log-level warn --alert-level fatal \
	  --harddrive . --auto 'C:\TREX_PHA.TOS' --run-vbls $(MEASURE_PHASE_VBLS)
	@python3 ./tools/decode_phase_stats.py $(MEASURE_DIR)/phas_sta.res
	@python3 ./tools/decode_render_stats.py $(MEASURE_DIR)/render_stats.res
	@echo "frame-100 checkpoint (expect d89958b3...3d16):"
	@shasum -a 256 $(MEASURE_DIR)/fb.res
	@cp $(MEASURE_DIR)/phas_sta.res $(MEASURE_DIR)/phas_ladder.res

# The guard-cost control: the SAME host binary, arm 2, against the ordinary
# .lod -- which has no ladder in it at all, which is the point.
measure_phase_control: trex_m68030_phase
	@test -x "$(HATARI)" || { echo "no Hatari at $(HATARI) -- build it in F030Arcade (see its hatari.md) or pass HATARI=..."; exit 1; }
	@test -f "$(TOS402)" || { echo "no TOS 4.02 image at $(TOS402) -- pass TOS402=..."; exit 1; }
	@test -f $(MEASURE_DIR)/phas_ladder.res || { echo "no ladder run to compare against -- run make measure_phase first"; exit 1; }
	@mkdir -p $(MEASURE_DIR)
	@python3 ./tools/patch_phase_arm.py ./TREX/m68030/trex_phase.tos $(MEASURE_DIR)/TREX_PHA.TOS 2
	@rm -f $(MEASURE_DIR)/TREXPHAS.LOD
	@$(MAKE) --no-print-directory trex_dsp_legacy
	@cp $(LEGACY_LOD) $(MEASURE_DIR)/TREXPHAS.LOD
	@rm -f $(MEASURE_DIR)/phas_sta.res $(MEASURE_DIR)/render_stats.res $(MEASURE_DIR)/fb.res
	cd $(MEASURE_DIR) && "$(abspath $(HATARI))" \
	  --machine falcon --cpulevel 3 --cpuclock 16 --mmu true \
	  --patch-tos true --fast-boot true --tos "$(abspath $(TOS402))" \
	  --dsp emu --memsize 4 --ttram 0 --monitor rgb \
	  --frameskips 4 --sound off --benchmark --confirm-quit off \
	  --log-level warn --alert-level fatal \
	  --harddrive . --auto 'C:\TREX_PHA.TOS' --run-vbls $(MEASURE_PHASE_CONTROL_VBLS)
	@python3 ./tools/decode_phase_stats.py $(MEASURE_DIR)/phas_sta.res
	@python3 ./tools/decode_render_stats.py $(MEASURE_DIR)/render_stats.res
	@echo "frame-100 checkpoint (expect d89958b3...3d16):"
	@shasum -a 256 $(MEASURE_DIR)/fb.res
	@cp $(MEASURE_DIR)/phas_sta.res $(MEASURE_DIR)/phas_control.res
	@python3 ./tools/decode_phase_stats.py --guards $(MEASURE_DIR)/phas_ladder.res $(MEASURE_DIR)/phas_control.res

# The section 3.5 rasterizer split: per-packet setup, row/span walk and pixel
# loops, from three builds over one identical prefix.  NO_ROWS keeps only the
# per-packet setup; NO_PIXELS keeps setup plus the row walk.  Both patches
# preserve the replaced instruction lengths, and the unpatched profile build
# is byte-identical to the normal one -- which is why the split subtracts.
# OPTIMIZATION.md 8.2 holds the current result.
measure_split: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_m68030.tos \
		./TREX/m68030/trex_profile_nopix.tos \
		./TREX/m68030/trex_profile_norows.tos ./TREX/m68030/trex_dsp.lod
	@test -x "$(HATARI)" || { echo "no Hatari at $(HATARI) -- see the measure target"; exit 1; }
	@$(MAKE) --no-print-directory measure_split_run TAG=normal BIN=./TREX/m68030/trex_m68030.tos VBLS=$(MEASURE_SPLIT_VBLS)
	@$(MAKE) --no-print-directory measure_split_run TAG=nopix BIN=./TREX/m68030/trex_profile_nopix.tos VBLS=$(MEASURE_SPLIT_NOPIX_VBLS)
	@$(MAKE) --no-print-directory measure_split_run TAG=norows BIN=./TREX/m68030/trex_profile_norows.tos VBLS=$(MEASURE_SPLIT_NOROWS_VBLS)
	@python3 ./tools/decode_render_stats.py --split \
		$(MEASURE_DIR)/normal/render_stats.res \
		$(MEASURE_DIR)/nopix/render_stats.res \
		$(MEASURE_DIR)/norows/render_stats.res \
		--expect-frames $(MEASURE_FRAMES)
	@echo "frame-100 checkpoint (expect d89958b3...3d16):"
	@shasum -a 256 $(MEASURE_DIR)/normal/fb.res

measure_split_run:
	@mkdir -p $(MEASURE_DIR)/$(TAG)
	@cp $(BIN) $(MEASURE_DIR)/$(TAG)/TREX_M68.TOS
	@cp ./TREX/m68030/trex_dsp.lod $(MEASURE_DIR)/$(TAG)/trex_dsp.lod
	@rm -f $(MEASURE_DIR)/$(TAG)/render_stats.res $(MEASURE_DIR)/$(TAG)/fb.res
	@cd $(MEASURE_DIR)/$(TAG) && "$(abspath $(HATARI))" \
	  --machine falcon --cpulevel 3 --cpuclock 16 --mmu true \
	  --patch-tos true --fast-boot true --tos "$(abspath $(TOS402))" \
	  --dsp emu --memsize 4 --ttram 0 --monitor rgb \
	  --frameskips 4 --sound off --benchmark --confirm-quit off \
	  --log-level fatal --alert-level fatal \
	  --harddrive . --auto 'C:\TREX_M68.TOS' --run-vbls $(VBLS) >/dev/null 2>&1

./TREX/m68030/build/trex_profile_nopix.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_PROFILE_NO_PIXELS -o $@ -L ./TREX/m68030/build/trex_profile_nopix.lst

./TREX/m68030/trex_profile_nopix.tos: ./TREX/m68030/build/trex_profile_nopix.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_profile_norows.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_PROFILE_NO_ROWS -o $@ -L ./TREX/m68030/build/trex_profile_norows.lst

./TREX/m68030/trex_profile_norows.tos: ./TREX/m68030/build/trex_profile_norows.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# The release: the PS1 demo itself, OPTIMIZATION.md section 1.5.  One program
# with the DSP image and the textures inside, and the music in a file beside it
# (without the file it is silent).
trex_release: create_dirs $(VASM) $(VLINK) ./TREX/m68030/TREX.TOS ./TREX/m68030/TREX.SND

# The release before 2026-12-23: own camera, light and pacing, 240x224.
trex_release_old: create_dirs $(VASM) $(VLINK) ./TREX/m68030/TREXOLD.TOS ./TREX/m68030/TREX.LOD

# Measuring build: shows each of the first 330 steps and writes PS1STAT.RES;
# with PS1_DUMP=1 every picture goes to FRAMES.BIN too.
trex_ps1_bench: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_ps1_bench.tos

# Checked-in files of the release that need more than this repository: the DSP
# image needs DOSBox, the tables the original's executable, the music a capture
# (tools/ps1ref/README.md).
PS1_EXE=../f030dsp3d/TREX/input/TREX.EXE
PS1_CAPTURE=./TREX/ps1/capture
trex_ps1_dsp: create_dirs ./TREX/ps1/ps1_dsp.bin ./TREX/ps1/ps1_dsp640.bin
trex_ps1_data:
	python3 ./tools/make_ps1_demo.py data $(PS1_EXE) ./TREX/ps1/ps1_data.bin ./TREX/ps1/ps1_data.i
trex_ps1_music:
	python3 ./tools/ps1ref/make_music.py $(PS1_CAPTURE) ./TREX/ps1/TREX.SND

create_dirs:
	@mkdir -p ./TREX/m68030/build
	@mkdir -p ./TREX/dsp/build

./tools/vasm:
	tar -xf ./tools/vasm.tar.gz --directory ./tools

$(VASM): ./tools/vasm
	cd ./tools/vasm/ && $(MAKE) CPU=m68k SYNTAX=mot

./tools/vlink:
	tar -xf ./tools/vlink.tar.gz --directory ./tools

$(VLINK): ./tools/vlink
	cd ./tools/vlink/ && $(MAKE)

$(MODEL_DIR)/trex.o3d: $(MODEL_DIR)/trex.obj ./tools/wavefront2object.js
	node tools/wavefront2object.js $< $@

# Per-polygon geometric normals for the flat-shading stage.  Derived from the
# O3D rather than the OBJ so the order matches the BSP-sorted polygon stream
# the M68030 front end already streams to the DSP.
$(MODEL_DIR)/trex_facenormals.bin: $(MODEL_DIR)/trex.o3d ./tools/o3d2facenormals.js
	node tools/o3d2facenormals.js $< $@

# Per-polygon base colours, reordered from the TMD into O3D polygon order.
$(MODEL_DIR)/trex_facecolors.bin: $(MODEL_DIR)/trex.o3d $(MODEL_DIR)/trex.tmd ./tools/o3d2facecolors.js
	node tools/o3d2facecolors.js $(MODEL_DIR)/trex.o3d $(MODEL_DIR)/trex.tmd $@

# Three TMD normal indices per polygon (Gouraud corner shading): the O3D
# discarded two of the source's three; this recovers them by vertex-set match.
$(MODEL_DIR)/trex_cornernormals.bin: $(MODEL_DIR)/trex.o3d $(MODEL_DIR)/trex.tmd ./tools/tmd2cornernormals.js
	node tools/tmd2cornernormals.js $(MODEL_DIR)/trex.o3d $(MODEL_DIR)/trex.tmd $@

TREX_TEXTURE_DEPS = $(MODEL_TEXTURES)/trex_texture_page_10.tim \
	$(MODEL_TEXTURES)/trex_texture_page_12.tim \
	$(MODEL_TEXTURES)/trex_texture_page_14.tim \
	$(MODEL_TEXTURES)/trex_texture_page_26.tim \
	$(MODEL_TEXTURES)/trex_texture_page_28.tim \
	$(MODEL_TEXTURES)/trex_texture_page_30.tim

# One host-owned byte per source triangle.  A set byte proves that every
# conservatively reachable palette word is non-zero, so a normal textured
# packet may use the flag-free 16-bit CLUT.  This never widens the DSP record.
$(MODEL_DIR)/trex_opaque.bin: $(MODEL_DIR)/trex.o3d ./tools/o3d2opaque.js $(TREX_TEXTURE_DEPS)
	node tools/o3d2opaque.js $< $(MODEL_TEXTURES) $@

TREX_MESH_DEPS = $(MODEL_DIR)/trex.o3d $(MODEL_DIR)/trex_facenormals.bin \
	$(MODEL_DIR)/trex_facecolors.bin $(MODEL_DIR)/trex_cornernormals.bin \
	$(MODEL_DIR)/trex_opaque.bin $(MODEL_DIR)/trex.tmd $(TREX_TEXTURE_DEPS) $(MODEL_STAMP)

./TREX/m68030/build/trex_m68030.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -o $@ -L ./TREX/m68030/build/trex_m68030.lst

./TREX/m68030/build/ssi_dma.o: ./TREX/m68030/ssi_dma.s ./src/xbios.s
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -o $@ -L ./TREX/m68030/build/ssi_dma.lst

./TREX/m68030/build/trex_ssi_dma.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_dma.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_SSI_DMA -o $@ -L ./TREX/m68030/build/trex_ssi_dma.lst

./TREX/m68030/trex_ssi_dma.tos: ./TREX/m68030/build/trex_ssi_dma.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Opt-in incremental U/V prestep (OPTIMIZATION.md 3.14): bit-exact, slower on
# both emulator profiles, kept for a physical-Falcon A/B against
# trex_m68030.tos.  Never the default.
.PHONY: trex_m68030_prestep
trex_m68030_prestep: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_prestep.tos ./TREX/m68030/trex_dsp.lod

./TREX/m68030/build/trex_prestep.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_PRESTEP_INCREMENTAL -o $@ -L ./TREX/m68030/build/trex_prestep.lst

./TREX/m68030/trex_prestep.tos: ./TREX/m68030/build/trex_prestep.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Draw-on-arrival TIMING PROBE (OPTIMIZATION.md 4.1e): packets are drawn in
# arrival order, so the picture is wrong on purpose.  Never ships.
.PHONY: trex_m68030_stream_probe
trex_m68030_stream_probe: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_stream.tos trex_dsp_legacy

./TREX/m68030/build/trex_stream.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_STREAM_PROBE -o $@ -L ./TREX/m68030/build/trex_stream.lst

./TREX/m68030/trex_stream.tos: ./TREX/m68030/build/trex_stream.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Legacy index-order pipeline (OPTIMIZATION.md 4.1f): the pre-draw-order host
# and DSP image, kept as the A/B reference and for the variants that need the
# Ordering Table walk or the occlusion prepass.  trex_legacy.tos loads
# TREXLEGA.LOD and no other image.
LEGACY_LOD=./TREX/dsp/build/trex_dsp-00001100-$(DSPSRC_ID).lod
.PHONY: trex_dsp_legacy trex_m68030_legacy
trex_dsp_legacy: create_dirs
	@$(MAKE) --no-print-directory SSIPROBE=0 WINPROBE=0 PIOBURST=0 PREPASSDIAG=0 OBJLIGHTS=1 PRELIGHT=1 PHASEPROBE=0 ORDERED=0 trex_dsp
	cp $(LEGACY_LOD) ./TREX/m68030/TREXLEGA.LOD

trex_m68030_legacy: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_legacy.tos trex_dsp_legacy

# Span-and-offset stream (OPTIMIZATION.md 7.4g), the default pipeline since
# 7.4h: every draw-order host above links the four-track SSI/DMA route of 7.4f
# (ssi_dma4.o) and loads the SPANSTREAM=1 image as trex_dsp.lod / TREX.LOD.
# trex_m68030_span is kept as a name for the default pair.
.PHONY: trex_m68030_span trex_dsp_plain trex_m68030_plain
trex_m68030_span: trex_m68030

./TREX/m68030/build/ssi_dma4.o: ./TREX/m68030/ssi_dma.s ./src/xbios.s
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_SSI_TRACKS4 -o $@ -L ./TREX/m68030/build/ssi_dma4.lst

# Plain draw-order pair (OPTIMIZATION.md 4.1f/4.1g), the A/B reference of the
# span stream: every survivor a span-setup record over the host port.
# trex_plain.tos loads TREXORDR.LOD and no other image.
PLAIN_LOD=./TREX/dsp/build/trex_dsp-00001101-$(DSPSRC_ID).lod
trex_dsp_plain: create_dirs
	@$(MAKE) --no-print-directory SSIPROBE=0 WINPROBE=0 PIOBURST=0 PREPASSDIAG=0 OBJLIGHTS=1 PRELIGHT=1 PHASEPROBE=0 ORDERED=1 SPANSTREAM=0 trex_dsp
	cp $(PLAIN_LOD) ./TREX/m68030/TREXORDR.LOD

trex_m68030_plain: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_plain.tos trex_dsp_plain

# 640x400 interlaced pair (OPTIMIZATION.md 6.6a): TOS's own true-colour
# 640x400 RGB/TV mode, rendered in full.  Two 512,000-byte screens and a
# 2 MiB stream window need more than 4 MiB: run it with 14 MiB of ST-RAM.
# It ships the band delta clear armed with the DSP marking the bands
# (-DTREX_DELTA_DSP, delta_clear_enabled = 2, OPTIMIZATION.md 2.5b/2.5c);
# patch the longword to 1 for 68030 marking or 0 for the full clear.
# trex_hires.tos loads TREXHIRS.LOD and no other image.
HIRES_LOD=./TREX/dsp/build/trex_dsp-00001101si$(MODEL_ID)-$(DSPSRC_ID).lod
.PHONY: trex_dsp_hires trex_m68030_hires
trex_dsp_hires: create_dirs
	@$(MAKE) --no-print-directory SSIPROBE=0 WINPROBE=0 PIOBURST=0 PREPASSDIAG=0 OBJLIGHTS=1 PRELIGHT=1 PHASEPROBE=0 ORDERED=1 SPANSTREAM=1 HIRES=1 trex_dsp
	cp $(HIRES_LOD) ./TREX/m68030/TREXHIRS.LOD

trex_m68030_hires: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_hires.tos trex_dsp_hires

./TREX/m68030/build/trex_hires.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_DELTA_DSP -o $@ -L ./TREX/m68030/build/trex_hires.lst

./TREX/m68030/trex_hires.tos: ./TREX/m68030/build/trex_hires.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Viewing build of the 640x400 pair: -DTREX_RUN zeroes the two capture
# longwords and drops the final stats flush, so nothing is written to disk
# (the measured trex_hires.tos rewrites render_stats.res every frame).  The
# dropped BSR shifts the code after it, as in trex_run.tos, so no timing is
# taken from it.
.PHONY: trex_m68030_hires_run
trex_m68030_hires_run: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_hires_run.tos trex_dsp_hires

./TREX/m68030/build/trex_hires_run.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_DELTA_DSP -DTREX_RUN -o $@ -L ./TREX/m68030/build/trex_hires_run.lst

./TREX/m68030/trex_hires_run.tos: ./TREX/m68030/build/trex_hires_run.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# The clear-overlap probe (OPTIMIZATION.md 2.5a) on the 640x400 build.
# Diagnostic only, never timed; fbseq.res is 512,000 bytes a frame.
.PHONY: trex_m68030_hires_fbseq
trex_m68030_hires_fbseq: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_hires_fbseq.tos trex_dsp_hires

./TREX/m68030/build/trex_hires_fbseq.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_FB_SEQUENCE -o $@ -L ./TREX/m68030/build/trex_hires_fbseq.lst

./TREX/m68030/trex_hires_fbseq.tos: ./TREX/m68030/build/trex_hires_fbseq.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Fixed-camera 640x400 trail (OPTIMIZATION.md 6.6d-6.6g). The built assets
# include the RGB565 backdrop, baked poses, DSP targets, transforms, shadow
# spans, lights and ramp. Run "make backdrop" to export them from Blender. Three executables: the measured
# one, the viewing one (-DTREX_RUN, no disk traffic) and the frame-sequence
# probe that gates the band restore.  They load TREXBGND.LOD and no other
# image: the HIRES=1 image without the depth cue (NOFOG=1).
BACKDROP_BIN=$(MODEL_TEXTURES)/backdrop_640x400.bin
# Texture pages revised for the trail (tools/make_trail_textures.py,
# OPTIMIZATION.md 6.6m): a model directory's trail/ is searched before the
# model's own pages, in the backdrop builds only.
BACKDROP_PAGES=$(addprefix -I,$(wildcard $(MODEL_DIR)/trail))
BACKDROP_LOD=./TREX/dsp/build/trex_dsp-00001101sin$(MODEL_ID)-$(DSPSRC_ID).lod
.PHONY: trex_m68030_hires_backdrop trex_m68030_hires_backdrop_run trex_m68030_hires_backdrop_fbseq backdrop trex_dsp_backdrop
trex_dsp_backdrop: create_dirs
	@$(MAKE) --no-print-directory SSIPROBE=0 WINPROBE=0 PIOBURST=0 PREPASSDIAG=0 OBJLIGHTS=1 PRELIGHT=1 PHASEPROBE=0 ORDERED=1 SPANSTREAM=1 HIRES=1 NOFOG=1 trex_dsp
	cp $(BACKDROP_LOD) ./TREX/m68030/TREXBGND.LOD
# The Blender scene is the source (OPTIMIZATION.md 6.6g): "make backdrop"
# exports route, poses, DSP targets, shadow, lights, ramp and picture from it.
# Needs Blender on PATH (MSYS2: pacman -S mingw-w64-ucrt-x86_64-blender;
# macOS: brew install --cask blender). --python-exit-code makes a failed
# script fail the target: Blender otherwise exits 0 after a Python error.
# "backdrop" needs no Pillow. "model_export" does, and the Python bundled
# with Blender's macOS and Windows builds has none: "make blender_pillow"
# installs it into Blender's user scripts/modules directory.
BLENDER=blender --python-exit-code 1
# "make blender_seed" rebuilds the scene from the procedural generators
# (route and gait, then the tail motion of blender_natural_motion.py,
# OPTIMIZATION.md 6.6i) and OVERWRITES TREX/scene -- only to start over.
BACKDROP_SCENE=./TREX/scene/trex_trail.blend
BACKDROP_SEED=./blender/seed
BACKDROP_ASSETS=$(BACKDROP_BIN) $(MODEL_DIR)/backdrop_path.bin $(MODEL_DIR)/backdrop_shadow.bin \
	$(MODEL_DIR)/backdrop_poses.bin $(MODEL_DIR)/backdrop_targets.bin \
	$(MODEL_DIR)/backdrop_lights.inc $(MODEL_DIR)/backdrop_ramp.inc $(MODEL_DIR)/backdrop_gestures.inc \
	$(wildcard $(MODEL_DIR)/trail/*.tim)
backdrop:
	$(BLENDER) -b $(BACKDROP_SCENE) --python ./tools/blender_export_falcon.py -- ./TREX/model $(BACKDROP_BIN)

# Export a Blender model and its trail scene as a model directory
# (OPTIMIZATION.md 6.6h), then build it with the same MODEL_DIR:
#   make MODEL_DIR=./demos/walker BLEND=walker.blend MODEL_OBJECT=Walker model_export
#   make MODEL_DIR=./demos/walker trex_m68030_hires_backdrop_run
# The scene needs the camera, "Ground shadow", the "Falcon DSP shade" group and
# a "lap" marker of TREX/scene/trex_trail.blend (start from a copy of it).
MODEL_OBJECT=T-Rex
# A 256x224 scene (TREX_LORES) exports with MODEL_BACKDROP=backdrop_256x224.bin.
MODEL_BACKDROP=backdrop_640x400.bin
.PHONY: atat_scene
ATAT_DIR=./blender/atat
# The body is LATO.2's remesh of the source body (OPTIMIZATION.md 6.6j), made
# outside this tree: LATO.2 at --vert_num 60 on the Y-up body, converted back
# to Z up and fitted with tools/blender_fit_external.py mirror=-x triangles=497
# (LATO.2 is not symmetric; its -X half is mirrored; holes filled, hidden faces
# dropped: 427 triangles). The external body's triangles come off the top of
# triangles=; the other parts share the remaining 2,157 by area.
ATAT_BODY=$(ATAT_DIR)/lato/body_lato.obj
atat_scene:
	@test -f $(ATAT_BODY) || { echo "no LATO.2 body at $(ATAT_BODY) -- see OPTIMIZATION.md 6.6j"; exit 1; }
	blender -b -Y assets/Tutorial.blend --python-exit-code 1 --python tools/blender_reduce_rigid.py -- \
		ATAT Armature $(ATAT_DIR)/asset_patrol_low.blend triangles=2584 min_piece=0.042 ambient=0.76 \
		'mirror=_l:_r:X,front_:rear_:Y' 'surfaces=Head,canon*,Blaster*,*leg_004*,*leg_003*,*leg_002*' round_feet=front_leg_004_l \
		'pages=Main;Head,Neck*,canon*,Blaster*;*leg_004*;*leg_003*,*leg_stab*;*leg*' \
		'colours=Aufbauten:169,175,180;Aufbauten_dunkel:139,146,152;Aufbauten_Wasserschaden:132,137,141;Aufbauten_Schaden:125,130,135;RotCockpit:255,45,45' glow=RotCockpit \
		'external=Main:$(ATAT_BODY)'
	blender -b -Y $(BACKDROP_SCENE) --python-exit-code 1 --python tools/blender_build_walkers.py -- \
		$(ATAT_DIR)/asset_patrol_low.blend "ATAT low" Armature $(ATAT_DIR)/atat_patrol.blend
	cp $(ATAT_DIR)/atat_patrol.blend TREX/scene/atat_patrol.blend

.PHONY: model_export
model_export:
	@[ -n "$(BLEND)" ] || { echo "model_export needs BLEND=<file.blend>"; exit 1; }
	$(BLENDER) -b $(BLEND) --python ./tools/blender_export_model.py -- $(MODEL_OBJECT) $(MODEL_DIR)
	$(BLENDER) -b $(BLEND) --python ./tools/blender_export_falcon.py -- $(MODEL_DIR) $(MODEL_DIR)/$(MODEL_BACKDROP) $(MODEL_OBJECT)

.PHONY: blender_pillow
blender_pillow:
	$(BLENDER) -b --python-expr "import bpy, subprocess, sys; subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--upgrade', '--target', bpy.utils.user_resource('SCRIPTS', path='modules', create=True), 'pillow'])"

.PHONY: blender_seed
blender_seed:
	mkdir -p $(BACKDROP_SEED)
	python3 ./tools/make_backdrop.py ./TREX/textures/jungle_eye_level.png $(BACKDROP_SEED)/backdrop_640x400.bin --trail-camera
	$(BLENDER) -b --factory-startup --python-exit-code 1 --python ./tools/blender_skin_weights.py
	python3 ./tools/make_backdrop_path.py $(BACKDROP_SEED)/backdrop_path.bin $(BACKDROP_SEED)/backdrop_shadow.bin $(BACKDROP_SEED)/backdrop_poses.bin
	python3 ./tools/make_trail_textures.py
	python3 ./tools/blender_seed_data.py $(BACKDROP_SEED) $(BACKDROP_SEED)/data
	$(BLENDER) -b --factory-startup --python ./tools/blender_build_scene.py -- $(BACKDROP_SEED)/data ./TREX/scene
	$(BLENDER) -b ./TREX/scene/trex_trail.blend --python ./tools/blender_natural_motion.py -- $(abspath $(BACKDROP_SEED))/trex_trail.blend
	mv $(BACKDROP_SEED)/trex_trail.blend ./TREX/scene/trex_trail.blend

trex_m68030_hires_backdrop: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_hires_bg.tos trex_dsp_backdrop
trex_m68030_hires_backdrop_run: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_hires_bg_run.tos trex_dsp_backdrop
trex_m68030_hires_backdrop_fbseq: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_hires_bg_fbseq.tos trex_dsp_backdrop

./TREX/m68030/build/trex_hires_bg.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin $(BACKDROP_ASSETS)
	$(VASM) $(BACKDROP_PAGES) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_DELTA_DSP -DTREX_BACKDROP -o $@ -L ./TREX/m68030/build/trex_hires_bg.lst

# Three-access probe (OPTIMIZATION.md 3.18): the measured trail build plus a
# stream consumer that reads pre-shaded 16-bit texels.  Diagnostic only; the
# picture is flat-lit.  direct_probe_enabled selects the loop per run.
.PHONY: trex_m68030_hires_backdrop_direct
trex_m68030_hires_backdrop_direct: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_hires_bg_direct.tos trex_dsp_backdrop

./TREX/m68030/build/trex_hires_bg_direct.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin $(BACKDROP_ASSETS)
	$(VASM) $(BACKDROP_PAGES) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_DELTA_DSP -DTREX_BACKDROP -DTREX_DIRECT_PROBE -o $@ -L ./TREX/m68030/build/trex_hires_bg_direct.lst

./TREX/m68030/trex_hires_bg_direct.tos: ./TREX/m68030/build/trex_hires_bg_direct.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_hires_bg_run.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin $(BACKDROP_ASSETS)
	$(VASM) $(BACKDROP_PAGES) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_DELTA_DSP -DTREX_BACKDROP -DTREX_RUN -o $@ -L ./TREX/m68030/build/trex_hires_bg_run.lst

./TREX/m68030/build/trex_hires_bg_fbseq.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin $(BACKDROP_ASSETS)
	$(VASM) $(BACKDROP_PAGES) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_FB_SEQUENCE -DTREX_BACKDROP -o $@ -L ./TREX/m68030/build/trex_hires_bg_fbseq.lst

./TREX/m68030/trex_hires_bg.tos ./TREX/m68030/trex_hires_bg_run.tos ./TREX/m68030/trex_hires_bg_fbseq.tos: ./TREX/m68030/%.tos: ./TREX/m68030/build/%.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# The same trail at 256x224 (OPTIMIZATION.md 6.6l): the TREX_HIRES pipeline
# on the default build's lo-res mode, from a model directory exported from a
# 256x224 scene (make model_export MODEL_BACKDROP=backdrop_256x224.bin). Both
# load TREXBGLO.LOD: HIRES=1 NOFOG=1 LORES=1.
BACKDROP_LORES_LOD=./TREX/dsp/build/trex_dsp-00001101sinl$(MODEL_ID)-$(DSPSRC_ID).lod
BACKDROP_LORES_ASSETS=$(MODEL_DIR)/backdrop_256x224.bin $(filter-out $(BACKDROP_BIN),$(BACKDROP_ASSETS))
.PHONY: trex_m68030_lores_backdrop trex_m68030_lores_backdrop_run trex_dsp_backdrop_lores
trex_dsp_backdrop_lores: create_dirs
	@$(MAKE) --no-print-directory SSIPROBE=0 WINPROBE=0 PIOBURST=0 PREPASSDIAG=0 OBJLIGHTS=1 PRELIGHT=1 PHASEPROBE=0 ORDERED=1 SPANSTREAM=1 HIRES=1 NOFOG=1 LORES=1 trex_dsp
	cp $(BACKDROP_LORES_LOD) ./TREX/m68030/TREXBGLO.LOD
trex_m68030_lores_backdrop: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_lores_bg.tos trex_dsp_backdrop_lores
trex_m68030_lores_backdrop_run: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_lores_bg_run.tos trex_dsp_backdrop_lores

./TREX/m68030/build/trex_lores_bg.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin $(BACKDROP_LORES_ASSETS)
	$(VASM) $(BACKDROP_PAGES) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_LORES -DTREX_DELTA_DSP -DTREX_BACKDROP -o $@ -L ./TREX/m68030/build/trex_lores_bg.lst

./TREX/m68030/build/trex_lores_bg_run.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin $(BACKDROP_LORES_ASSETS)
	$(VASM) $(BACKDROP_PAGES) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_HIRES -DTREX_LORES -DTREX_DELTA_DSP -DTREX_BACKDROP -DTREX_RUN -DTREX_INFO -o $@ -L ./TREX/m68030/build/trex_lores_bg_run.lst

./TREX/m68030/trex_lores_bg.tos ./TREX/m68030/trex_lores_bg_run.tos: ./TREX/m68030/%.tos: ./TREX/m68030/build/%.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_plain.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_PLAIN_ORDER -o $@ -L ./TREX/m68030/build/trex_plain.lst

./TREX/m68030/trex_plain.tos: ./TREX/m68030/build/trex_plain.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_legacy.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_LEGACY_OT -o $@ -L ./TREX/m68030/build/trex_legacy.lst

./TREX/m68030/trex_legacy.tos: ./TREX/m68030/build/trex_legacy.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Offset-stream consumer TIMING PROBE (OPTIMIZATION.md 3.16): the walker
# records spans and texel offsets, a minimal loop draws from them.  Built on
# the legacy pipeline; never ships.
.PHONY: trex_m68030_offset_probe
trex_m68030_offset_probe: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_offset.tos trex_dsp_legacy

./TREX/m68030/build/trex_offset.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_LEGACY_OT -DTREX_OFFSET_PROBE -o $@ -L ./TREX/m68030/build/trex_offset.lst

./TREX/m68030/trex_offset.tos: ./TREX/m68030/build/trex_offset.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Clear-overlap probe (OPTIMIZATION.md 2.5a): appends every frame's screen
# buffer to fbseq.res for tools/clear_overlap.py.  Diagnostic only, never timed.
.PHONY: trex_m68030_fbseq
trex_m68030_fbseq: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_fbseq.tos ./TREX/m68030/trex_dsp.lod

./TREX/m68030/build/trex_fbseq.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_FB_SEQUENCE -o $@ -L ./TREX/m68030/build/trex_fbseq.lst

./TREX/m68030/trex_fbseq.tos: ./TREX/m68030/build/trex_fbseq.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_framehash.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_FRAME_HASH -o $@ -L ./TREX/m68030/build/trex_framehash.lst

./TREX/m68030/trex_framehash.tos: ./TREX/m68030/build/trex_framehash.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_pio_cal.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_PIO_CAL -o $@ -L ./TREX/m68030/build/trex_pio_cal.lst

./TREX/m68030/trex_pio_cal.tos: ./TREX/m68030/build/trex_pio_cal.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_ssi_shadow.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_dma.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_SSI_SHADOW -o $@ -L ./TREX/m68030/build/trex_ssi_shadow.lst

./TREX/m68030/trex_ssi_shadow.tos: ./TREX/m68030/build/trex_ssi_shadow.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_ssi_rows.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_dma.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_SSI_ROWS -o $@ -L ./TREX/m68030/build/trex_ssi_rows.lst

./TREX/m68030/trex_ssi_rows.tos: ./TREX/m68030/build/trex_ssi_rows.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_ssi_hatari.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_dma.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_SSI_ROWS -DTREX_SSI_HATARI -o $@ -L ./TREX/m68030/build/trex_ssi_hatari.lst

./TREX/m68030/trex_ssi_hatari.tos: ./TREX/m68030/build/trex_ssi_hatari.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/TREXSSI.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_dma.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) ./TREX/m68030/trex_m68030.s -quiet -Felf -m68030 -DTREX_RUN -DTREX_FPS -DTREX_SSI_ROWS -DTREX_SSI_HATARI -DTREX_SSI_LOOPBACK -o $@ -L ./TREX/m68030/build/TREXSSI.lst

./TREX/m68030/TREXSSI.TOS: ./TREX/m68030/build/TREXSSI.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# The loopback host walks the Ordering Table, so it is a legacy host and needs
# the ORDERED=0 image under its own name.
./TREX/m68030/TREXSSI.LOD: trex_dsp_legacy
	cp $(LEGACY_LOD) $@

./TREX/m68030/trex_m68030.tos: ./TREX/m68030/build/trex_m68030.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Viewing build: -DTREX_RUN zeroes stats_flush_enabled and
# framebuffer_dump_enabled, so the frame loop performs no GEMDOS writes.
#
# NOT layout-identical, and this comment used to claim it was.  The two flags
# do assemble the same dc.l on both branches, but TREX_RUN ALSO drops the
# `bsr trex_write_render_stats` from trex_shutdown, and that shifts the text
# after it: cmp -l between TREX.TOS and the same source built without
# TREX_RUN reports 3,681 differing bytes in a 9,948-byte text section, mostly
# address operands moved by two.  Section 2 of OPTIMIZATION.md records eight
# bytes of text moving the rasterizer 28.1 ms, so timings must NOT be carried
# across this flag.
#
# To time a build whose shipping form defines TREX_RUN, patch the flag byte in
# the linked binary instead -- one byte, layout-identical by construction.
# OPTIMIZATION.md 2.4e does exactly that for the release and gives the offsets.
./TREX/m68030/build/trex_run.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_RUN -o $@ -L ./TREX/m68030/build/trex_run.lst

./TREX/m68030/trex_run.tos: ./TREX/m68030/build/trex_run.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_prepass.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_PREPASS -o $@ -L ./TREX/m68030/build/trex_prepass.lst

./TREX/m68030/trex_prepass.tos: ./TREX/m68030/build/trex_prepass.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_phase.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_PHASEPROBE -o $@ -L ./TREX/m68030/build/trex_phase.lst

./TREX/m68030/trex_phase.tos: ./TREX/m68030/build/trex_phase.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/trex_prepass_run.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_PREPASS -DTREX_RUN -o $@ -L ./TREX/m68030/build/trex_prepass_run.lst

./TREX/m68030/trex_prepass_run.tos: ./TREX/m68030/build/trex_prepass_run.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# TREX_FPS draws the NN.NN fps overlay in the render window's top-left corner.
# It is on the release target ONLY: it writes into the framebuffer, so any
# binary whose output is compared or dumped (trex_prepass*, the fb.res capture
# path, the span validator) must stay without it.
./TREX/m68030/build/TREX.o: ./TREX/m68030/trex_m68030.s ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_RUN -DTREX_RELEASE -DTREX_FPS -DTREX_INFO -o $@ -L ./TREX/m68030/build/TREX.lst

./TREX/m68030/TREXOLD.TOS: ./TREX/m68030/build/TREX.o ./TREX/m68030/build/ssi_dma4.o ./TREX/m68030/TREX.LOD
	$(VLINK) ./TREX/m68030/build/TREX.o ./TREX/m68030/build/ssi_dma4.o -tos-fastload -b ataritos -s -e start -o $@

PS1_DEPS=./TREX/ps1/ps1_demo.s $(filter-out ./TREX/ps1/ps1_demo.s,$(wildcard ./TREX/ps1/*.s)) ./TREX/ps1/ps1_data.bin ./TREX/ps1/ps1_data.i ./TREX/ps1/ps1_dsp.bin ./src/gemdos.s ./src/xbios.s $(wildcard ./TREX/textures/*.tim)
PS1_VASM=$(VASM) ./TREX/ps1/ps1_demo.s -quiet -Felf -m68030 -I. -ITREX/ps1 -ITREX/textures
./TREX/m68030/build/ps1_demo.o: $(PS1_DEPS)
	$(PS1_VASM) -o $@ -L ./TREX/m68030/build/ps1_demo.lst

./TREX/m68030/TREX.TOS: ./TREX/m68030/build/ps1_demo.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/TREX.SND: ./TREX/ps1/TREX.SND
	cp $< $@

PS1_BENCH=330
.PHONY: ps1_bench_object
ps1_bench_object: create_dirs $(PS1_DEPS)
	$(PS1_VASM) -DPS1_BENCH=$(PS1_BENCH) $(if $(PS1_DUMP),-DPS1_DUMP) -o ./TREX/m68030/build/ps1_bench.o -L ./TREX/m68030/build/ps1_bench.lst
./TREX/m68030/trex_ps1_bench.tos: ps1_bench_object ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) ./TREX/m68030/build/ps1_bench.o ./TREX/m68030/build/ssi_dma4.o -tos-fastload -b ataritos -s -e start -o $@

# The demo's DSP program, turned into the image the host uploads.  Assembled
# apart from trex_dsp, in its own directory; a failed step leaves ps1.lod empty.
# model.inc holds the sizes of the model.
# $(call assemble_ps1,directory,model.inc)
define assemble_ps1
mkdir -p $(1) && \
		cp ./TREX/ps1/ps1_dsp.asm $(1)/ps1.asm && \
		cp ./TREX/ps1/manta_dsp.asm $(1)/manta.asm && \
		cp ./TREX/ps1/ridge_dsp.asm $(1)/ridge.asm && \
		{ [ $(2) -ef $(1)/model.inc ] || cp $(2) $(1)/model.inc; } && \
		cp ./src/ioequ.inc ./tools/asm56k/ASM56000.EXE ./tools/asm56k/CLDLOD.EXE ./tools/asm56k/DOS4GW.EXE $(1)/ && \
		printf 'ASM56000.EXE -q -a -bps1.cld -z -lps1.lst ps1.asm > asm.txt\r\nCLDLOD.EXE ps1.cld > ps1.lod\r\nexit\r\n' > $(1)/BUILD.BAT && \
		SDL_VIDEODRIVER=dummy "$(DOSBOX)" $(DOSBOX_FLAGS) -exit $(1)/BUILD.BAT && \
		cat $(1)/[Aa][Ss][Mm].[Tt][Xx][Tt]
endef
PS1_DSP_BUILD=./TREX/dsp/build/ps1
# $(call ps1_dsp_image,directory,model.inc,.i file,room for the program below)
define ps1_dsp_image
	@if ! command -v "$(DOSBOX)" >/dev/null 2>&1; then \
		echo "DOSBOX ($(DOSBOX)) not found - keeping the checked-in $@"; \
		touch $@; \
	else \
		$(call assemble_ps1,$(1),$(2)) && \
		python3 ./tools/make_ps1_demo.py dsp $(1)/[Pp][Ss]1.[Ll][Oo][Dd] $@ $(3) $(4); \
	fi
endef
PS1_DSP_DEPS=./TREX/ps1/ps1_dsp.asm ./src/ioequ.inc ./tools/make_ps1_demo.py
./TREX/ps1/ps1_dsp.bin: $(PS1_DSP_DEPS) ./TREX/ps1/model.inc
	$(call ps1_dsp_image,$(PS1_DSP_BUILD),./TREX/ps1/model.inc,./TREX/ps1/ps1_dsp.i)
./TREX/ps1/ps1_dsp640.bin: $(PS1_DSP_DEPS) ./TREX/ps1/model640.inc
	$(call ps1_dsp_image,$(PS1_DSP_BUILD)640,./TREX/ps1/model640.inc,./TREX/ps1/ps1_dsp640.i,0x800)

# The same demo with the original's 640 columns, for an RGB monitor or a TV:
# TREXHI.TOS is the show, TREXTOUR.TOS goes on as a tour, two minutes in all (tour.s).
PS1_HI_DEPS=$(PS1_DEPS) ./TREX/ps1/ps1_dsp640.bin
./TREX/m68030/build/ps1_hires.o: $(PS1_HI_DEPS)
	$(PS1_VASM) -DHIRES -o $@ -L ./TREX/m68030/build/ps1_hires.lst
./TREX/m68030/build/ps1_tour.o: $(PS1_HI_DEPS)
	$(PS1_VASM) -DHIRES -DSHOW -o $@ -L ./TREX/m68030/build/ps1_tour.lst
./TREX/m68030/TREXHI.TOS: ./TREX/m68030/build/ps1_hires.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@
./TREX/m68030/TREXTOUR.TOS: ./TREX/m68030/build/ps1_tour.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@
trex_release_hires: create_dirs $(VASM) $(VLINK) ./TREX/m68030/TREXHI.TOS ./TREX/m68030/TREXTOUR.TOS ./TREX/m68030/TREX.SND
# For tests on a Falcon: TREXHI.TOS with a display window that follows the model
# (window640.s, OPTIMIZATION.md section 1.7); V switches it.  Measured with
# trex_ps1_hires_bench and PS1_WINDOW=0 (rows and columns), 1 (rows) or 2 (all).
.PHONY: trex_hires_window
trex_hires_window: create_dirs $(VASM) $(VLINK) ./TREX/m68030/TREXHIW.TOS ./TREX/m68030/TREX.SND
./TREX/m68030/build/ps1_window.o: $(PS1_HI_DEPS)
	$(PS1_VASM) -DHIRES -DWINDOWED -o $@ -L ./TREX/m68030/build/ps1_window.lst
./TREX/m68030/TREXHIW.TOS: ./TREX/m68030/build/ps1_window.o ./TREX/m68030/build/ssi_dma4.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@
trex_ps1_hires_bench: create_dirs $(VASM) $(VLINK) $(PS1_HI_DEPS) ./TREX/m68030/build/ssi_dma4.o
	$(PS1_VASM) -DHIRES $(if $(PS1_WINDOW),-DWINDOWED -DWINDOW_MODE=$(PS1_WINDOW)) -DPS1_BENCH=$(PS1_BENCH) $(if $(PS1_DUMP),-DPS1_DUMP) -o ./TREX/m68030/build/ps1_hires_bench.o -L ./TREX/m68030/build/ps1_hires_bench.lst
	$(VLINK) ./TREX/m68030/build/ps1_hires_bench.o ./TREX/m68030/build/ssi_dma4.o -tos-fastload -b ataritos -s -e start -o ./TREX/m68030/trex_ps1_hires_bench.tos

# The torus whose textures lie in the DSP, 16 colours each, and come to the 68030 as
# code (OPTIMIZATION.md section 3.23).  Needs nothing but this repository and DOSBOX;
# everything it makes goes to the git-ignored TREX/torus/build.
#   make torus                         TORUS.TOS; any Falcon, RGB or VGA
#   make TORUS_FACES="24 12" torus     faces along the ring (a multiple of 4, at least
#                                      12) and around the tube (even, at least 8)
#   make TORUS_STREAM=pairs torus      send offsets into resident code and pairs of palette indices
#   make TORUS_TEXTURE=blocks torus    bricks, planks, steel and tiles instead of lava
#   make HATARI=... torus_run          TORUS.TOS on an emulated Falcon with 4 MB
#   make HATARI=... torus_test         its pictures against the model, and its speed
# The interceptor uses the same DSP renderer with its own mesh and row bounds.
.PHONY: spaceship spaceship_run spaceship_test
spaceship spaceship_run spaceship_test:
	$(MAKE) TORUS_DIR=./TREX/torus/build/ship TORUS_FACES="36 20" TORUS_STREAM=pairs TORUS_TEXTURE=ship $(subst spaceship,torus,$@)
	@cp ./TREX/torus/build/ship/TORUS.TOS ./TREX/torus/build/SHIP.TOS
# The same with 640x240 pixels, RGB or TV only: SHIPHI.TOS
.PHONY: spaceship_hires spaceship_hires_run spaceship_hires_test
spaceship_hires spaceship_hires_run spaceship_hires_test:
	$(MAKE) TORUS_DIR=./TREX/torus/build/ship_hires TORUS_FACES="36 20" TORUS_STREAM=pairs TORUS_TEXTURE=ship TORUS_WIDTH=640 $(subst spaceship_hires,torus,$@)
	@cp ./TREX/torus/build/ship_hires/TORUS.TOS ./TREX/torus/build/SHIPHI.TOS

# The X-wing of FILM=chase on the interceptor's flight: XWING.TOS and, with 640x240 pixels,
# XWINGHI.TOS. Its mesh and page are a game's: blender/swbf/space/xwing_fine.obj and .png
# from tools/blender_film_ship.py, not in this repository.
.PHONY: xwing xwing_run xwing_test xwing_hires xwing_hires_run xwing_hires_test
xwing xwing_run xwing_test:
	$(MAKE) TORUS_DIR=./TREX/torus/build/xwing TORUS_FACES="36 20" TORUS_STREAM=pairs TORUS_TEXTURE=xwing $(subst xwing,torus,$@)
	@cp ./TREX/torus/build/xwing/TORUS.TOS ./TREX/torus/build/XWING.TOS
xwing_hires xwing_hires_run xwing_hires_test:
	$(MAKE) TORUS_DIR=./TREX/torus/build/xwing_hires TORUS_FACES="36 20" TORUS_STREAM=pairs TORUS_TEXTURE=xwing TORUS_WIDTH=640 $(subst xwing_hires,torus,$@)
	@cp ./TREX/torus/build/xwing_hires/TORUS.TOS ./TREX/torus/build/XWINGHI.TOS

# The X-wing dodges asteroids in one endless take, with a camera that moves and pans before the chase's
# sky: ASTEROID.TOS, 256x240, RGB or VGA, 4 MB. Needs the same two local files. With blender/intro/falcon030.png
# (local, too; see tools/intro_picture.py) it begins with that picture.
#   make DOSBOX=... asteroids               build it
#   make HATARI=... asteroids_run           on an emulated Falcon
#   make HATARI=... asteroids_test          its pictures against the model, and its speed
# asteroids_hires (_run, _test) is ASTERHI.TOS, the same film with 640x240 pixels, RGB or TV.
ASTEROIDS=./TREX/torus/build/asteroids
ASTEROIDS_WIDTH=256
ASTEROIDS_TOS=ASTEROID.TOS
ASTEROIDS_VASM=$(VASM) ./TREX/torus/asteroids.s -quiet -Felf -m68030 -I. -I$(ASTEROIDS)
.PHONY: asteroids asteroids_run asteroids_test asteroids_hires asteroids_hires_run asteroids_hires_test
asteroids_hires asteroids_hires_run asteroids_hires_test:
	$(MAKE) ASTEROIDS=./TREX/torus/build/asteroids_hires ASTEROIDS_WIDTH=640 ASTEROIDS_TOS=ASTERHI.TOS $(subst _hires,,$@)
asteroids: create_dirs $(VASM) $(VLINK) $(ASTEROIDS)/TORUS.TOS
	@cp $(ASTEROIDS)/TORUS.TOS ./TREX/torus/build/$(ASTEROIDS_TOS)
$(ASTEROIDS)/torus_data.i: ./tools/make_asteroid_demo.py ./tools/asteroids.py ./tools/chase_sky.py ./tools/make_torus_demo.py ./tools/spaceship.py ./tools/xwing.py ./tools/nebula.py ./tools/intro_picture.py $(wildcard ./blender/swbf/space/xwing_fine.*) $(wildcard ./blender/intro/falcon030.png)
	mkdir -p $(ASTEROIDS)/dsp
	python3 ./tools/make_asteroid_demo.py data $(ASTEROIDS) $(ASTEROIDS_WIDTH)
$(ASTEROIDS)/torus_dsp.bin: ./TREX/torus/asteroids_dsp.asm ./src/ioequ.inc $(ASTEROIDS)/torus_data.i
	cp ./TREX/torus/asteroids_dsp.asm $(ASTEROIDS)/dsp/torus.asm
	cp $(ASTEROIDS)/torus.inc ./src/ioequ.inc ./tools/asm56k/ASM56000.EXE ./tools/asm56k/CLDLOD.EXE ./tools/asm56k/DOS4GW.EXE $(ASTEROIDS)/dsp/
	printf 'ASM56000.EXE -q -a -btorus.cld -z -ltorus.lst torus.asm > asm.txt\r\nCLDLOD.EXE torus.cld > torus.lod\r\nexit\r\n' > $(ASTEROIDS)/dsp/BUILD.BAT
	SDL_VIDEODRIVER=dummy "$(DOSBOX)" $(DOSBOX_FLAGS) -exit $(ASTEROIDS)/dsp/BUILD.BAT
	cat $(ASTEROIDS)/dsp/[Aa][Ss][Mm].[Tt][Xx][Tt]
	python3 ./tools/make_asteroid_demo.py dsp $(ASTEROIDS)/dsp/[Tt][Oo][Rr][Uu][Ss].[Ll][Oo][Dd] $(ASTEROIDS)
$(ASTEROIDS)/TORUS.TOS: ./TREX/torus/asteroids.s $(ASTEROIDS)/torus_dsp.bin ./src/xbios.s ./TREX/m68030/build/ssi_dma4.o
	$(ASTEROIDS_VASM) -o $(ASTEROIDS)/torus.o -L $(ASTEROIDS)/torus.lst
	$(call TORUS_LINK,$(ASTEROIDS)/torus.o,$@)
asteroids_run: asteroids
	cd $(ASTEROIDS) && "$(abspath $(HATARI))" $(TORUS_HATARI) --harddrive . --auto 'C:\TORUS.TOS'
asteroids_test: asteroids
	mkdir -p $(ASTEROIDS)/check $(ASTEROIDS)/bench
	$(ASTEROIDS_VASM) -DBENCH=120 -DCHECK=10 -DFLY_STEP=CHECK_TICKS -o $(ASTEROIDS)/check/torus.o
	$(call TORUS_LINK,$(ASTEROIDS)/check/torus.o,$(ASTEROIDS)/check/TORUS.TOS)
	$(ASTEROIDS_VASM) -DBENCH=128 -DFLY_STEP=BENCH_TICKS -o $(ASTEROIDS)/bench/torus.o
	$(call TORUS_LINK,$(ASTEROIDS)/bench/torus.o,$(ASTEROIDS)/bench/TORUS.TOS)
	python3 ./tools/make_asteroid_demo.py test $(ASTEROIDS) "$(abspath $(HATARI))" $(TORUS_HATARI)

TORUS_FACES=36 20
TORUS_TEXTURE=lava
TORUS_STREAM=native
TORUS_WIDTH=256
TORUS_DIR=./TREX/torus/build
TORUS_DEPS=./TREX/torus/torus.s $(TORUS_DIR)/torus_data.i $(TORUS_DIR)/torus_dsp.bin ./src/xbios.s
TORUS_VASM=$(VASM) ./TREX/torus/torus.s -quiet -Felf -m68030 -I. -I$(TORUS_DIR)
TORUS_LINK=$(VLINK) $(1) ./TREX/m68030/build/ssi_dma4.o -tos-fastload -b ataritos -s -e start -o $(2)
.PHONY: torus torus_run torus_test torus_faces
torus: create_dirs $(VASM) $(VLINK) $(TORUS_DIR)/TORUS.TOS
torus_faces:
	@mkdir -p $(TORUS_DIR); echo "$(TORUS_FACES) $(TORUS_TEXTURE) $(TORUS_STREAM) $(TORUS_WIDTH)" | cmp -s - $(TORUS_DIR)/faces.stamp || echo "$(TORUS_FACES) $(TORUS_TEXTURE) $(TORUS_STREAM) $(TORUS_WIDTH)" > $(TORUS_DIR)/faces.stamp
$(TORUS_DIR)/faces.stamp: torus_faces ;
$(TORUS_DIR)/torus_data.i: ./tools/make_torus_demo.py ./tools/spaceship.py ./tools/xwing.py ./tools/nebula.py $(TORUS_DIR)/faces.stamp $(if $(filter xwing,$(TORUS_TEXTURE)),$(wildcard ./blender/swbf/space/xwing_fine.*))
	python3 ./tools/make_torus_demo.py data $(TORUS_DIR) $(TORUS_FACES) $(TORUS_TEXTURE) $(TORUS_STREAM) $(TORUS_WIDTH)
$(TORUS_DIR)/torus_dsp.bin: ./TREX/torus/torus_dsp.asm ./src/ioequ.inc $(TORUS_DIR)/torus_data.i
	mkdir -p $(TORUS_DIR)/dsp
	cp ./TREX/torus/torus_dsp.asm $(TORUS_DIR)/dsp/torus.asm
	cp $(TORUS_DIR)/torus.inc ./src/ioequ.inc ./tools/asm56k/ASM56000.EXE ./tools/asm56k/CLDLOD.EXE ./tools/asm56k/DOS4GW.EXE $(TORUS_DIR)/dsp/
	printf 'ASM56000.EXE -q -a -btorus.cld -z -ltorus.lst torus.asm > asm.txt\r\nCLDLOD.EXE torus.cld > torus.lod\r\nexit\r\n' > $(TORUS_DIR)/dsp/BUILD.BAT
	SDL_VIDEODRIVER=dummy "$(DOSBOX)" $(DOSBOX_FLAGS) -exit $(TORUS_DIR)/dsp/BUILD.BAT
	cat $(TORUS_DIR)/dsp/[Aa][Ss][Mm].[Tt][Xx][Tt]
	python3 ./tools/make_torus_demo.py dsp $(TORUS_DIR)/dsp/[Tt][Oo][Rr][Uu][Ss].[Ll][Oo][Dd] $(TORUS_DIR)
$(TORUS_DIR)/TORUS.TOS: $(TORUS_DEPS) ./TREX/m68030/build/ssi_dma4.o
	$(TORUS_VASM) -o $(TORUS_DIR)/torus.o -L $(TORUS_DIR)/torus.lst
	$(call TORUS_LINK,$(TORUS_DIR)/torus.o,$@)
TORUS_HATARI=--machine falcon --cpulevel 3 --cpuclock 16 --cpu-exact true --mmu false --data-cache true --videl-contention true --dsp emu --memsize 4 --ttram 0 --monitor rgb --tos "$(abspath $(TOS402))" --fast-boot true --patch-tos true --confirm-quit off
torus_run: torus
	cd $(TORUS_DIR) && "$(abspath $(HATARI))" $(TORUS_HATARI) --harddrive . --auto 'C:\TORUS.TOS'
# Check eight pages across the flight or torus spin. Time the same full-size
# rotation on both meshes without writing any screenshots.
torus_test: torus
	mkdir -p $(TORUS_DIR)/check $(TORUS_DIR)/bench
	$(TORUS_VASM) -DBENCH=120 -DCHECK=17 $(if $(filter ship xwing,$(TORUS_TEXTURE)),-DFLY_STEP=CHECK_TICKS) -o $(TORUS_DIR)/check/torus.o
	$(call TORUS_LINK,$(TORUS_DIR)/check/torus.o,$(TORUS_DIR)/check/TORUS.TOS)
	$(TORUS_VASM) -DBENCH=128 -o $(TORUS_DIR)/bench/torus.o
	$(call TORUS_LINK,$(TORUS_DIR)/bench/torus.o,$(TORUS_DIR)/bench/TORUS.TOS)
	python3 ./tools/make_torus_demo.py test $(TORUS_DIR) 17 "$(abspath $(HATARI))" $(TORUS_HATARI)

# Films on the same renderer, OPTIMIZATION.md section 1.6: FILM=hoth (two
# walkers, 256x176), hoth_hires (one, 640x312), destroyer (640x256), chase
# (256x136), chase_hires (640x256, needs 14 MB), frost (256x136), keep (a castle's
# rooms, 256x200, all of it polygons: a benchmark; keep_lit has the light painted into
# its textures and needs 14 MB) or church (a slow flight through one, 256x176, needs
# 14 MB; church_hires, 640x216, takes five minutes and also leads behind the pillars).  The chases and
# frost are no films but make themselves up as they go, never the same way twice:
# FILM_FLAGS=-DLIVE_SEED=n for one again.  chase has the game's sounds if they are there
# (-DSILENT: without); COCKPITS=0: without the pilots' views.  frost, keep and church need nothing but this repository; the
# others are made of local game data (docs/asset-conversion.md).  So everything goes to
# the git-ignored blender/films/$(FILM), and DOSBOX is needed.
# manta is no film but the other animal demo of the T-Rex's disc (section 1.5b, 256x240, 4 MB):
# PS1_DISC=image of Demo One (1995) with 2352-byte sectors.
# ridge is Ridge Racer's self-running drive (section 1.5c, 256x240, 14 MB): RIDGE_RUN=directory of a run of
# the original that docs/ridge-racer.md tells how to record.
# derby, light, loaded, nba, toshinden and wipeout are the other demos of the T-Rex's disc as shows (section 1.5d, 256x240), tr1, tr2 and tr3
# the three Tomb Raiders of another disc, crash, groove, gt, kula, medievil, spyro, tekken and tombi the other demos of Demo One, Version 7:
# SHOW_RUNS=directory with a run of each, which docs/demo-one.md tells how to record.
# The number after a film's directory is its pictures a second; for keep and church only the rate
# they are tried at, then each picture gets the time it takes.
#   make DOSBOX=... FILM=chase film        FILM.TOS
#   make DOSBOX=... FILM=chase film_bench  FILMBNCH.TOS: FILM_PICTURES unpaced
#   make HATARI=... FILM=chase film_run    FILM.TOS on an emulated Falcon with
#                                          4 MB, or 14 for chase_hires, keep_lit, church, church_hires
FILM=chase
FILM_DIR=./blender/films/$(FILM)
FILM_PICTURES=300
FILM_FLAGS=
FILM_BENCH_FLAGS=-DLIVE_SEED=1
FILM_MONITOR=rgb
PS1_DISC=./assets/MAIN.img
RIDGE_RUN=./blender/films/ridge-run
FILM_TABLES_hoth=./tools/make_hoth_film.py ./blender/swbf/whiteout-film/model $(FILM_DIR) 12.5
FILM_TABLES_hoth_hires=./tools/make_hoth_film.py ./blender/swbf/whiteout-film-hi/model $(FILM_DIR) 8.3333333
FILM_TABLES_chase=./tools/make_chase_film.py $(if $(filter 0,$(COCKPITS)),,--cockpits) ./blender/swbf $(FILM_DIR)
FILM_TABLES_chase_hires=./tools/make_chase_film.py --hires ./blender/swbf $(FILM_DIR)
FILM_MEMORY_chase_hires=14
FILM_TABLES_frost=./tools/make_frost_film.py $(FILM_DIR)
FILM_TABLES_keep=./tools/make_keep_film.py $(FILM_DIR) 6.25
FILM_TABLES_keep_lit=./tools/make_keep_film.py --lit $(FILM_DIR) 6.25
FILM_MEMORY_keep_lit=14
FILM_TABLES_church=./tools/make_church_film.py $(FILM_DIR) 6.25
FILM_MEMORY_church=14
FILM_TABLES_church_hires=./tools/make_church_film.py --hires $(FILM_DIR) 2
FILM_MEMORY_church_hires=14
FILM_TABLES_destroyer=./tools/make_destroyer_film.py ./blender/swbf $(FILM_DIR) 8.3333333
FILM_TABLES_manta=./tools/make_manta_demo.py $(PS1_DISC) $(FILM_DIR)
FILM_ROOM_manta=0x7aa 0x4000
FILM_ROOM_ridge=0x82a
FILM_TABLES_ridge=./tools/make_ridge_demo.py $(RIDGE_RUN) $(FILM_DIR)
FILM_MEMORY_ridge=14
SHOW_RUNS=./blender/films/demoone/run
SHOWS=derby light loaded nba toshinden wipeout tr1 tr2 tr3 crash groove gt kula medievil spyro tekken tombi
$(foreach show,$(SHOWS),$(eval FILM_TABLES_$(show)=./tools/make_show_demo.py $(show) $(SHOW_RUNS)/$(show) $(FILM_DIR)))
$(foreach show,$(SHOWS),$(eval FILM_ROOM_$(show)=0x82a))
$(foreach show,$(SHOWS),$(eval FILM_MEMORY_$(show)=14))
# The start page's text is per film (TREX/ps1/film_info.s); FILM_INFO_$(FILM) where two share one.
FILM_INFO_chase_hires=chase
FILM_VASM=$(VASM) ./TREX/ps1/ps1_demo.s -quiet -Felf -m68030 -I. -I$(FILM_DIR) -ITREX/ps1 -DSCENE -DINFO_$(or $(FILM_INFO_$(FILM)),$(FILM)) $(FILM_FLAGS)
.PHONY: film_data
film_data: create_dirs $(VASM) $(VLINK) ./TREX/m68030/build/ssi_dma4.o
	@test -n "$(FILM_TABLES_$(FILM))" || { echo "FILM is frost, keep, keep_lit, church, church_hires, hoth, hoth_hires, chase, chase_hires, destroyer, manta, ridge, derby, light, loaded, nba, toshinden, wipeout, tr1, tr2, tr3, crash, groove, gt, kula, medievil, spyro, tekken or tombi"; exit 1; }
	mkdir -p $(FILM_DIR)
	python3 $(FILM_TABLES_$(FILM))
	$(call assemble_ps1,$(FILM_DIR),$(FILM_DIR)/model.inc)
	python3 ./tools/make_ps1_demo.py dsp $(FILM_DIR)/[Pp][Ss]1.[Ll][Oo][Dd] $(FILM_DIR)/scene_dsp.bin $(FILM_DIR)/scene_dsp.i $(FILM_ROOM_$(FILM))
film: film_data
	$(FILM_VASM) -o $(FILM_DIR)/film.o -L $(FILM_DIR)/film.lst
	$(VLINK) $(FILM_DIR)/film.o ./TREX/m68030/build/ssi_dma4.o -tos-fastload -b ataritos -s -e start -o $(FILM_DIR)/FILM.TOS
film_bench: film_data
	$(FILM_VASM) $(FILM_BENCH_FLAGS) -DPS1_BENCH=$(FILM_PICTURES) -o $(FILM_DIR)/bench.o -L $(FILM_DIR)/bench.lst
	$(VLINK) $(FILM_DIR)/bench.o ./TREX/m68030/build/ssi_dma4.o -tos-fastload -b ataritos -s -e start -o $(FILM_DIR)/FILMBNCH.TOS
film_run:
	@test -s $(FILM_DIR)/FILM.TOS || { echo "Build it first: make FILM=$(FILM) film"; exit 1; }
	cd $(FILM_DIR) && "$(abspath $(HATARI))" --machine falcon --cpulevel 3 --cpuclock 16 --cpu-exact true --mmu false --videl-contention true --dsp emu --memsize $(or $(FILM_MEMORY_$(FILM)),4) --ttram 0 --monitor $(FILM_MONITOR) --tos "$(abspath $(TOS402))" --fast-boot true --patch-tos true --confirm-quit off --harddrive . --auto 'C:\FILM.TOS'

# The old release's DSP image, named for a self-contained Falcon directory.
./TREX/m68030/TREX.LOD: ./TREX/dsp/trex_dsp.lod
	cp $< $@

# The DSP program is assembled by DOS tools under DOSBox.  trex_dsp.lod is
# checked in so the M68030 side builds without that toolchain: when DOSBOX is
# not available this rule keeps the committed file instead of failing, which
# also stops a plain checkout (which makes the .asm look newer) from breaking
# `make trex_m68030`.  Rebuild the DSP explicitly with
#   make DOSBOX=/path/to/DOSBox trex_dsp
$(DSPVARIANT): ./TREX/dsp/trex_dsp.asm ./TREX/dsp/ssi_pkt.asm ./TREX/dsp/ssi_crc.i ./TREX/dsp/BUILD.BAT ./src/ioequ.inc ./tools/asm56k/ASM56000.EXE ./tools/asm56k/CLDLOD.EXE ./tools/asm56k/DOS4GW.EXE $(DSPCONF_STAMP)
	@command -v $(DOSBOX) >/dev/null 2>&1 || { \
		echo "DOSBOX ($(DOSBOX)) not found - cannot assemble configuration $(DSPCONF_ID)"; \
		echo "  install DOSBox, or pass DOSBOX=/path/to/DOSBox"; exit 1; }
	@rm -f ./TREX/dsp/build/trex_dsp-$(DSPCONF_ID)-*.lod
	@cp ./TREX/dsp/trex_dsp.asm ./TREX/dsp/ssi_pkt.asm ./TREX/dsp/ssi_crc.i ./TREX/dsp/BUILD.BAT ./src/ioequ.inc ./tools/asm56k/ASM56000.EXE ./tools/asm56k/CLDLOD.EXE ./tools/asm56k/DOS4GW.EXE ./TREX/dsp/build/
	@SDL_VIDEODRIVER=dummy $(DOSBOX) $(DOSBOX_FLAGS) -exit ./TREX/dsp/build/BUILD.BAT
	@[ -s ./TREX/dsp/build/trex_dsp.lod ] || { \
		echo "ERROR: assembly of configuration $(DSPCONF_ID) produced no image"; exit 1; }
	@cp ./TREX/dsp/build/trex_dsp.lod $@

# The tracked default image.  Its rule exists so an edit to the DSP source
# rebuilds it on the way to a host target, and so a checkout without the DOS
# toolchain keeps the committed file rather than failing -- that is why the
# .lod is committed at all.
./TREX/dsp/trex_dsp.lod: ./TREX/dsp/trex_dsp.asm ./TREX/dsp/ssi_pkt.asm ./TREX/dsp/ssi_crc.i ./TREX/dsp/BUILD.BAT ./src/ioequ.inc ./tools/asm56k/ASM56000.EXE ./tools/asm56k/CLDLOD.EXE ./tools/asm56k/DOS4GW.EXE $(DSPCONF_STAMP)
	@if ! command -v $(DOSBOX) >/dev/null 2>&1; then \
		echo "DOSBOX ($(DOSBOX)) not found - keeping the checked-in $@"; \
		echo "  rebuild with: make DOSBOX=/path/to/DOSBox trex_dsp"; \
		[ -s $@ ] && touch $@; \
	elif [ "$(DSPCONF_ID)" != "$(DSPCONF_DEFAULT_ID)" ]; then \
		echo "configuration $(DSPCONF_ID) is not the default - $@ left untouched"; \
		echo "  build it with: make SSIPROBE=.. trex_dsp   (writes $(DSPVARIANT))"; \
		touch $@; \
	else \
		$(MAKE) --no-print-directory $(DSPVARIANT) && cp $(DSPVARIANT) $@; \
	fi
	@[ -s $@ ] || { echo "ERROR: $@ is missing or EMPTY -- restore it" \
		"(git checkout -- $@) before any DSP-dependent run: TOS" \
		"Dsp_LoadProg reads its size via Fsfirst, calls Malloc(0) and" \
		"fails with -1, leaving every run silently DSP-less."; exit 1; }

./TREX/m68030/trex_dsp.lod: ./TREX/dsp/trex_dsp.lod
	@[ -s $< ] || { echo "ERROR: $< is empty, refusing to copy"; exit 1; }
	cp $< $@

# Real recipe commands, not $(shell ...): $(shell ...) is a make FUNCTION
# and is evaluated while make reads/expands the makefile, not when the
# recipe actually runs -- so the old version of this target deleted files
# even under `make -n` (dry run), which is supposed to only print what would
# happen (verified: it emptied files under -n). Plain recipe lines below are
# ordinary shell commands and respect -n like every other rule in this file.
#
# TREX/dsp/trex_dsp.lod is deliberately NOT removed here. It is checked into
# git and rebuilding it needs DOSBox plus the DOS-era assembler in
# tools/asm56k, which most checkouts will not have (see the rule for it
# above); deleting it here would strand anyone without DOSBox. Everything
# else below is cheaply regenerable with only node, or is copied
# from that file by the build.
clean:
	rm -f ./TREX/m68030/trex_pipe.tos ./TREX/m68030/trex_pipe_hash.tos
	rm -f ./TREX/m68030/trex_offset.tos ./TREX/m68030/build/trex_offset.o ./TREX/m68030/build/trex_offset.lst
	rm -f ./TREX/m68030/trex_plain.tos ./TREX/m68030/TREXORDR.LOD ./TREX/m68030/build/trex_plain.o ./TREX/m68030/build/trex_plain.lst ./TREX/m68030/build/ssi_dma4.o ./TREX/m68030/build/ssi_dma4.lst
	rm -f ./TREX/m68030/trex_legacy.tos ./TREX/m68030/TREXLEGA.LOD ./TREX/m68030/build/trex_legacy.o ./TREX/m68030/build/trex_legacy.lst
	rm -f ./TREX/m68030/trex_stream.tos ./TREX/m68030/build/trex_stream.o ./TREX/m68030/build/trex_stream.lst
	rm -f ./TREX/m68030/trex_prestep.tos ./TREX/m68030/build/trex_prestep.o ./TREX/m68030/build/trex_prestep.lst
	rm -f ./TREX/m68030/trex_pipe_nocrc.tos ./TREX/m68030/build/trex_pipe_nocrc.o ./TREX/m68030/build/trex_pipe_nocrc.lst
	rm -f ./TREX/m68030/build/trex_pipe.o ./TREX/m68030/build/trex_pipe.lst
	rm -f ./TREX/m68030/build/trex_pipe_hash.o ./TREX/m68030/build/trex_pipe_hash.lst
	rm -f ./TREX/m68030/build/TREXPIPE.o ./TREX/m68030/build/TREXPIPE.lst
	rm -f ./TREX/m68030/TREXPIPE.TOS ./TREX/m68030/TREXPIPE.LOD
	rm -f ./TREX/model/trex_facenormals.bin
	rm -f ./TREX/model/trex_cornernormals.bin
	rm -f ./TREX/model/trex_opaque.bin
	rm -f ./TREX/m68030/trex_m68030.tos
	rm -f ./TREX/m68030/build/trex_m68030.o
	rm -f ./TREX/m68030/build/trex_m68030.lst
	rm -f ./TREX/m68030/build/ssi_dma.o
	rm -f ./TREX/m68030/build/ssi_dma.lst
	rm -f ./TREX/m68030/build/trex_profile_nopix.o
	rm -f ./TREX/m68030/build/trex_profile_nopix.lst
	rm -f ./TREX/m68030/trex_profile_nopix.tos
	rm -f ./TREX/m68030/build/trex_profile_norows.o
	rm -f ./TREX/m68030/build/trex_profile_norows.lst
	rm -f ./TREX/m68030/trex_profile_norows.tos
	rm -f ./TREX/m68030/build/trex_ssi_dma.o
	rm -f ./TREX/m68030/build/trex_ssi_dma.lst
	rm -f ./TREX/m68030/trex_ssi_dma.tos
	rm -f ./TREX/m68030/ssi_dma.res
	rm -f ./TREX/m68030/ssi_dcap.res
	rm -f ./TREX/m68030/build/trex_ssi_shadow.o
	rm -f ./TREX/m68030/build/trex_ssi_shadow.lst
	rm -f ./TREX/m68030/trex_ssi_shadow.tos
	rm -f ./TREX/m68030/build/trex_ssi_rows.o
	rm -f ./TREX/m68030/build/trex_ssi_rows.lst
	rm -f ./TREX/m68030/trex_ssi_rows.tos
	rm -f ./TREX/m68030/build/trex_ssi_hatari.o
	rm -f ./TREX/m68030/build/trex_ssi_hatari.lst
	rm -f ./TREX/m68030/trex_ssi_hatari.tos
	rm -f ./TREX/m68030/build/TREXSSI.o
	rm -f ./TREX/m68030/build/TREXSSI.lst
	rm -f ./TREX/m68030/TREXSSI.TOS
	rm -f ./TREX/m68030/TREXSSI.LOD
	rm -f ./TREX/m68030/ssi_shad.res
	rm -f ./TREX/m68030/ssi_rows.res
	rm -f ./TREX/m68030/ssi_rows.status
	rm -f ./TREX/m68030/ssi_rows.pkt
	rm -f ./TREX/m68030/ssihatri.sta
	rm -f ./TREX/m68030/ssi_route.res
	rm -f ./TREX/m68030/trex_run.tos
	rm -f ./TREX/m68030/build/trex_run.o
	rm -f ./TREX/m68030/build/trex_run.lst
	rm -f ./TREX/m68030/trex_prepass.tos
	rm -f ./TREX/m68030/build/trex_prepass.o
	rm -f ./TREX/m68030/trex_phase.tos
	rm -f ./TREX/m68030/build/trex_phase.o
	rm -f ./TREX/m68030/build/trex_prepass.lst
	rm -f ./TREX/m68030/trex_prepass_run.tos
	rm -f ./TREX/m68030/build/trex_prepass_run.o
	rm -f ./TREX/m68030/build/trex_prepass_run.lst
	rm -f ./TREX/m68030/TREX.TOS
	rm -f ./TREX/m68030/build/TREX.o
	rm -f ./TREX/m68030/build/TREX.lst
	rm -f ./TREX/m68030/TREX.LOD
	rm -f ./TREX/m68030/trex_dsp.lod
	rm -rf $(MEASURE_DIR)
	rm -f ./TREX/dsp/build/*

# Live packet DMA with cooperative DSP/CPU overlap; does not replace the
# host-port default before physical-Falcon validation.
SSI_PIPE_LOD=./TREX/dsp/build/trex_dsp-20001100-$(DSPSRC_ID).lod
.PHONY: trex_ssi_pipeline
trex_ssi_pipeline: create_dirs $(VASM) $(VLINK) ./TREX/m68030/trex_pipe.tos
	@$(MAKE) --no-print-directory SSIPROBE=2 WINPROBE=0 PIOBURST=0 PREPASSDIAG=0 OBJLIGHTS=1 PRELIGHT=1 PHASEPROBE=0 ORDERED=0 trex_dsp
	cp $(SSI_PIPE_LOD) ./TREX/m68030/TREXPIPE.LOD

./TREX/m68030/build/trex_pipe.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_packets.s ./TREX/m68030/ssi_crc_table.i ./TREX/m68030/ssi_crc_table.bin ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_SSI_PIPELINE -o $@ -L ./TREX/m68030/build/trex_pipe.lst

./TREX/m68030/trex_pipe.tos: ./TREX/m68030/build/trex_pipe.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Timing instrument only (OPTIMIZATION.md 7.4e): the live pipeline without the
# CPU payload CRC, at the same linked layout outside the unit loop. Pair it
# with trex_pipe.tos and TREXPIPE.LOD; it never ships.
.PHONY: trex_ssi_pipeline_crcprobe
trex_ssi_pipeline_crcprobe: trex_ssi_pipeline ./TREX/m68030/trex_pipe_nocrc.tos

./TREX/m68030/build/trex_pipe_nocrc.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_packets.s ./TREX/m68030/ssi_crc_table.i ./TREX/m68030/ssi_crc_table.bin ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_SSI_PIPELINE -DTREX_SSI_CRC_PROBE -o $@ -L ./TREX/m68030/build/trex_pipe_nocrc.lst

./TREX/m68030/trex_pipe_nocrc.tos: ./TREX/m68030/build/trex_pipe_nocrc.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

# Hash gate uses the actual DMA path; its timings include hashing.
.PHONY: trex_ssi_pipeline_hash ssi_pipeline_package
trex_ssi_pipeline_hash: trex_ssi_pipeline ./TREX/m68030/trex_pipe_hash.tos

./TREX/m68030/build/trex_pipe_hash.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_packets.s ./TREX/m68030/ssi_crc_table.i ./TREX/m68030/ssi_crc_table.bin ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_SSI_PIPELINE -DTREX_FRAME_HASH -o $@ -L ./TREX/m68030/build/trex_pipe_hash.lst

./TREX/m68030/trex_pipe_hash.tos: ./TREX/m68030/build/trex_pipe_hash.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

./TREX/m68030/build/TREXPIPE.o: ./TREX/m68030/trex_m68030.s ./TREX/m68030/ssi_packets.s ./TREX/m68030/ssi_crc_table.i ./TREX/m68030/ssi_crc_table.bin ./src/gemdos.s ./src/xbios.s $(TREX_MESH_DEPS) ./TREX/model/trex_animation.bin
	$(VASM) $(VASM_MODEL) $< -quiet -Felf -m68030 -DTREX_SSI_PIPELINE -DTREX_RUN -DTREX_RELEASE -DTREX_FPS -o $@ -L ./TREX/m68030/build/TREXPIPE.lst

./TREX/m68030/TREXPIPE.TOS: ./TREX/m68030/build/TREXPIPE.o ./TREX/m68030/build/ssi_dma.o
	$(VLINK) $^ -tos-fastload -b ataritos -s -e start -o $@

SSI_PIPE_PKG=./TREX/m68030/ssi_pipe_package
ssi_pipeline_package: trex_ssi_pipeline ./TREX/m68030/TREXPIPE.TOS
	mkdir -p $(SSI_PIPE_PKG)
	cp ./TREX/m68030/TREXPIPE.TOS ./TREX/m68030/TREXPIPE.LOD $(SSI_PIPE_PKG)/
	cp ./TREX/m68030/SSIPIPE.TXT $(SSI_PIPE_PKG)/README.TXT
	cd $(SSI_PIPE_PKG) && zip -q -X ../TREXPIPE.ZIP TREXPIPE.TOS TREXPIPE.LOD README.TXT
# Playback uses the matching prebuilt single-walker pair in its own GEMDOS drive.
ATAT_HATARI_DIR=./blender/swbf/patrol/falcon_lod4_lo
ATAT_HATARI_MONITOR=rgb
ATAT_HATARI_FLAGS=
.PHONY: atat_hatari
atat_hatari:
	@test -s "$(ATAT_HATARI_DIR)/PATROLLO.TOS" && test -s "$(ATAT_HATARI_DIR)/TREXBGLO.LOD" || { echo "Missing single-walker Falcon pair. See the Hatari launch instructions in README.md."; exit 1; }
	cd "$(ATAT_HATARI_DIR)" && "$(abspath $(HATARI))" --machine falcon --cpulevel 3 --cpuclock 16 --cpu-exact true --mmu false --videl-contention true --dsp emu --memsize 14 --ttram 0 --monitor "$(ATAT_HATARI_MONITOR)" --tos "$(abspath $(TOS402))" --fast-boot true --patch-tos true --confirm-quit off --harddrive . --auto 'C:\PATROLLO.TOS' $(ATAT_HATARI_FLAGS)
