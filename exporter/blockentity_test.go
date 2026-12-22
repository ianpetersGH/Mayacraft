package main

import (
	"encoding/json"
	"errors"
	"testing"

	"github.com/df-mc/dragonfly/server/block/cube"
	"github.com/df-mc/dragonfly/server/world"
	"github.com/df-mc/dragonfly/server/world/mcdb"
)

// furnitureBundle is a 2 x 1 x 2 bundle at (0, -40, 0): a pink bed facing north (head at z=0,
// foot at z=1) and a chest at x=1, z=0.
func furnitureBundle(t *testing.T) *Bundle {
	b := loadTiny(t)
	m := &b.Manifest
	m.Width, m.Height, m.Depth, m.Origin = 2, 1, 2, [3]int{0, -40, 0}
	bed := func(head bool) *PaletteEntry {
		return &PaletteEntry{
			ID:     "bed",
			Name:   "minecraft:bed",
			States: map[string]any{"direction": json.Number("2"), "head_piece_bit": head, "occupied_bit": false},
			NBT:    map[string]any{"color": json.Number("6")},
		}
	}
	chest := &PaletteEntry{ID: "chest", Name: "minecraft:chest", States: map[string]any{"minecraft:cardinal_direction": "south"}}
	m.Palette = []*PaletteEntry{nil, bed(true), bed(false), chest}
	b.Voxels = make([]uint16, 2*17*2)
	b.Voxels[(0*17+16)*2+0] = 1
	b.Voxels[(0*17+16)*2+1] = 2
	b.Voxels[(1*17+16)*2+0] = 3
	return b
}

// blockEntityIDs returns the "id" tag of each block entity in column (0, 0) of the world at dir.
func blockEntityIDs(t *testing.T, dir string) map[cube.Pos]map[string]any {
	t.Helper()
	out := map[cube.Pos]map[string]any{}
	err := withWorld(dir, func(db *mcdb.DB) error {
		col, err := db.LoadColumn(world.ChunkPos{0, 0}, world.Overworld)
		for _, be := range col.BlockEntities {
			out[be.Pos] = be.Data
		}
		return err
	})
	if err != nil {
		t.Fatal(err)
	}
	return out
}

func TestWriteBlockEntities(t *testing.T) {
	dir := t.TempDir()
	if err := Write(dir, furnitureBundle(t)); err != nil {
		t.Fatalf("Write: %v", err)
	}
	got := blockEntityIDs(t, dir)
	for _, p := range []cube.Pos{{0, -40, 0}, {0, -40, 1}} {
		if got[p]["id"] != "Bed" || got[p]["color"] != uint8(6) {
			t.Errorf("block entity at %v = %v, want a pink Bed (color 6)", p, got[p])
		}
	}
	if got[cube.Pos{1, -40, 0}]["id"] != "Chest" || len(got) != 3 {
		t.Errorf("block entities = %v, want two beds and a chest", got)
	}

	// Writing stone over the chest drops its block entity and keeps the beds'.
	b := loadTiny(t)
	m := &b.Manifest
	m.Width, m.Height, m.Depth, m.Origin = 2, 1, 2, [3]int{0, -40, 0}
	m.Palette = []*PaletteEntry{nil, {ID: "stone", Name: "minecraft:stone", States: map[string]any{}}}
	b.Voxels = make([]uint16, 2*17*2)
	b.Voxels[(1*17+16)*2+0] = 1
	if err := Write(dir, b); err != nil {
		t.Fatalf("Write stone: %v", err)
	}
	got = blockEntityIDs(t, dir)
	if _, ok := got[cube.Pos{1, -40, 0}]; ok || len(got) != 2 {
		t.Errorf("block entities after overwrite = %v, want only the two beds", got)
	}
}

func TestWriteBadNBT(t *testing.T) {
	cases := map[string]func(b *Bundle){
		"no block entity": func(b *Bundle) {
			b.Manifest.Palette[3] = &PaletteEntry{ID: "stone", Name: "minecraft:stone", NBT: map[string]any{"color": json.Number("1")}}
		},
		"unknown tag":  func(b *Bundle) { b.Manifest.Palette[1].NBT = map[string]any{"colour": json.Number("6")} },
		"out of range": func(b *Bundle) { b.Manifest.Palette[1].NBT = map[string]any{"color": json.Number("300")} },
		"wrong type":   func(b *Bundle) { b.Manifest.Palette[1].NBT = map[string]any{"color": "pink"} },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			b := furnitureBundle(t)
			mutate(b)
			var input *InputError
			if err := Write(t.TempDir(), b); !errors.As(err, &input) {
				t.Fatalf("Write error = %v, want *InputError", err)
			}
		})
	}
}
