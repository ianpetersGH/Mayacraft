package main

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/df-mc/dragonfly/server/block/cube"
	"github.com/df-mc/dragonfly/server/world"
	"github.com/df-mc/dragonfly/server/world/chunk"
	"github.com/df-mc/dragonfly/server/world/mcdb"
)

// blockAt returns the layer-0 block name at p in the world at dir, or "-" if its column is absent.
func blockAt(t *testing.T, dir string, p cube.Pos) (name string, biome uint32) {
	t.Helper()
	err := withWorld(dir, func(db *mcdb.DB) error {
		col, err := db.LoadColumn(world.ChunkPos{int32(p[0] >> 4), int32(p[2] >> 4)}, world.Overworld)
		if err != nil {
			name = "-"
			return nil
		}
		x, y, z := uint8(p[0]&15), int16(p[1]), uint8(p[2]&15)
		name, _, _ = world.DefaultBlockRegistry.RuntimeIDToState(col.Chunk.Block(x, y, z, 0))
		biome = col.Chunk.Biome(x, y, z)
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return name, biome
}

// setBlocks stores column pos of the world at dir, built by fill on an empty chunk.
func setBlocks(t *testing.T, dir string, pos world.ChunkPos, fill func(c *chunk.Chunk)) {
	t.Helper()
	err := withWorld(dir, func(db *mcdb.DB) error {
		col, err := db.LoadColumn(pos, world.Overworld)
		if err != nil {
			col = &chunk.Column{Chunk: chunk.New(world.DefaultBlockRegistry, world.Overworld.Range())}
		}
		fill(col.Chunk)
		return db.StoreColumn(pos, world.Overworld, col)
	})
	if err != nil {
		t.Fatal(err)
	}
}

// rid resolves name with no states or fails the test.
func rid(t *testing.T, name string) uint32 {
	t.Helper()
	r, reason := resolveBlock(name, nil)
	if reason != "" {
		t.Fatalf("%s: %s", name, reason)
	}
	return r
}

func TestWriteTinyRoundTrip(t *testing.T) {
	dir := t.TempDir()
	b := loadTiny(t)
	if err := Write(dir, b); err != nil {
		t.Fatalf("Write: %v", err)
	}
	list, err := Verify(dir, b)
	if err != nil || len(list) != 0 {
		t.Fatalf("Verify = %v, %v; want no mismatches", list, err)
	}
	// New columns get the ground layers and biome; untouched cells keep them.
	cells := map[cube.Pos]string{
		{-2, -64, -2}: "minecraft:bedrock", {1, -50, 1}: "minecraft:stone",
		{1, -42, 1}: "minecraft:dirt", {1, -41, -2}: "minecraft:grass_block",
		{-1, -41, -1}: "minecraft:air", {-2, -42, -2}: "minecraft:stone",
		{-2, -39, -2}: "minecraft:oak_log", {1, -40, -1}: "minecraft:oak_stairs",
		{0, -38, 0}: "minecraft:air", {1, -37, 1}: "minecraft:stone",
	}
	for p, want := range cells {
		if got, biome := blockAt(t, dir, p); got != want || biome != 1 {
			t.Errorf("block at %v = %s (biome %d), want %s (biome 1)", p, got, biome, want)
		}
	}
	for _, name := range []string{"level.dat", "levelname.txt"} {
		if _, err := os.Stat(filepath.Join(dir, name)); !errors.Is(err, os.ErrNotExist) {
			t.Errorf("Write left %s behind (err %v)", name, err)
		}
	}
}

func TestWriteKeepsExistingColumn(t *testing.T) {
	dir := t.TempDir()
	setBlocks(t, dir, world.ChunkPos{0, 0}, func(c *chunk.Chunk) {
		c.SetBlock(1, -39, 1, 0, rid(t, "minecraft:diamond_block")) // untouched cell
		c.SetBlock(1, -37, 1, 0, rid(t, "minecraft:diamond_block")) // overwritten by stone
	})
	b := loadTiny(t)
	if err := Write(dir, b); err != nil {
		t.Fatalf("Write: %v", err)
	}
	cells := map[cube.Pos]string{
		{1, -39, 1}: "minecraft:diamond_block", {1, -37, 1}: "minecraft:stone",
		{1, -64, 1}:   "minecraft:air", // the existing column was loaded, not regrown from ground
		{-2, -64, -2}: "minecraft:bedrock",
	}
	for p, want := range cells {
		if got, _ := blockAt(t, dir, p); got != want {
			t.Errorf("block at %v = %s, want %s", p, got, want)
		}
	}
}

// badTiny returns the tiny bundle with two unknown palette entries and an unknown ground layer.
func badTiny(t *testing.T) *Bundle {
	b := loadTiny(t)
	b.Manifest.Palette[2].Name = "minecraft:oak_lgo"
	b.Manifest.Palette[3].States["weirdo_direction"] = 9.0
	b.Manifest.Ground.Layers[0].Name = "minecraft:bedrok"
	return b
}

func TestWriteUnknownBlocksWritesNothing(t *testing.T) {
	dir := t.TempDir()
	err := Write(dir, badTiny(t))
	var off *OffenderError
	if !errors.As(err, &off) {
		t.Fatalf("Write error = %v, want *OffenderError", err)
	}
	want := []string{"palette:2 unknown_name", "palette:3 unknown_state", "ground:0 unknown_name"}
	if len(off.Offenders) != len(want) {
		t.Fatalf("offenders = %+v, want %v", off.Offenders, want)
	}
	for i, o := range off.Offenders {
		if got := o.Where + " " + o.Reason; got != want[i] {
			t.Errorf("offender %d = %q, want %q", i, got, want[i])
		}
	}
	if _, err := os.Stat(filepath.Join(dir, "db")); !errors.Is(err, os.ErrNotExist) {
		t.Errorf("Write created db/ despite unknown blocks (err %v)", err)
	}
}

func TestWriteCLI(t *testing.T) {
	dir := t.TempDir()
	var stderr bytes.Buffer
	if code := run([]string{"write", dir, saveBundle(t, badTiny(t))}, &stderr); code != exitUnknown {
		t.Fatalf("exit %d, want %d; stderr:\n%s", code, exitUnknown, &stderr)
	}
	out := stderr.String()
	for _, s := range []string{
		"offender\tpalette:2\tunknown_name\tminecraft:oak_lgo\t{\"pillar_axis\":\"x\"}\toak_log[axis=x]\n",
		"offender\tground:0\tunknown_name\tminecraft:bedrok\t{\"infiniburn_bit\":false}\t-\n",
		"mayacraft-export: 3 unknown blocks\n",
	} {
		if !strings.Contains(out, s) {
			t.Errorf("stderr lacks %q:\n%s", s, out)
		}
	}
	if code := run([]string{"write", dir, tinyDir}, &stderr); code != exitOK {
		t.Fatalf("write tiny exit %d; stderr:\n%s", code, &stderr)
	}
}

// syntheticBundle is a 128 x 48 x 128 canvas (1 048 576 cells, all non-zero) over 64 columns.
func syntheticBundle(t testing.TB) *Bundle {
	b := loadTiny(t)
	m := &b.Manifest
	m.Width, m.Height, m.Depth, m.Origin = 128, 48, 128, [3]int{-64, -48, -64}
	b.Voxels = make([]uint16, m.Width*(m.Height+m.YOffset)*m.Depth)
	for n := range b.Voxels {
		b.Voxels[n] = uint16(1 + n%4)
	}
	return b
}

func BenchmarkWrite(bm *testing.B) {
	b := syntheticBundle(bm)
	var blocks int
	bm.ResetTimer()
	for range bm.N {
		bm.StopTimer()
		dir := bm.TempDir()
		bm.StartTimer()
		if err := Write(dir, b); err != nil {
			bm.Fatal(err)
		}
		blocks += len(b.Voxels)
	}
	bm.ReportMetric(float64(blocks)/bm.Elapsed().Seconds(), "blocks/s")
}
