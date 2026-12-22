package main

import (
	"encoding/json"
	"fmt"
	"maps"
	"math"
	"strconv"
)

// blockEntityDefaults lists the blocks that are written with a block entity, keyed by Bedrock
// name: their block-entity id and default tags. The exporter does not register Dragonfly's block
// implementations, so it cannot ask a block for its NBT and names them here.
var blockEntityDefaults = map[string]map[string]any{
	"minecraft:bed":   {"id": "Bed", "color": uint8(14), "isMovable": uint8(1)},
	"minecraft:chest": {"id": "Chest", "Findable": uint8(0), "isMovable": uint8(1)},
}

// blockEntities returns, for each palette index, the block-entity NBT stored with that block:
// its blockEntityDefaults with the entry's "nbt" tags laid over them, or nil for blocks without
// one (FORMAT.md "Block entities"). An "nbt" tag the block does not have, or a value that does
// not fit its type, is invalid input (exit 3).
// Example: a bed entry with "nbt": {"color": 6} -> {"id": "Bed", "color": uint8(6), ...}.
func blockEntities(palette []*PaletteEntry) ([]map[string]any, error) {
	out := make([]map[string]any, len(palette))
	for i, e := range palette {
		if e == nil {
			continue
		}
		defaults, ok := blockEntityDefaults[e.Name]
		if !ok {
			if len(e.NBT) > 0 {
				return nil, invalidf("palette:%d: %s has no block entity for nbt", i, e.Name)
			}
			continue
		}
		data := maps.Clone(defaults)
		for k, v := range e.NBT {
			have, known := data[k]
			if !known {
				return nil, invalidf("palette:%d: %s has no nbt tag %q", i, e.Name, k)
			}
			typed, err := nbtLike(have, v)
			if err != nil {
				return nil, invalidf("palette:%d: nbt %q: %v", i, k, err)
			}
			data[k] = typed
		}
		out[i] = data
	}
	return out, nil
}

// nbtLike converts the JSON value v to the Go type of the existing tag value have (string,
// uint8 or int32). Example: nbtLike(uint8(14), json.Number("6")) -> uint8(6).
func nbtLike(have, v any) (any, error) {
	if s, ok := v.(string); ok {
		if _, want := have.(string); want {
			return s, nil
		}
		return nil, fmt.Errorf("string %q for a %T tag", s, have)
	}
	n, err := jsonInt(v)
	if err != nil {
		return nil, err
	}
	switch have.(type) {
	case uint8:
		if n >= 0 && n <= math.MaxUint8 {
			return uint8(n), nil
		}
	case int32:
		if n >= math.MinInt32 && n <= math.MaxInt32 {
			return int32(n), nil
		}
	}
	return nil, fmt.Errorf("%v does not fit a %T tag", v, have)
}

// jsonInt reads a JSON integer (a json.Number).
func jsonInt(v any) (int64, error) {
	if val, ok := v.(json.Number); ok {
		return strconv.ParseInt(string(val), 10, 64)
	}
	return 0, fmt.Errorf("unsupported value %v", v)
}
