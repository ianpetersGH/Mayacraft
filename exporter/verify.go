package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"

	"github.com/df-mc/dragonfly/server/block/cube"
	"github.com/df-mc/dragonfly/server/world"
	"github.com/df-mc/dragonfly/server/world/mcdb"
	"github.com/df-mc/goleveldb/leveldb"
)

// Mismatch is one non-zero voxel whose block in the world differs from the bundle.
type Mismatch struct {
	Pos        cube.Pos
	WantName   string
	WantStates map[string]any
	GotName    string
	GotStates  map[string]any
}

// Verify reads layer 0 at every non-zero voxel of b in the world at worldDir and returns the
// mismatches (empty when the world matches). Example: Verify("data/worlds/library/castle", b).
func Verify(worldDir string, b *Bundle) ([]Mismatch, error) {
	rids, err := resolvePalette(b.Manifest.Palette)
	if err != nil {
		return nil, err
	}
	if _, err := os.Stat(filepath.Join(worldDir, "db")); err != nil {
		return nil, fmt.Errorf("verify: %w", err)
	}
	var list []Mismatch
	err = withWorld(worldDir, func(db *mcdb.DB) error {
		for _, span := range bundleColumns(b) {
			col, err := db.LoadColumn(span.pos, world.Overworld)
			missing := errors.Is(err, leveldb.ErrNotFound)
			if err != nil && !missing {
				return err
			}
			span.each(b, func(p cube.Pos, v uint16) {
				got := uint32(0)
				if !missing {
					got = col.Chunk.Block(uint8(p[0]&15), int16(p[1]), uint8(p[2]&15), 0)
					if got == rids[v] {
						return
					}
				}
				list = append(list, newMismatch(p, b.Manifest.Palette[v], got, missing))
			})
		}
		return nil
	})
	return list, err
}

// newMismatch describes the cell at p: wanted entry e, got runtime ID got ("-" if the column
// is missing from the world).
func newMismatch(p cube.Pos, e *PaletteEntry, got uint32, missing bool) Mismatch {
	want, _ := toBedrockStates(e.States)
	m := Mismatch{Pos: p, WantName: e.Name, WantStates: want, GotName: "-"}
	if !missing {
		m.GotName, m.GotStates, _ = world.DefaultBlockRegistry.RuntimeIDToState(got)
	}
	return m
}

// columnSpan is the part of a bundle inside one chunk column: array indices i in [i0, i1)
// and k in [k0, k1), all rows j.
type columnSpan struct {
	pos            world.ChunkPos
	i0, i1, k0, k1 int
}

// axisSpan is one chunk coordinate c and the array indices [lo, hi) of a bundle axis in it.
type axisSpan struct{ c, lo, hi int }

// chunkSpans splits a bundle axis of size cells starting at world coordinate origin by chunk.
func chunkSpans(origin, size int) []axisSpan {
	var out []axisSpan
	for lo := 0; lo < size; {
		c := (origin + lo) >> 4
		hi := min(size, (c+1)*16-origin)
		out = append(out, axisSpan{c, lo, hi})
		lo = hi
	}
	return out
}

// bundleColumns returns the chunk columns of b that hold at least one non-zero voxel.
// Example: bundleColumns(b) for the tiny bundle -> the four chunks around (0, 0).
func bundleColumns(b *Bundle) []columnSpan {
	m := &b.Manifest
	var out []columnSpan
	for _, xs := range chunkSpans(m.Origin[0], m.Width) {
		for _, zs := range chunkSpans(m.Origin[2], m.Depth) {
			s := columnSpan{world.ChunkPos{int32(xs.c), int32(zs.c)}, xs.lo, xs.hi, zs.lo, zs.hi}
			if s.nonEmpty(b) {
				out = append(out, s)
			}
		}
	}
	return out
}

// nonEmpty reports whether the span holds at least one non-zero voxel.
func (s columnSpan) nonEmpty(b *Bundle) bool {
	rows := b.Manifest.Height + b.Manifest.YOffset
	for i := s.i0; i < s.i1; i++ {
		for j := 0; j < rows; j++ {
			base := (i*rows + j) * b.Manifest.Depth
			for _, v := range b.Voxels[base+s.k0 : base+s.k1] {
				if v != 0 {
					return true
				}
			}
		}
	}
	return false
}

// each calls fn with the world position and value of every non-zero voxel in the span.
func (s columnSpan) each(b *Bundle, fn func(p cube.Pos, v uint16)) {
	m := &b.Manifest
	rows := m.Height + m.YOffset
	for i := s.i0; i < s.i1; i++ {
		for j := 0; j < rows; j++ {
			base := (i*rows + j) * m.Depth
			for k := s.k0; k < s.k1; k++ {
				if v := b.Voxels[base+k]; v != 0 {
					fn(cube.Pos{m.Origin[0] + i, m.Origin[1] + j - m.YOffset, m.Origin[2] + k}, v)
				}
			}
		}
	}
}

// withWorld opens the world at dir, runs fn and closes it. level.dat and levelname.txt are
// restored byte for byte afterwards (or removed if absent before): mcdb rewrites them on Close,
// which would drop level.dat fields Dragonfly does not model.
func withWorld(dir string, fn func(*mcdb.DB) error) (err error) {
	restore, err := keepLevelFiles(dir)
	if err != nil {
		return err
	}
	defer func() { err = errors.Join(err, restore()) }()
	if err := prepareLevelFile(dir); err != nil {
		return err
	}
	db, err := openWorld(dir)
	if err != nil {
		return err
	}
	err = fn(db)
	return errors.Join(err, db.Close())
}

// keepLevelFiles snapshots dir's level.dat and levelname.txt and returns a func restoring them.
func keepLevelFiles(dir string) (func() error, error) {
	saved := map[string][]byte{}
	for _, name := range []string{"level.dat", "levelname.txt"} {
		data, err := os.ReadFile(filepath.Join(dir, name))
		if err != nil && !errors.Is(err, os.ErrNotExist) {
			return nil, err
		}
		saved[name] = data // nil when absent
	}
	return func() error {
		var errs []error
		for name, data := range saved {
			path := filepath.Join(dir, name)
			if data == nil {
				if err := os.Remove(path); err != nil && !errors.Is(err, os.ErrNotExist) {
					errs = append(errs, err)
				}
				continue
			}
			errs = append(errs, os.WriteFile(path, data, 0o644))
		}
		return errors.Join(errs...)
	}, nil
}
