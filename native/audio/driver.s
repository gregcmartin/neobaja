; BAJANEW Z80 / YM2610 sound driver.
;
; Original work for the Neo Geo cartridge.  The BIOS contract is kept: $01
; switches slots by running from Z80 RAM, $03 soft-resets, and every other
; command is acknowledged as command|$80 on port $0C.
;
; NMI acknowledges and queues each byte. Only the main loop and Timer B
; interrupt write to the YM, with interrupts masked during register pairs.
; $02 silence, $10..1f and $70..7d effects, $20 music off, $21..29 score,
; $2a/$2b pause/resume, $2c..2f engine load, $30 off, $31..6f target RPM.
; $0c..0f select music off, low, medium or high while paused.

        .module bajanew_audio
        .area   _HEADER (ABS)

; ------------------------------------------------------------------ RAM --
CMD_QUEUE       = 0xf800        ; 16 byte ring of pending commands
CMD_HEAD        = 0xf810
CMD_TAIL        = 0xf811
MOTOR_ON        = 0xf812
DUCK_TICKS      = 0xf813
SONG_PTR        = 0xf814
TRACK_TICKS     = 0xf816
ENGINE_TARGET   = 0xf818
ENGINE_LIVE     = 0xf819
EXHAUST_BAND    = 0xf81a
EXHAUST_TIME    = 0xf81b
EXHAUST_LEVEL   = 0xf81c
MUSIC_LEVEL     = 0xf81d
RACING          = 0xf81e
IMPACT_TAKE     = 0xf81f

        .org    0x0000
        di
        jp      reset

        .org    0x0038
        jp      irq_handler

        .org    0x0066
        jp      nmi_handler

        .org    0x0100
reset:
        di
        ld      sp,#0xfffc
        im      1
        xor     a
        out     (0x0c),a
        out     (0x00),a
        ld      (CMD_HEAD),a
        ld      (CMD_TAIL),a
        ld      (IMPACT_TAKE),a
        ld      a,#25
        ld      (MUSIC_LEVEL),a
        call    silence_all
        ; The system program that ran before this driver may have left a
        ; timer flag set; the interrupt line stays low until both are reset.
        ld      de,#0x2730
        call    ym_a_write
        ; Timer B ticks every 512 FM samples, three ticks per ADPCM page.
        ld      de,#0x26e0
        call    ym_a_write
        ld      de,#0x273a
        call    ym_a_write
        ld      a,#0xa5
        out     (0x0c),a
        xor     a
        out     (0x08),a
        ei
main_loop:
        halt
        call    drain_commands
        jp      main_loop

; ------------------------------------------------------------- commands --
        .org    0x0140
nmi_handler:
        push    af
        push    hl
        in      a,(0x00)
        cp      #0x01
        jp      z,slot_switch
        cp      #0x03
        jp      z,soft_reset
        ld      l,a             ; command
        ld      a,(CMD_TAIL)
        ld      h,a             ; tail index
        inc     a
        and     #0x0f
        ld      (CMD_TAIL),a
        ld      a,l             ; command back in A
        ld      l,h
        ld      h,#0xf8
        ld      (hl),a          ; CMD_QUEUE + tail = command
        or      #0x80
        out     (0x0c),a
        xor     a
        out     (0x00),a
        pop     hl
        pop     af
        retn

slot_switch:
        di
        xor     a
        out     (0x0c),a
        out     (0x00),a
        ld      sp,#0xfffc
        ld      hl,#0xfffd
        ld      (hl),#0xc3
        inc     hl
        ld      (hl),#0xfd
        inc     hl
        ld      (hl),#0xff
        ei
        ld      a,#0x01
        out     (0x0c),a
        jp      0xfffd

soft_reset:
        di
        xor     a
        out     (0x0c),a
        out     (0x00),a
        ld      sp,#0xffff
        jp      0x0000

drain_commands:
        ld      a,(CMD_HEAD)
        ld      b,a
        ld      a,(CMD_TAIL)
        cp      b
        ret     z
        ld      a,b
        ld      h,#0xf8
        ld      l,b
        ld      c,(hl)          ; command
        inc     a
        and     #0x0f
        ld      (CMD_HEAD),a
        ld      a,c
        di
        call    dispatch
        ei
        jr      drain_commands

; ------------------------------------------------------------- YM writes --
        .org    0x0200
; DE = register/value, port A: SSG, timers, ADPCM-B, FM channels 1 and 2.
ym_a_write:
        ld      a,d
        out     (0x04),a
        nop
        nop
        nop
        nop
        nop
        nop
        ld      a,e
        out     (0x05),a
        jr      ym_data_delay

; DE = register/value, port B: ADPCM-A, FM channels 3 and 4.
ym_b_write:
        ld      a,d
        out     (0x06),a
        nop
        nop
        nop
        nop
        nop
        nop
        ld      a,e
        out     (0x07),a
ym_data_delay:
        push    bc
        ld      b,#10
delay_loop:
        djnz    delay_loop
        pop     bc
        ret

dispatch:
        cp      #0x02
        jp      z,silence_all
        cp      #0x0c
        ret     c
        cp      #0x10
        jp      c,select_mix
        cp      #0x20
        jp      c,play_effect
        jp      z,music_stop
        cp      #0x2a
        jp      c,music_start
        jp      z,pause
        cp      #0x2b
        jp      z,full_level
        cp      #0x30
        jp      c,engine_load
        jp      z,engine_off
        cp      #0x70
        jp      c,engine_pitch
        cp      #0x7e
        ret     nc
        sub     #0x50           ; extend the effect index to 16..27
        jp      play_effect

silence_all:
        xor     a
        ld      (DUCK_TICKS),a
        ld      hl,#0
        ld      (TRACK_TICKS),hl
        ld      de,#0x073f
        call    ym_a_write
        ld      de,#0x0800
        call    ym_a_write
        ld      de,#0x0900
        call    ym_a_write
        ld      de,#0x0a00
        call    ym_a_write
        ld      de,#0x2801
        call    ym_a_write
        ld      de,#0x2802
        call    ym_a_write
        ld      de,#0x2805
        call    ym_a_write
        ld      de,#0x2806
        call    ym_a_write
        ld      de,#0x00bf
        call    ym_b_write
        ld      de,#0x1001
        call    ym_a_write
        ld      de,#0x013f      ; full sample master
        call    ym_b_write
        ld      hl,#motor_patch
patch_next:
        ld      a,(hl)
        or      a
        jp      z,engine_off
        ld      d,a
        inc     hl
        ld      e,(hl)
        inc     hl
        call    ym_b_write
        jr      patch_next

; C = sample voice, HL points to two inclusive 16-bit page addresses.
write_address:
        ld      b,#4
        ld      a,c
        add     a,#0x10
        ld      d,a
address_loop:
        ld      e,(hl)
        inc     hl
        call    ym_b_write
        ld      a,d
        add     a,#8
        ld      d,a
        djnz    address_loop
        ret

; Channels 2, 3 and 5 carry impacts, transmission, interface and other cars.
play_effect:
        sub     #0x10
        cp      #1              ; crash
        call    z,duck
        cp      #5              ; Let's go!
        call    z,voice_duck
        cp      #8              ; first / second
        call    z,place_duck
        cp      #9
        call    z,place_duck
        cp      #28             ; third / fourth
        call    nc,place_duck
        cp      #10             ; Cruz
        call    z,voice_duck
        cp      #12             ; Max
        call    z,voice_duck
        cp      #6              ; boost
        call    z,duck
        cp      #2
        jr      nc,effect_index
        ld      b,a
        ld      a,(IMPACT_TAKE)
        xor     #30
        ld      (IMPACT_TAKE),a
        add     a,b
effect_index:
        ld      b,a
        add     a,a
        add     a,b
        add     a,a
        ld      c,a
        ld      b,#0
        ld      hl,#effect_table
        add     hl,bc
        ld      a,(hl)
        ld      b,a
        or      #0x80
        ld      e,a
        ld      d,#0
        call    ym_b_write
        push    bc
        ld      c,#0
bit_scan:
        srl     b
        jr      c,bit_found
        inc     c
        jr      bit_scan
bit_found:
        inc     hl
        ld      a,#8
        add     a,c
        ld      d,a
        ld      e,(hl)
        inc     hl
        call    ym_b_write
        call    write_address
        pop     bc
        ld      e,b
        ld      d,#0
        jp      ym_b_write

music_stop:
        ld      hl,#0
        ld      (TRACK_TICKS),hl
        ld      de,#0x0083
        jp      ym_b_write

music_start:
        push    af
        cp      #0x25           ; keep the motor running from grid to race
        jr      c,racing_theme
        call    engine_off
        xor     a
        jr      store_scene
racing_theme:
        ld      a,#1
store_scene:
        ld      (RACING),a
        pop     af
        ; Preserve the last selection through a quick confirm. The first
        ; countdown light uses channel 5 while the name finishes on 2.
        ld      de,#0x00af
        cp      #0x27
        jr      nz,stop_old
        ld      e,#0xab
stop_old:
        push    af
        call    ym_b_write
        pop     af
        sub     #0x21
        add     a,a
        add     a,a
        add     a,a
        add     a,a
        ld      l,a
        ld      h,#0
        ld      de,#tracks
        add     hl,de
        call    full_level
        ld      c,#0
        call    write_address
        inc     c
        call    write_address
        ld      (SONG_PTR),hl
music_repeat:
        ld      e,(hl)
        inc     hl
        ld      d,(hl)
        ld      (TRACK_TICKS),de
        ld      de,#0x0003      ; one simultaneous key-on for both sides
        jp      ym_b_write

; Pull down the score briefly for a foreground cue. A paused race keeps
; its place in the music with the engine and all racing cues muted.
place_duck:
        push    af
        ld      a,#103
        jr      duck_speech
voice_duck:
        push    af
        ld      a,#80           ; let the voice clear the score for 737 ms
duck_speech:
        ld      (DUCK_TICKS),a
        ld      a,(MUSIC_LEVEL)
        or      a
        jr      z,duck_done
        ld      a,(RACING)
        or      a
        ld      a,#23
        jr      z,duck_set
        ld      a,(MUSIC_LEVEL)
        sub     #6
        jr      duck_set
duck:
        push    af
        ld      a,(DUCK_TICKS)
        cp      #22
        jr      nc,duck_done
        ld      a,#22
        ld      (DUCK_TICKS),a
        ld      a,(MUSIC_LEVEL)
        or      a
        jr      z,duck_done
        sub     #3
duck_set:
        call    set_level
duck_done:
        pop     af
        ret
pause:
        call    engine_off
        ld      de,#0x00bc
        call    ym_b_write
        xor     a
        ld      (DUCK_TICKS),a
        jr      pause_level
mix_levels:
        .db     0, 18, 25, 31
select_mix:
        and     #3
        ld      l,a
        ld      h,#0
        ld      de,#mix_levels
        add     hl,de
        ld      a,(hl)
        ld      (MUSIC_LEVEL),a
pause_level:
        ld      a,(MUSIC_LEVEL)
        or      a
        jr      z,set_level
        sub     #10
        jr      set_level
full_level:
        xor     a
        ld      (DUCK_TICKS),a
        ld      a,(RACING)
        or      a
        ld      a,(MUSIC_LEVEL)
        jr      nz,set_level
        or      a
        jr      z,set_level
        ld      a,#31           ; title and results have no engine
set_level:
        or      a
        jr      nz,stereo
        ; Panning both channels out keeps the samples in sync when muted.
        ld      de,#0x0800
        call    ym_b_write
        ld      de,#0x0900
        jp      ym_b_write
stereo:
        ld      d,#8
        or      #0x80
        ld      e,a
        call    ym_b_write
        inc     d
        ld      a,e
        xor     #0xc0
        ld      e,a
        jp      ym_b_write

; Two independent FM voices give an exhaust note and a slightly detuned
; intake whine. Move both pitches without restarting the envelopes.
engine_off:
        xor     a
        ld      (MOTOR_ON),a
        ld      (EXHAUST_TIME),a
        ld      de,#0x0090
        call    ym_b_write
        ld      de,#0x2805
        call    ym_a_write
        ld      de,#0x2806
        jp      ym_a_write

engine_pitch:
        sub     #0x31
        ld      (ENGINE_TARGET),a
        ld      a,(MOTOR_ON)
        or      a
        ret     nz
        inc     a
        ld      (MOTOR_ON),a
        ld      a,(ENGINE_TARGET)
        call    retune
        ld      de,#0x28f5
        call    ym_a_write
        ld      de,#0x28f6
        call    ym_a_write
        jp      start_exhaust

; Four load profiles. Larger total levels are quieter. Shape the
; modulator as well as the carriers so coasting softens the exhaust.
loads:
        ;      bite, exhaust pair, intake pair, sample level with pan
        .db    30, 13, 23, 27, 36, 0xd6, 0, 0
        .db    20,  9, 19, 21, 29, 0xd9, 0, 0
        .db    16,  8, 17, 19, 27, 0xda, 0, 0
        .db    23, 10, 18, 18, 27, 0xd7, 0, 0
engine_load:
        sub     #0x2c
        add     a,a
        add     a,a
        add     a,a
        ld      l,a
        ld      h,#0
        ld      de,#loads
        add     hl,de
        ld      d,#0x41
        call    write_next
        ld      d,#0x49
        call    write_next
        ld      d,#0x4d
        call    write_next
        ld      d,#0x4a
        call    write_next
        ld      d,#0x4e
        call    write_next
        ld      a,(hl)
        ld      (EXHAUST_LEVEL),a
        ld      e,a
        ld      d,#0x0c
        jp      ym_b_write

; The FM pair tracks every pitch step. Add combustion and tire noise
; on voice 4. Let each loop establish itself before changing bands and
; soften its tail for a tick when switching between two samples.
exhaust_tick:
        ld      a,(MOTOR_ON)
        or      a
        ret     z
        ld      a,(EXHAUST_TIME)
        dec     a
        ld      (EXHAUST_TIME),a
        jr      z,start_exhaust
        cp      #EXHAUST_TICKS-7
        ret     nc
        ld      a,(EXHAUST_BAND)
        ld      b,a
        ld      a,(ENGINE_LIVE)
        sub     b               ; hysteresis: tolerate one step over the edge
        inc     a
        cp      #6
        ret     c
        ld      de,#0x0cca
        call    ym_b_write
        ld      a,#1
        ld      (EXHAUST_TIME),a
        ret
start_exhaust:
        ld      a,(ENGINE_LIVE)
        and     #0xfc           ; four steps and four address bytes each
        ld      (EXHAUST_BAND),a
        ld      l,a
        ld      h,#0
        ld      de,#exhaust_table
        add     hl,de
        ld      c,#4
        call    write_address
        ld      a,(EXHAUST_LEVEL)
        ld      e,a
        ld      d,#0x0c
        call    ym_b_write
        ld      a,#EXHAUST_TICKS-1 ; retrigger just inside the tail fade
        ld      (EXHAUST_TIME),a
        ld      de,#0x0010
        jp      ym_b_write

engine_tick:
        ld      a,(MOTOR_ON)
        or      a
        ret     z
        ld      a,(ENGINE_TARGET)
        ld      b,a
        ld      a,(ENGINE_LIVE)
        cp      b
        ret     z
        jr      c,accelerate
        sub     #3
        jr      c,at_target
        cp      b
        jr      nc,retune
at_target:
        ld      a,b
        jr      retune
accelerate:
        add     a,#2
        cp      b
        jr      nc,at_target
retune:
        ld      (ENGINE_LIVE),a
        add     a,a
        add     a,a
        ld      l,a
        ld      h,#0
        ld      de,#engine_pitch_table
        add     hl,de
        ld      d,#0xa5
        call    write_next
        ld      d,#0xa1
        call    write_next
        ld      d,#0xa6
        call    write_next
        ld      d,#0xa2
write_next:
        ld      e,(hl)
        inc     hl
        jp      ym_b_write

irq_handler:
        push    af
        push    bc
        push    de
        push    hl
        ld      de,#0x273a
        call    ym_a_write
        ld      hl,(TRACK_TICKS)
        ld      a,h
        or      l
        jr      z,irq_duck
        dec     hl
        ld      (TRACK_TICKS),hl
        ld      a,h
        or      l
        jr      nz,irq_duck
        ld      hl,(SONG_PTR)
        call    music_repeat
irq_duck:
        ld      a,(DUCK_TICKS)
        or      a
        jr      z,irq_engine
        dec     a
        ld      (DUCK_TICKS),a
        call    z,full_level
irq_engine:
        call    engine_tick
        call    exhaust_tick
        pop     hl
        pop     de
        pop     bc
        pop     af
        ei
        reti

        .include "songdata.s"
