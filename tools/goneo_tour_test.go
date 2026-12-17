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
		video = open("tour.rgba")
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
			for _, value := range audio {
				sampleSum += int64(value)
			}
			sampleCount += int64(len(audio))
		}
		if video != nil {
			if _, err := video.Write(sys.Frame()); err != nil {
				t.Fatal(err)
			}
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
				if stage != 0 || songs != 15 || late != 0 {
					t.Fatal("tour checks failed")
				}
				return
			}
			if age == 17 {
				shot("setup")
			}
			if age == 26 || age == 60 {
				sys.P1 &^= InRight
			}
			if age == 50 {
				shot("cruz")
			}
			if age == 85 {
				sys.StartSel &^= StartP1
			}
		case 3:
			nextShot = 0
			if age == 35 || age == 82 {
				shot(fmt.Sprintf("%s_start%d", names[stage], age))
			}
			if age >= 78 {
				sys.P1 &^= InA
			}
		case 4:
			if age > 2 && delta > 2 {
				late++
			}
			// The sustained motor has two carrier pairs on the second bank.
			ym := sys.YM.Snapshot()
			if ym.Regs[1][0xb1] == 0x2c && ym.Channels[4].Ops[3].EnvAtten < 128 {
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
			if age == 8 || age == 38 || age == 126 || age == 235 || age == 370 {
				shot(fmt.Sprintf("%s_t%d", names[stage], age))
			}
			metres := s >> 16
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
			if age == 44 {
				if s != 4096*65536 || u32(0x70) == 0 {
					t.Fatal("incomplete race")
				}
				fmt.Printf("GONEO finish=%d place=%d passes=%d contacts=%d\n", leg, sys.RAM[0x7b], u32(0x70), u32(0x6c))
				shot(names[stage] + "_finish")
			}
			if age == 85 {
				sys.P1 &^= InA
				leg++
			}
		}
	}
	t.Fatal("tour timed out")
}
