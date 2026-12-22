package main

import (
	"errors"
	"path/filepath"
	"reflect"
	"regexp"
	"testing"

	"github.com/df-mc/dragonfly/server/world"
	"github.com/df-mc/dragonfly/server/world/chunk"
)

func TestHeightsColumnsAndMissingChunks(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "world")
	stone, dirt := rid(t, "minecraft:stone"), rid(t, "minecraft:dirt")
	setBlocks(t, dir, world.ChunkPos{0, 0}, func(c *chunk.Chunk) {
		for x := uint8(0); x < 16; x++ {
			for z := uint8(0); z < 16; z++ {
				c.SetBlock(x, -41, z, 0, dirt)
			}
		}
		c.SetBlock(3, 10, 5, 0, stone)
	})
	report, err := Heights(dir, Area{X0: 2, Z0: 5, X1: 17, Z1: 6}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(report.Columns) != 28 {
		t.Fatalf("got %d columns, want 14 x 2", len(report.Columns))
	}
	first, peak := report.Columns[0].([]any), report.Columns[2].([]any)
	want := []any{2, 5, -41, "minecraft:dirt", -41, "minecraft:dirt"}
	if !reflect.DeepEqual(first, want) {
		t.Errorf("first column = %v, want %v", first, want)
	}
	want = []any{3, 5, 10, "minecraft:stone", 10, "minecraft:stone"}
	if !reflect.DeepEqual(peak, want) {
		t.Errorf("column (3, 5) = %v, want %v", peak, want)
	}
	if len(report.Missing) != 1 || report.Missing[0] != [2]int32{1, 0} {
		t.Errorf("missing chunks = %v, want [[1 0]]", report.Missing)
	}
}

func TestHeightsGroundPassesThroughMatchingBlocks(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "world")
	dirt, glass := rid(t, "minecraft:dirt"), rid(t, "minecraft:glass")
	setBlocks(t, dir, world.ChunkPos{0, 0}, func(c *chunk.Chunk) {
		c.SetBlock(0, -41, 0, 0, dirt)
		c.SetBlock(0, -35, 0, 0, glass) // a canopy with air below it
		c.SetBlock(1, -41, 0, 0, dirt)
		c.SetBlock(1, -40, 0, 0, glass) // a stack resting on the ground
		c.SetBlock(1, -39, 0, 0, glass)
	})
	report, err := Heights(dir, Area{X0: 0, Z0: 0, X1: 1, Z1: 0}, regexp.MustCompile(`glass`))
	if err != nil {
		t.Fatal(err)
	}
	want := []any{
		[]any{0, 0, -35, "minecraft:glass", -41, "minecraft:dirt"},
		[]any{1, 0, -39, "minecraft:glass", -41, "minecraft:dirt"},
	}
	if !reflect.DeepEqual(report.Columns, want) {
		t.Errorf("columns = %v, want %v", report.Columns, want)
	}
}

func TestHeightsRejectsBadAreas(t *testing.T) {
	for _, a := range []Area{{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, maxHeightsSide, 0}} {
		var in *InputError
		if _, err := Heights(t.TempDir(), a, nil); !errors.As(err, &in) {
			t.Errorf("area %v: want *InputError, got %v", a, err)
		}
	}
}
