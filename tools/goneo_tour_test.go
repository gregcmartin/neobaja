// Loaded only by "make goneo-tour" with a temporary Go build overlay.
// Observe published frame telemetry. Only the normal arcade switches drive the game.
package neogeo

import (
	"bufio"
	"encoding/binary"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"testing"

	"github.com/gregcmartin/goneogeo/internal/biosdata"
	"github.com/gregcmartin/goneogeo/internal/romset"
)

func TestBajaTour(t *testing.T) {
	cart, err := romset.Open(*cartFlag)
	if err != nil {
		t.Fatal(err)
	}
	var bios *romset.BIOS
	cfg := Config{}
	openBIOS := *biosFlag == ""
	if openBIOS {
		var files []romset.MemFile
		for _, part := range biosdata.Files() {
			files = append(files, romset.MemFile{Name: part.Name, Data: part.Data, CRC: part.CRC})
		}
		bios, err = romset.LoadBIOS("", "", "", files)
		if bios == nil || len(bios.Main) == 0 {
			t.Fatalf("missing embedded BIOS: %v", err)
		}
		bios.Zoom = GenerateZoomTable()
		bios.SFix = GenerateFixFont()
	} else {
		bios, err = romset.LoadBIOS(*cartFlag, *biosFlag, "euro", nil)
		if err != nil {
			t.Fatal(err)
		}
		cfg.Region = "euro"
	}
	fmt.Printf("GONEO bios=%s\n", bios.Tag)
	sys, err := Build(cart, bios, cfg)
	if err != nil {
		t.Fatal(err)
	}
	addr, err := strconv.ParseInt(os.Getenv("BAJA_LEG"), 16, 32)
	if err != nil {
		t.Fatal(err)
	}
	addr -= 0x100000
	open := func(name string) *bufio.Writer {
		file, err := os.Create(filepath.Join(*shotDir, name))
		if err != nil {
			t.Fatal(err)
		}
		out := bufio.NewWriterSize(file, 1<<20)
		t.Cleanup(func() {
			if err := out.Flush(); err != nil {
				t.Error(err)
			}
			if err := file.Close(); err != nil {
				t.Error(err)
			}
		})
		return out
	}
	var video, pcm *bufio.Writer
	if os.Getenv("BAJA_CAPTURE") != "" {
		if os.Getenv("BAJA_CAPTURE") != "audio" {
			video = open("tour.rgba")
		}
		pcm = open("tour.pcm")
	}
	samples := make([]int16, 4096)
	fmt.Printf("Audio %d Hz stereo\n", sys.YM.SampleRate())
	trace := open("timing.csv")
	fmt.Fprintln(trace, "field,tick,stage,phase,time,delta,speed,metres,lateral,place,passes,contacts,slots,peak")
	u32 := func(off int) int { return int(int32(binary.BigEndian.Uint32(sys.RAM[off:]))) }
	u16 := func(off int) int { return int(binary.BigEndian.Uint16(sys.RAM[off:])) }
	names := [4]string{"coast", "valle", "ojos", "felipe"}
	tick, state, mark, leg, last, late, peak, slots, maxSpeed, rendered, songs := -1, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0
	nextShot := 0
	tones := map[uint16]bool{}
	var sampleSum, sampleCount int64
	var pcmPeak, clipped, touches, impacts int
	var lastLeft uint32
	var lastCommand byte
	var maxVoice, cruzVoice, goVoice uint32
	// Return the start page of a centre-panned, actively playing voice.
	announcer := func() uint32 {
		ym := sys.YM.Snapshot()
		reg := ym.Regs[1]
		if !ym.ADPCMA[2].Playing || reg[10]&0xc0 != 0xc0 {
			t.Fatal("missing announcer")
		}
		return uint32(reg[0x12]) | uint32(reg[0x1a])<<8
	}
	var loops, stereo, exhaust [4]int
	var mutePower, muteCount int64
	bands := map[uint32]bool{}
	// Optional single-leg run. Yield before the line to exercise each call.
	goal := 0
	if v := os.Getenv("BAJA_PLACE"); v != "" {
		goal, err = strconv.Atoi(v)
		if err != nil || goal < 1 || goal > 4 {
			t.Fatalf("invalid finish place %q", v)
		}
	}
	mixCheck := os.Getenv("BAJA_MIX_CHECK") != ""
	driveCruz := os.Getenv("BAJA_CRUZ") != ""
	if driveCruz && (mixCheck || goal != 0) {
		t.Fatal("the mix and place tests use Max")
	}
	for field := 0; field < 33000; field++ {
		if openBIOS && field == 90 {
			sys.P1 &^= InA
		}
		if openBIOS && field == 92 {
			sys.P1 |= InA
		}
		sys.RunFrame()
		audio := samples[:sys.YM.Available()*2]
		sys.YM.ReadSamples(audio)
		if state == 4 {
			for i, value := range audio {
				sampleSum += int64(value)
				pcmPeak = max(pcmPeak, int(value), -int(value))
				if value == 32767 || value == -32768 {
					clipped++
				}
				if i%2 == 0 && value != audio[i+1] && leg < 4 {
					stereo[leg]++
				}
				if mixCheck && tick-mark >= 55 && tick-mark < 500 {
					mutePower += int64(value) * int64(value)
					muteCount++
				}
			}
			sampleCount += int64(len(audio))
		}
		if video != nil {
			if _, err := video.Write(sys.Frame()); err != nil {
				t.Fatal(err)
			}
		}
		if pcm != nil {
			if err := binary.Write(pcm, binary.LittleEndian, audio); err != nil {
				t.Fatal(err)
			}
		}
		if u32(0x40) != 0x42414a41 || tick == u32(0x44) {
			continue
		}
		tick = u32(0x44)
		stage := int(sys.RAM[addr])
		if stage > 3 {
			t.Fatalf("bad stage %d", stage)
		}
		phase := int(sys.RAM[0x78])
		s, e, v := u32(0x48), u32(0x4c), u32(0x50)
		if phase != state {
			state, mark = phase, tick
			fmt.Printf("GONEO field=%d phase=%d leg=%s\n", field, state, names[stage])
			if (phase == 3 && (s != 0 || v != 0)) || (phase == 4 && (s > 6553 || v > 6553)) {
				t.Fatal("rolling start")
			}
			if phase == 3 && stage != leg {
				t.Fatal("wrong leg")
			}
		}
		age := tick - mark
		shot := func(tag string) { writePNG(t, sys, filepath.Join(*shotDir, tag+".png")) }
		if song := int(sys.RAM[0x29]); song >= 33 && song < 37 {
			songs |= 1 << (song - 33)
		}
		peak = max(peak, u16(0x16))
		slots = max(slots, u16(0xc))
		if peak > 96 || slots > 380 || u16(0x1a)+u16(0x10)+u16(0x12) > 0 || sys.RAM[0x2c] != 0 {
			t.Fatalf("budget breach at field %d, line %d, %d columns, %d slots", field, u16(0x18), peak, slots)
		}
		delta := u32(8) - last
		last = u32(8)
		fmt.Fprintf(trace, "%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\n", field, tick, stage, phase, age, delta, v, s>>16, e, sys.RAM[0x7b], u32(0x70), u32(0x6c), u16(0xc), u16(0x16))
		sys.P1, sys.StartSel = 255, 255
		switch phase {
		case 1:
			if age == 20 {
				shot("title")
			} else if age == 6 {
				shot("chrome")
			}
			if age == 56 {
				sys.StartSel &^= StartP1
			}
		case 2:
			if leg == 4 && age >= 10 {
				fmt.Printf("GONEO completed=%d frames=%d late=%d peak=%d slots=%d maxKmh=%d songs=%x\n", leg, rendered, late, peak, slots, maxSpeed*216/65536, songs)
				if sampleCount == 0 || sampleSum > sampleCount*1024 || sampleSum < -sampleCount*1024 || len(tones) < 16 {
					t.Fatalf("engine regression: %d pitches, PCM sum %d in %d samples", len(tones), sampleSum, sampleCount)
				}
				fmt.Printf("GONEO enginePitches=%d meanPCM=%d\n", len(tones), sampleSum/sampleCount)
				fmt.Printf("GONEO pcmPeak=%d clipped=%d stereoPairs=%v loops=%v exhaustFrames=%v bands=%d contacts=%d\n", pcmPeak, clipped, stereo, loops, exhaust, len(bands), touches)
				for i := range loops {
					if loops[i] < 1 || stereo[i] < 100000 || exhaust[i] < 2000 {
						t.Fatalf("stage %d incomplete sound coverage", i)
					}
				}
				if clipped != 0 || pcmPeak < 4096 || len(bands) < 8 || touches == 0 {
					t.Fatal("mix regression")
				}
				if stage != 0 || songs != 15 || late != 0 {
					t.Fatal("tour checks failed")
				}
				return
			}
			if leg == 0 {
				switch age {
				case 5:
					maxVoice = announcer()
				case 32:
					cruzVoice = announcer()
					if cruzVoice == maxVoice {
						t.Fatal("driver names share a sample")
					}
				case 65:
					if !driveCruz && announcer() != maxVoice {
						t.Fatal("wrong name after returning to Max")
					}
				}
			}
			if age == 17 {
				shot("setup")
			}
			if age == 26 || (age == 60 && !driveCruz) {
				sys.P1 &^= InRight
			}
			if age == 50 {
				shot("cruz")
			}
			if age == 85 || (mixCheck && age == 66) {
				sys.StartSel &^= StartP1
			}
		case 3:
			if mixCheck && age == 5 && announcer() != maxVoice {
				t.Fatal("quick confirm cut the driver call short")
			}
			nextShot = 0
			if age == 35 || age == 82 {
				shot(fmt.Sprintf("%s_start%d", names[stage], age))
			}
			if age >= 78 {
				sys.P1 &^= InA
			}
		case 4:
			if age == 4 || age == 17 && !mixCheck {
				voice := announcer()
				if voice == maxVoice || voice == cruzVoice || (goVoice != 0 && voice != goVoice) {
					t.Fatal("wrong launch call")
				}
				goVoice = voice
				if age == 4 {
					fmt.Printf("GONEO voicePages max=%d cruz=%d go=%d stage=%d\n", maxVoice, cruzVoice, voice, stage)
				}
			}
			if age > 2 && delta > 2 {
				late++
			}
			// The sustained motor has two carrier pairs on the second bank.
			ym := sys.YM.Snapshot()
			regs := ym.Regs[1]
			start := func(ch int) uint32 { return uint32(regs[0x10+ch])<<8 | uint32(regs[0x18+ch])<<16 }
			left, right := ym.ADPCMA[0], ym.ADPCMA[1]
			if age > 3 {
				if !left.Playing || !right.Playing || left.CurAddress-start(0) != right.CurAddress-start(1) || left.CurNibble != right.CurNibble {
					t.Fatalf("stereo playback interrupted or out of phase at field %d", field)
				}
				if age > 4 && left.CurAddress < lastLeft {
					loops[stage]++
				}
				lastLeft = left.CurAddress
				if ym.ADPCMA[4].Playing && regs[12]&0xc0 == 0xc0 {
					exhaust[stage]++
					bands[start(4)] = true
				}
				if !mixCheck && (regs[8]&0xc0 != 0x80 || regs[9]&0xc0 != 0x40 || regs[8]&31 != regs[9]&31) {
					t.Fatalf("invalid music pan or level at field %d", field)
				}
			}
			if sys.RAM[0x29] == 0x10 && sys.RAM[0x29] != lastCommand {
				touches++
				if touches <= 3 {
					shot(fmt.Sprintf("contact%d", touches))
				}
			}
			if sys.RAM[0x29] == 0x11 && sys.RAM[0x29] != lastCommand {
				impacts++
				if impacts <= 3 {
					shot(fmt.Sprintf("impact%d", impacts))
				}
				if mixCheck {
					fmt.Printf("GONEO crash field=%d age=%d\n", field, age)
				}
			}
			lastCommand = sys.RAM[0x29]
			if regs[0xb1] == 0x2c && ym.Channels[4].Ops[3].EnvAtten < 128 && ym.Channels[5].Ops[3].EnvAtten < 128 {
				tones[uint16(ym.Regs[1][0xa5])<<8|uint16(ym.Regs[1][0xa1])] = true
			}
			rendered++
			maxSpeed = max(maxSpeed, v)
			sys.P1 &^= InA
			if e > 5100 {
				sys.P1 &^= InLeft
			} else if e < -5100 {
				sys.P1 &^= InRight
			}
			if age%68 == 22 {
				sys.P1 &^= InC
			}
			// Commit to the first long left in Valle, then let the front
			// wheels unwind. Only button switches are changed by the test.
			if stage == 1 && age >= 142 && age <= 158 {
				sys.P1 |= InLeft | InRight
				if age == 142 {
					sys.P1 &^= InB
				}
				if age >= 143 && age <= 149 {
					sys.P1 &^= InLeft
				}
				if age == 149 || age == 155 {
					shot(fmt.Sprintf("drift%d", age))
				}
			}
			if stage == 1 && age%110 == 70 && (sys.P1&(InLeft|InRight)) != (InLeft|InRight) {
				sys.P1 &^= InB
			}
			if mixCheck {
				// Pause, select Off, drive on dirt and in traffic, then restore Mid.
				if age >= 6 && age <= 40 || age >= 530 && age <= 564 {
					sys.P1 = 255
					switch age {
					case 6, 40, 530, 564:
						sys.StartSel &^= StartP1
					case 16, 27:
						sys.P1 &^= InLeft
					case 540, 551:
						sys.P1 &^= InRight
					case 12, 22, 34, 545, 558:
						want := map[int]byte{12: 15, 22: 8, 34: 0, 545: 8, 558: 15}[age]
						if regs[8]&31 != want || ym.ADPCMA[4].Playing {
							t.Fatalf("pause mix age=%d level=%d motor=%t", age, regs[8]&31, ym.ADPCMA[4].Playing)
						}
						shot(fmt.Sprintf("pause%d", age))
					}
				}
				if age == 40 || age == 564 {
					sys.P1 &^= InA
				}
				if age == 56 {
					sys.P1 &^= InC
				}
				if age > 155 && age < 243 {
					sys.P1 |= InLeft | InRight
					sys.P1 &^= InRight
				}
				if age >= 55 && age < 525 && (regs[8] != 0 || regs[9] != 0) {
					t.Fatalf("music leaked past mute at %d", age)
				}
				if age == 590 {
					if touches == 0 || impacts == 0 || regs[8]&31 != 25 || !ym.ADPCMA[4].Playing || muteCount == 0 || mutePower/muteCount < 1000*1000 || clipped > 0 {
						t.Fatalf("bad mix on resume, gain=%d exhaust=%t", regs[8]&31, ym.ADPCMA[4].Playing)
					}
					fmt.Printf("GONEO mix=pass musicOffMeanSquare=%d contacts=%d impacts=%d peak=%d\n", mutePower/muteCount, touches, impacts, pcmPeak)
					return
				}
			}
			if age == 8 || age == 38 || age == 126 || age == 235 || age == 370 {
				shot(fmt.Sprintf("%s_t%d", names[stage], age))
			}
			metres := s >> 16
			brake := [...]int{0, 0, 31, 35, 45}[goal]
			if age >= 2610 && age < 2610+brake {
				sys.P1 = 255 &^ InB
			}
			if metres >= 986 && metres < 1025 && (metres%6 < 2) {
				shot(fmt.Sprintf("%s_gate_%d", names[stage], metres/6))
			}
			if s>>16 >= nextShot {
				shot(fmt.Sprintf("%s_%04d", names[stage], nextShot))
				nextShot += 160
			}
			if stage == 2 && s>>16 >= 353 && s>>16 < 355 {
				shot("jump")
			}
		case 5:
			if age == 5 {
				ym := sys.YM.Snapshot()
				reg := ym.Regs[1]
				if !ym.ADPCMA[5].Playing || reg[13]&0xc0 != 0xc0 {
					t.Fatal("missing finishing call")
				}
				fmt.Printf("GONEO finishVoice place=%d page=%d\n", sys.RAM[0x7b], uint32(reg[0x15])|uint32(reg[0x1d])<<8)
			}
			if age == 44 {
				if s != 4096*65536 || u32(0x70) == 0 {
					t.Fatal("incomplete race")
				}
				fmt.Printf("GONEO finish=%d place=%d passes=%d contacts=%d\n", leg, sys.RAM[0x7b], u32(0x70), u32(0x6c))
				shot(names[stage] + "_finish")
				if goal != 0 {
					if goal != int(sys.RAM[0x7b]) || late > 0 || clipped > 0 {
						t.Fatalf("expected %d, late=%d, clipped=%d", goal, late, clipped)
					}
					fmt.Printf("GONEO rank=pass place=%d\n", goal)
					return
				}
			}
			if age == 85 {
				sys.P1 &^= InA
				leg++
			}
		}
	}
	t.Fatal("tour timed out")
}
