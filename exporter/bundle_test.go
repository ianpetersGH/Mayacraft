package main

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"

	"github.com/df-mc/dragonfly/server/block/cube"
)

// tinyDir is the hand-made 4 x 4 x 4 bundle described in its README.
const tinyDir = "../tests/fixtures/bundles/tiny"

// loadTiny loads the tiny fixture bundle or fails the test.
func loadTiny(t testing.TB) *Bundle {
	t.Helper()
	b, err := LoadBundle(tinyDir)
	if err != nil {
		t.Fatalf("LoadBundle(tiny): %v", err)
	}
	return b
}

// saveBundle writes b's manifest and voxels as a bundle dir under t.TempDir() and returns it.
func saveBundle(t testing.TB, b *Bundle) string {
	t.Helper()
	dir := t.TempDir()
	raw, err := json.Marshal(b.Manifest)
	if err != nil {
		t.Fatal(err)
	}
	data := make([]byte, 2*len(b.Voxels))
	for n, v := range b.Voxels {
		binary.LittleEndian.PutUint16(data[2*n:], v)
	}
	if err := os.WriteFile(filepath.Join(dir, "manifest.json"), raw, 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "voxels.bin"), data, 0o644); err != nil {
		t.Fatal(err)
	}
	return dir
}

func TestLoadBundleTiny(t *testing.T) {
	b := loadTiny(t)
	m := b.Manifest
	if m.Width != 4 || m.Height != 4 || m.Depth != 4 || len(b.Voxels) != 320 || len(m.Palette) != 5 {
		t.Fatalf("unexpected sizes: %+v, %d voxels", m, len(b.Voxels))
	}
	if b.At(0, 16, 0) != 1 || b.At(3, 19, 3) != 1 || b.At(0, 16, 1) != 3 ||
		b.At(0, 17, 0) != 2 || b.At(1, 15, 1) != 4 {
		t.Errorf("At does not match the README cells")
	}
	if got := b.WorldPos(0, 16, 0); got != (cube.Pos{-2, -40, -2}) {
		t.Errorf("WorldPos(0, 16, 0) = %v", got)
	}
	if got := b.WorldPos(3, 19, 3); got != (cube.Pos{1, -37, 1}) {
		t.Errorf("WorldPos(3, 19, 3) = %v", got)
	}
	nonZero := 0
	for _, v := range b.Voxels {
		if v != 0 {
			nonZero++
		}
	}
	if nonZero != 16 {
		t.Errorf("%d non-zero cells, want 16", nonZero)
	}
}

func TestLoadBundleInvalid(t *testing.T) {
	cases := map[string]func(b *Bundle){
		"format":         func(b *Bundle) { b.Manifest.Format = 2 },
		"y_offset":       func(b *Bundle) { b.Manifest.YOffset = 8 },
		"byte count":     func(b *Bundle) { b.Voxels = b.Voxels[:len(b.Voxels)-1] },
		"value range":    func(b *Bundle) { b.Voxels[0] = 5 },
		"null entry":     func(b *Bundle) { b.Manifest.Palette[2] = nil },
		"entry at 0":     func(b *Bundle) { b.Manifest.Palette[0] = b.Manifest.Palette[1] },
		"float state":    func(b *Bundle) { b.Manifest.Palette[3].States["weirdo_direction"] = 1.5 },
		"list state":     func(b *Bundle) { b.Manifest.Palette[1].States = map[string]any{"a": []any{1.0}} },
		"ground count":   func(b *Bundle) { b.Manifest.Ground.Layers[1].Count = 0 },
		"ground height":  func(b *Bundle) { b.Manifest.Ground.Layers[1].Count = 400 },
		"cell above top": func(b *Bundle) { b.Manifest.Origin[1] = 317 },
		"cell below":     func(b *Bundle) { b.Manifest.Origin[1] = -63 },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			b := loadTiny(t)
			mutate(b)
			_, err := LoadBundle(saveBundle(t, b))
			var in *InputError
			if !errors.As(err, &in) {
				t.Fatalf("LoadBundle error = %v, want *InputError", err)
			}
		})
	}
}

func TestLoadBundleZeroCellsMayLeaveWorld(t *testing.T) {
	b := loadTiny(t)
	b.Manifest.Origin[1] = -60 // rows j < 12 fall below y -64 but hold only zeros
	if _, err := LoadBundle(saveBundle(t, b)); err != nil {
		t.Fatalf("LoadBundle: %v", err)
	}
}

func TestToBedrockStates(t *testing.T) {
	got, err := toBedrockStates(map[string]any{"a": true, "b": false, "c": json.Number("3"), "d": "x"})
	if err != nil {
		t.Fatal(err)
	}
	want := map[string]any{"a": uint8(1), "b": uint8(0), "c": int32(3), "d": "x"}
	for k, v := range want {
		if got[k] != v {
			t.Errorf("%s = %#v, want %#v", k, got[k], v)
		}
	}
	if _, err := toBedrockStates(map[string]any{"c": json.Number("30000000000")}); err == nil {
		t.Error("out-of-range int accepted")
	}
}

func TestToBedrockStatesRejectsNonIntegerLiterals(t *testing.T) {
	for _, lit := range []string{"1.0", "3e0", "4294967296"} {
		if _, err := toBedrockStates(map[string]any{"s": json.Number(lit)}); err == nil {
			t.Errorf("%s: want error, got none", lit)
		}
	}
	got, err := toBedrockStates(map[string]any{"s": json.Number("3")})
	if err != nil || got["s"] != int32(3) {
		t.Fatalf("3: got %v, %v", got, err)
	}
}
