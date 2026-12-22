package main

import (
	"errors"
	"fmt"
	"regexp"

	"github.com/df-mc/dragonfly/server/world"
	"github.com/df-mc/dragonfly/server/world/mcdb"
	"github.com/df-mc/goleveldb/leveldb"
)

// maxHeightsSide caps each side of a `heights` area, in blocks.
const maxHeightsSide = 1024

// Area is an inclusive overworld rectangle of block columns, X0 <= X1 and Z0 <= Z1.
type Area struct{ X0, Z0, X1, Z1 int }

// HeightsReport is what `heights` prints (FORMAT.md "Heights"): each column as
// [x, z, top y, top name, ground y, ground name], and the chunks the world lacks as [cx, cz].
type HeightsReport struct {
	Columns []any      `json:"columns"`
	Missing [][2]int32 `json:"missing_chunks"`
}

// Heights reads every column of area in the world at worldDir: its highest non-air block, and
// the highest one below it whose name through does not match (nil: the same block). An empty
// column reports y -64 and minecraft:air. Example: Heights("world", Area{0, 0, 15, 15}, nil).
func Heights(worldDir string, a Area, through *regexp.Regexp) (HeightsReport, error) {
	report := HeightsReport{Columns: []any{}, Missing: [][2]int32{}}
	if a.X0 > a.X1 || a.Z0 > a.Z1 || a.X1-a.X0 >= maxHeightsSide || a.Z1-a.Z0 >= maxHeightsSide {
		return report, &InputError{fmt.Errorf("heights area %v: need x0 <= x1, z0 <= z1 and sides up to %d", a, maxHeightsSide)}
	}
	err := withWorld(worldDir, func(db *mcdb.DB) error {
		for cx := a.X0 >> 4; cx <= a.X1>>4; cx++ {
			for cz := a.Z0 >> 4; cz <= a.Z1>>4; cz++ {
				if err := chunkHeights(db, a, cx, cz, newSkipper(through), &report); err != nil {
					return err
				}
			}
		}
		return nil
	})
	return report, err
}

// chunkHeights appends chunk (cx, cz)'s columns inside a to report, or the chunk to Missing.
func chunkHeights(db *mcdb.DB, a Area, cx, cz int, skip *skipper, report *HeightsReport) error {
	pos := world.ChunkPos{int32(cx), int32(cz)}
	col, err := db.LoadColumn(pos, world.Overworld)
	if errors.Is(err, leveldb.ErrNotFound) {
		report.Missing = append(report.Missing, [2]int32(pos))
		return nil
	} else if err != nil {
		return err
	}
	low := int16(world.Overworld.Range().Min())
	for x := max(a.X0, cx*16); x <= min(a.X1, cx*16+15); x++ {
		for z := max(a.Z0, cz*16); z <= min(a.Z1, cz*16+15); z++ {
			lx, lz := uint8(x&15), uint8(z&15)
			top := col.Chunk.HighestBlock(lx, lz)
			ground := top
			for ground > low && skip.passes(col.Chunk.Block(lx, ground, lz, 0)) {
				ground--
			}
			report.Columns = append(report.Columns, []any{x, z, int(top), skip.name(col.Chunk.Block(lx, top, lz, 0)),
				int(ground), skip.name(col.Chunk.Block(lx, ground, lz, 0))})
		}
	}
	return nil
}

// skipper says whether a block is air or matches through, caching by runtime ID.
type skipper struct {
	through *regexp.Regexp
	cache   map[uint32]bool
}

func newSkipper(through *regexp.Regexp) *skipper {
	return &skipper{through: through, cache: map[uint32]bool{}}
}

// passes reports whether the ground search goes through rid: air, or a name through matches.
func (s *skipper) passes(rid uint32) bool {
	if s.through == nil {
		return false
	}
	pass, ok := s.cache[rid]
	if !ok {
		name := s.name(rid)
		pass = name == "minecraft:air" || s.through.MatchString(name)
		s.cache[rid] = pass
	}
	return pass
}

// name returns rid's Bedrock block name.
func (s *skipper) name(rid uint32) string {
	name, _, _ := world.DefaultBlockRegistry.RuntimeIDToState(rid)
	return name
}
