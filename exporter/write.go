package main

import (
	"errors"
	"fmt"
	"log/slog"
	"maps"

	"github.com/df-mc/dragonfly/server/block/cube"
	"github.com/df-mc/dragonfly/server/world"
	"github.com/df-mc/dragonfly/server/world/chunk"
	"github.com/df-mc/dragonfly/server/world/mcdb"
	"github.com/df-mc/goleveldb/leveldb"
)

// Write places every non-zero voxel of b into the world at worldDir, creating missing columns
// from b.Manifest.Ground. It resolves all blocks first and returns an *OffenderError (exit 4)
// before writing anything if any fail. Resolution needs world.DefaultBlockRegistry finalized.
// Example: Write("data/worlds/library/castle", b).
func Write(worldDir string, b *Bundle) error {
	rids, err := resolvePalette(b.Manifest.Palette)
	groundIDs, gerr := resolveGround(b.Manifest.Ground)
	if err = joinOffenders(err, gerr); err != nil {
		return err
	}
	ents, err := blockEntities(b.Manifest.Palette)
	if err != nil {
		return err
	}
	air := world.DefaultBlockRegistry.AirRuntimeID()
	return withWorld(worldDir, func(db *mcdb.DB) error {
		for _, span := range bundleColumns(b) {
			col, err := loadColumn(db, span.pos, b.Manifest.Ground, groundIDs)
			if err != nil {
				return err
			}
			writeSpan(col, span, b, rids, ents, air)
			col.Chunk.Compact()
			if err := db.StoreColumn(span.pos, world.Overworld, col); err != nil {
				return err
			}
		}
		return nil
	})
}

// writeSpan sets every non-zero voxel of span in col (layer 1 to air) and replaces the block
// entities at those positions with the new blocks' own, if they have one (ents[v] != nil).
func writeSpan(col *chunk.Column, span columnSpan, b *Bundle, rids []uint32, ents []map[string]any, air uint32) {
	written := make(map[cube.Pos]bool)
	var added []chunk.BlockEntity
	span.each(b, func(p cube.Pos, v uint16) {
		x, y, z := uint8(p[0]&15), int16(p[1]), uint8(p[2]&15)
		col.Chunk.SetBlock(x, y, z, 0, rids[v])
		col.Chunk.SetBlock(x, y, z, 1, air)
		if len(col.BlockEntities) > 0 {
			written[p] = true
		}
		if ents[v] != nil {
			added = append(added, chunk.BlockEntity{Pos: p, Data: maps.Clone(ents[v])})
		}
	})
	kept := col.BlockEntities[:0]
	for _, be := range col.BlockEntities {
		if !written[be.Pos] {
			kept = append(kept, be)
		}
	}
	col.BlockEntities = append(kept, added...)
}

// Offender is a palette entry or ground layer that does not resolve to a registered state.
type Offender struct {
	Where  string // "palette:<index>" or "ground:<layer index>"
	Reason string // "unknown_name" or "unknown_state"
	Name   string
	States map[string]any
	ID     string // palette id, "-" for ground layers
}

// OffenderError lists every offender; main prints them and exits 4.
type OffenderError struct {
	Offenders []Offender
}

// Error summarises the offenders. Example: "3 unknown blocks".
func (e *OffenderError) Error() string {
	if len(e.Offenders) == 1 {
		return "1 unknown block"
	}
	return fmt.Sprintf("%d unknown blocks", len(e.Offenders))
}

// resolveBlock returns the runtime ID of name with JSON-typed states, matched exactly with
// world.BlockByName, or the offender reason ("unknown_name" or "unknown_state") on a miss.
// Example: resolveBlock("minecraft:stone", nil) -> (rid, "").
func resolveBlock(name string, states map[string]any) (uint32, string) {
	reg := world.DefaultBlockRegistry
	props, err := toBedrockStates(states)
	if err == nil {
		if blk, ok := world.BlockByName(name, props); ok {
			return world.BlockRuntimeID(blk), ""
		}
	}
	if _, known := reg.StateToRuntimeID(name, nil); !known {
		return 0, "unknown_name"
	}
	return 0, "unknown_state"
}

// resolvePalette returns the runtime ID of every palette entry (index 0 maps to 0), or an
// *OffenderError listing every entry that does not resolve.
func resolvePalette(palette []*PaletteEntry) ([]uint32, error) {
	rids := make([]uint32, len(palette))
	var offenders []Offender
	for i, e := range palette {
		if e == nil {
			continue
		}
		rid, reason := resolveBlock(e.Name, e.States)
		if reason != "" {
			where := fmt.Sprintf("palette:%d", i)
			offenders = append(offenders, Offender{where, reason, e.Name, e.States, e.ID})
		}
		rids[i] = rid
	}
	if offenders != nil {
		return nil, &OffenderError{offenders}
	}
	return rids, nil
}

// resolveGround returns the runtime ID of every ground layer, or an *OffenderError listing
// every layer that does not resolve. Example: resolveGround(m.Ground).
func resolveGround(g Ground) ([]uint32, error) {
	rids := make([]uint32, len(g.Layers))
	var offenders []Offender
	for i, l := range g.Layers {
		rid, reason := resolveBlock(l.Name, l.States)
		if reason != "" {
			where := fmt.Sprintf("ground:%d", i)
			offenders = append(offenders, Offender{where, reason, l.Name, l.States, "-"})
		}
		rids[i] = rid
	}
	if offenders != nil {
		return nil, &OffenderError{offenders}
	}
	return rids, nil
}

// joinOffenders merges two resolution errors into one *OffenderError (nil if both are nil).
func joinOffenders(errs ...error) error {
	var all []Offender
	for _, err := range errs {
		var off *OffenderError
		if errors.As(err, &off) {
			all = append(all, off.Offenders...)
		} else if err != nil {
			return err
		}
	}
	if all == nil {
		return nil
	}
	return &OffenderError{all}
}

// groundColumn returns a new column filled with ground, for a chunk the world does not have.
func groundColumn(g Ground, rids []uint32) *chunk.Column {
	r := world.Overworld.Range()
	c := chunk.New(world.DefaultBlockRegistry, r)
	y := int16(r.Min())
	for i, l := range g.Layers {
		for n := 0; n < l.Count; n, y = n+1, y+1 {
			for x := uint8(0); x < 16; x++ {
				for z := uint8(0); z < 16; z++ {
					c.SetBlock(x, y, z, 0, rids[i])
				}
			}
		}
	}
	for y := int16(r.Min()); y <= int16(r.Max()); y++ {
		for x := uint8(0); x < 16; x++ {
			for z := uint8(0); z < 16; z++ {
				c.SetBiome(x, y, z, uint32(g.Biome.ID))
			}
		}
	}
	return &chunk.Column{Chunk: c}
}

// openWorld opens (or creates) the LevelDB world at dir.
func openWorld(dir string) (*mcdb.DB, error) {
	conf := mcdb.Config{Log: slog.New(slog.DiscardHandler), Blocks: world.DefaultBlockRegistry}
	db, err := conf.Open(dir)
	if err != nil {
		return nil, fmt.Errorf("open world %s: %w", dir, err)
	}
	return db, nil
}

// loadColumn loads the overworld column, or creates one from the resolved ground if absent.
func loadColumn(db *mcdb.DB, pos world.ChunkPos, g Ground, rids []uint32) (*chunk.Column, error) {
	col, err := db.LoadColumn(pos, world.Overworld)
	if errors.Is(err, leveldb.ErrNotFound) {
		return groundColumn(g, rids), nil
	}
	return col, err
}
