package main

import (
	"bytes"
	"testing"

	"github.com/df-mc/dragonfly/server/block/cube"
	"github.com/df-mc/dragonfly/server/world"
	"github.com/df-mc/dragonfly/server/world/chunk"
	"github.com/df-mc/dragonfly/server/world/mcdb"
)

func TestVerifyFindsChangedCells(t *testing.T) {
	dir := t.TempDir()
	b := loadTiny(t)
	if err := Write(dir, b); err != nil {
		t.Fatal(err)
	}
	setBlocks(t, dir, world.ChunkPos{0, 0}, func(c *chunk.Chunk) {
		c.SetBlock(1, -37, 1, 0, rid(t, "minecraft:dirt")) // stone wanted
		c.SetBlock(1, -39, 1, 0, rid(t, "minecraft:dirt")) // untouched: not checked
	})
	setBlocks(t, dir, world.ChunkPos{0, -1}, func(c *chunk.Chunk) {
		c.SetBlock(0, -40, 15, 0, rid(t, "minecraft:oak_planks")) // stairs wanted
	})
	list, err := Verify(dir, b)
	if err != nil {
		t.Fatal(err)
	}
	if len(list) != 2 {
		t.Fatalf("mismatches = %+v, want 2", list)
	}
	got := map[cube.Pos]Mismatch{}
	for _, m := range list {
		got[m.Pos] = m
	}
	if m := got[cube.Pos{1, -37, 1}]; m.WantName != "minecraft:stone" || m.GotName != "minecraft:dirt" {
		t.Errorf("mismatch at (1, -37, 1) = %+v", m)
	}
	m := got[cube.Pos{0, -40, -1}]
	if m.WantName != "minecraft:oak_stairs" || m.GotName != "minecraft:oak_planks" ||
		m.WantStates["upside_down_bit"] != uint8(0) || m.WantStates["weirdo_direction"] != int32(3) {
		t.Errorf("mismatch at (0, -40, -1) = %+v", m)
	}
}

func TestVerifyMissingColumns(t *testing.T) {
	dir := t.TempDir()
	if err := withWorld(dir, func(*mcdb.DB) error { return nil }); err != nil {
		t.Fatal(err)
	}
	list, err := Verify(dir, loadTiny(t))
	if err != nil {
		t.Fatal(err)
	}
	if len(list) != 16 {
		t.Fatalf("%d mismatches, want 16 (every non-zero cell)", len(list))
	}
	for _, m := range list {
		if m.GotName != "-" {
			t.Errorf("mismatch %+v: want GotName -", m)
		}
	}
}

func TestVerifyNoWorld(t *testing.T) {
	if _, err := Verify(t.TempDir(), loadTiny(t)); err == nil {
		t.Fatal("Verify of a dir without db/ succeeded")
	}
}

func TestVerifyCLI(t *testing.T) {
	dir := t.TempDir()
	var stderr bytes.Buffer
	if code := run([]string{"write", dir, tinyDir}, &stderr); code != exitOK {
		t.Fatalf("write exit %d; stderr:\n%s", code, &stderr)
	}
	if code := run([]string{"verify", dir, tinyDir}, &stderr); code != exitOK {
		t.Fatalf("verify exit %d; stderr:\n%s", code, &stderr)
	}
	setBlocks(t, dir, world.ChunkPos{0, 0}, func(c *chunk.Chunk) {
		c.SetBlock(1, -37, 1, 0, rid(t, "minecraft:dirt"))
	})
	stderr.Reset()
	if code := run([]string{"verify", dir, tinyDir}, &stderr); code != exitMismatch {
		t.Fatalf("verify exit %d, want %d; stderr:\n%s", code, exitMismatch, &stderr)
	}
	want := "mismatch\t1\t-37\t1\tminecraft:stone\t{}\tminecraft:dirt\t{}\nmayacraft-export: 1 mismatches\n"
	if stderr.String() != want {
		t.Errorf("stderr = %q, want %q", stderr.String(), want)
	}
}
