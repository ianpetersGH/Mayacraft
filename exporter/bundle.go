package main

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strconv"

	"github.com/df-mc/dragonfly/server/block/cube"
)

// PaletteEntry is one manifest palette block: the script's palette id (for messages), the
// Bedrock name and complete states that are written, and optional block-entity tags.
type PaletteEntry struct {
	ID     string         `json:"id"`
	Name   string         `json:"name"`
	States map[string]any `json:"states"`
	NBT    map[string]any `json:"nbt,omitempty"`
}

// Manifest is export/manifest.json (FORMAT.md "Bundle"). Palette[0] is nil: value 0 is
// untouched and never written.
type Manifest struct {
	Format  int             `json:"format"`
	Width   int             `json:"width"`
	Height  int             `json:"height"`
	Depth   int             `json:"depth"`
	YOffset int             `json:"y_offset"`
	Origin  [3]int          `json:"origin"` // world position of canvas cell (0, 0, 0)
	Basemap string          `json:"basemap"`
	Ground  Ground          `json:"ground"`
	Palette []*PaletteEntry `json:"palette"`
}

// Bundle is a loaded export bundle: the manifest plus the voxels in C order [x][y][z], with
// len(Voxels) == Width * (Height+YOffset) * Depth.
type Bundle struct {
	Manifest Manifest
	Voxels   []uint16
}

// Bundle limits: the fixed y_offset and the overworld's y range [worldMinY, worldMaxY).
const (
	bundleYOffset = 16
	worldMinY     = -64
	worldMaxY     = 320
)

// invalidf returns an *InputError (exit 3) with a formatted message.
func invalidf(format string, args ...any) error {
	return &InputError{fmt.Errorf(format, args...)}
}

// LoadBundle reads and validates manifest.json and voxels.bin in dir.
// Example: LoadBundle("data/jobs/7f3a/export").
func LoadBundle(dir string) (*Bundle, error) {
	raw, err := os.ReadFile(filepath.Join(dir, "manifest.json"))
	if err != nil {
		return nil, fmt.Errorf("read manifest: %w", err)
	}
	b := &Bundle{}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber() // keep state literals exact so 1.0 or 3e0 is rejected, not read as 1 or 3
	if err := dec.Decode(&b.Manifest); err != nil {
		return nil, invalidf("manifest.json: %v", err)
	}
	if err := checkManifest(&b.Manifest); err != nil {
		return nil, err
	}
	data, err := os.ReadFile(filepath.Join(dir, "voxels.bin"))
	if err != nil {
		return nil, fmt.Errorf("read voxels: %w", err)
	}
	m := &b.Manifest
	cells := m.Width * (m.Height + m.YOffset) * m.Depth
	if len(data) != 2*cells {
		return nil, invalidf("voxels.bin has %d bytes, want %d", len(data), 2*cells)
	}
	b.Voxels = make([]uint16, cells)
	for n := range b.Voxels {
		b.Voxels[n] = binary.LittleEndian.Uint16(data[2*n:])
	}
	if err := b.checkVoxels(); err != nil {
		return nil, err
	}
	return b, nil
}

// checkManifest validates the manifest's format, sizes, palette and ground (exit 3 on failure).
func checkManifest(m *Manifest) error {
	if m.Format != 1 {
		return invalidf("manifest format %d, want 1", m.Format)
	}
	if m.YOffset != bundleYOffset {
		return invalidf("y_offset %d, want %d", m.YOffset, bundleYOffset)
	}
	for _, side := range []int{m.Width, m.Height, m.Depth} {
		if side < 1 {
			return invalidf("canvas size %dx%dx%d out of range", m.Width, m.Height, m.Depth)
		}
	}
	if len(m.Palette) < 1 {
		return invalidf("palette is empty")
	}
	if m.Palette[0] != nil {
		return invalidf("palette:0 must be null")
	}
	for i, e := range m.Palette[1:] {
		if e == nil {
			return invalidf("palette:%d is null", i+1)
		}
		if _, err := toBedrockStates(e.States); err != nil {
			return invalidf("palette:%d: %v", i+1, err)
		}
	}
	return checkGround(m.Ground)
}

// checkGround validates ground layer counts, their total height and their state types.
func checkGround(g Ground) error {
	total := 0
	for i, l := range g.Layers {
		if l.Count < 1 {
			return invalidf("ground:%d count %d, want >= 1", i, l.Count)
		}
		if _, err := toBedrockStates(l.States); err != nil {
			return invalidf("ground:%d: %v", i, err)
		}
		total += l.Count
	}
	if total > worldMaxY-worldMinY {
		return invalidf("ground layers are %d blocks tall, max %d", total, worldMaxY-worldMinY)
	}
	return nil
}

// checkVoxels rejects values outside the palette and non-zero cells outside the world's y range.
func (b *Bundle) checkVoxels() error {
	n := len(b.Manifest.Palette)
	for idx, v := range b.Voxels {
		if int(v) >= n {
			return invalidf("voxel %d has value %d, palette has %d entries", idx, v, n)
		}
	}
	m := &b.Manifest
	for j := 0; j < m.Height+m.YOffset; j++ {
		if y := m.Origin[1] + j - m.YOffset; y >= worldMinY && y < worldMaxY {
			continue
		}
		for i := 0; i < m.Width; i++ {
			for k := 0; k < m.Depth; k++ {
				if b.At(i, j, k) != 0 {
					return invalidf("cell %v is outside world y [%d, %d)", b.WorldPos(i, j, k), worldMinY, worldMaxY)
				}
			}
		}
	}
	return nil
}

// At returns the palette index at array indices (i, j, k), where j = local y + YOffset.
// Example: b.At(0, 16, 0) is canvas cell (0, 0, 0).
func (b *Bundle) At(i, j, k int) uint16 {
	m := &b.Manifest
	return b.Voxels[(i*(m.Height+m.YOffset)+j)*m.Depth+k]
}

// WorldPos returns the world position of array indices (i, j, k).
// Example: b.WorldPos(0, 16, 0) == cube.Pos(b.Manifest.Origin).
func (b *Bundle) WorldPos(i, j, k int) cube.Pos {
	o := b.Manifest.Origin
	return cube.Pos{o[0] + i, o[1] + j - b.Manifest.YOffset, o[2] + k}
}

// toBedrockStates converts JSON-decoded states to Bedrock types: integer literals (json.Number
// from a UseNumber decoder) and integral float64s to int32,
// bools to byte 1/0, strings unchanged; anything else is an error. nil becomes an empty map.
// Example: toBedrockStates(map[string]any{"upside_down_bit": false}) -> {"upside_down_bit": uint8(0)}.
func toBedrockStates(states map[string]any) (map[string]any, error) {
	out := make(map[string]any, len(states))
	for k, v := range states {
		switch val := v.(type) {
		case string:
			out[k] = val
		case bool:
			out[k] = uint8(0)
			if val {
				out[k] = uint8(1)
			}
		case json.Number:
			n, err := strconv.ParseInt(string(val), 10, 32)
			if err != nil {
				return nil, fmt.Errorf("state %q: %v is not an int32", k, val)
			}
			out[k] = int32(n)
		default:
			return nil, fmt.Errorf("state %q: unsupported value %v", k, v)
		}
	}
	return out, nil
}
