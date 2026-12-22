package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"

	"github.com/df-mc/dragonfly/server/world/mcdb/leveldat"
)

// Layer is one ground layer: Count blocks of Name with States, stacked bottom to top from the
// world floor (y -64). States hold JSON-decoded values (float64, bool or string); FORMAT.md
// "Block states" gives the Bedrock types they convert to. Shared by LevelSpec and Manifest.
type Layer struct {
	Name   string         `json:"name"`
	States map[string]any `json:"states"`
	Count  int            `json:"count"`
}

// Biome is the Bedrock biome of the ground. ID is authoritative; Name is for humans only.
type Biome struct {
	ID   int    `json:"id"`
	Name string `json:"name"`
}

// Ground is a basemap resolved to Bedrock: its layers, bottom to top, and its biome.
type Ground struct {
	Layers []Layer `json:"layers"`
	Biome  Biome   `json:"biome"`
}

// LevelSpec is the JSON that `new-world --spec level.json <dir>` takes (FORMAT.md "Level spec").
// Generator 2 (flat) needs Spawn and Ground. Generator 1 (infinite: Bedrock's own terrain) needs
// Seed and takes no Ground; a nil Spawn uses BDS's all-MinInt32 unset position.
type LevelSpec struct {
	Format      int            `json:"format"`
	LevelName   string         `json:"level_name"`
	Spawn       *[3]int32      `json:"spawn"` // world x, y, z
	GameType    int32          `json:"game_type"`
	Difficulty  int32          `json:"difficulty"`
	Cheats      bool           `json:"cheats"`
	BonusChest  bool           `json:"bonus_chest"`
	StartingMap bool           `json:"starting_map"`
	GameRules   map[string]any `json:"game_rules"` // see gameRules
	Generator   int32          `json:"generator"`
	Seed        *int64         `json:"seed"`
	Ground      *Ground        `json:"ground"`
}

// LoadLevelSpec reads and validates a level spec file. Example: LoadLevelSpec("level.json").
func LoadLevelSpec(path string) (LevelSpec, error) {
	var spec LevelSpec
	data, err := os.ReadFile(path)
	if err != nil {
		return spec, fmt.Errorf("read level spec: %w", err)
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	dec.UseNumber() // exact state literals; see toBedrockStates
	if err := dec.Decode(&spec); err != nil {
		return spec, &InputError{fmt.Errorf("level spec %s: %w", path, err)}
	}
	return spec, validateLevelSpec(spec)
}

// NewWorld creates dir (if missing) and writes level.dat and levelname.txt from spec, with no
// db/. Example: NewWorld(spec, "data/worlds/library/2026-10-03-castle").
func NewWorld(spec LevelSpec, dir string) error {
	if spec.Ground != nil {
		if err := checkGround(*spec.Ground); err != nil {
			return err
		}
		if _, err := resolveGround(*spec.Ground); err != nil {
			return err
		}
	}
	levelPath := filepath.Join(dir, "level.dat")
	if _, err := os.Stat(levelPath); err == nil {
		return &InputError{fmt.Errorf("%s already exists", levelPath)}
	}
	data, err := levelData(spec)
	if err != nil {
		return err
	}
	var ldat leveldat.LevelDat
	if err := ldat.Marshal(*data); err != nil {
		return err
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return fmt.Errorf("create world dir: %w", err)
	}
	if err := ldat.WriteFile(levelPath); err != nil {
		return err
	}
	return os.WriteFile(filepath.Join(dir, "levelname.txt"), []byte(spec.LevelName), 0o644)
}

// flatWorld is FlatWorldLayers; field order is the key order BDS writes. Layer maps marshal
// with sorted keys, which is BDS's order too: block_name, count.
type flatWorld struct {
	BiomeID          int              `json:"biome_id"`
	BlockLayers      []map[string]any `json:"block_layers"`
	EncodingVersion  int              `json:"encoding_version"`
	StructureOptions *struct{}        `json:"structure_options"`
	WorldVersion     string           `json:"world_version"`
}

// FlatWorldLayers renders g as the level.dat FlatWorldLayers JSON string (FORMAT.md).
// Example: FlatWorldLayers(spec.Ground) -> `{"biome_id":1,"block_layers":[...],...}`.
func FlatWorldLayers(g Ground) (string, error) {
	fw := flatWorld{BiomeID: g.Biome.ID, EncodingVersion: 6, WorldVersion: "version.post_1_18"}
	for _, l := range g.Layers {
		fw.BlockLayers = append(fw.BlockLayers, map[string]any{"block_name": l.Name, "count": l.Count})
	}
	out, err := json.Marshal(fw)
	if err != nil {
		return "", fmt.Errorf("encode FlatWorldLayers: %w", err)
	}
	return string(out), nil
}

// levelData builds the level.dat contents for spec on top of Dragonfly's defaults.
func levelData(spec LevelSpec) (*leveldat.Data, error) {
	d := &leveldat.Data{}
	d.FillDefault()
	if spec.Ground != nil {
		layers, err := FlatWorldLayers(*spec.Ground)
		if err != nil {
			return nil, err
		}
		d.FlatWorldLayers = layers
	}
	if spec.Spawn != nil {
		d.SpawnX, d.SpawnY, d.SpawnZ = spec.Spawn[0], spec.Spawn[1], spec.Spawn[2]
	} else if spec.Generator == 1 {
		// Only the all-min position asks BDS to choose native spawn X/Z and bonus-chest placement.
		d.SpawnX, d.SpawnY, d.SpawnZ = math.MinInt32, math.MinInt32, math.MinInt32
	}
	if spec.Seed != nil {
		d.RandomSeed = *spec.Seed
	}
	d.LevelName = spec.LevelName
	d.GameType, d.Difficulty, d.Generator = spec.GameType, spec.Difficulty, spec.Generator
	d.CheatsEnabled, d.CommandsEnabled = spec.Cheats, spec.Cheats
	d.BonusChestEnabled, d.StartWithMapEnabled = spec.BonusChest, spec.StartingMap
	setGameRules(d, spec.GameRules)
	// Clear skies: FillDefault starts a world raining with thunder.
	d.RainLevel, d.LightningLevel = 0, 0
	// New players join as members (1). FillDefault leaves this world default at 0, visitor, which
	// overrides the server's default-player-permission-level: no building, breaking or doors.
	d.PlayerPermissionsLevel = 1
	return d, nil
}

// validateLevelSpec checks spec against FORMAT.md "Level spec"; failures are *InputError.
func validateLevelSpec(spec LevelSpec) error {
	problem := generatorProblem(spec)
	switch {
	case spec.Format != 1:
		problem = fmt.Sprintf("format must be 1, got %d", spec.Format)
	case spec.LevelName == "":
		problem = "level_name is empty"
	case spec.GameType < 0 || spec.GameType > 2:
		problem = fmt.Sprintf("game_type must be 0, 1 or 2, got %d", spec.GameType)
	case spec.Difficulty < 0 || spec.Difficulty > 3:
		problem = fmt.Sprintf("difficulty must be 0 to 3, got %d", spec.Difficulty)
	case spec.Spawn != nil && (spec.Spawn[1] < -64 || spec.Spawn[1] >= 320):
		problem = fmt.Sprintf("spawn y %d is outside [-64, 320)", spec.Spawn[1])
	case problem == "":
		problem = gameRulesProblem(spec.GameRules)
	}
	if problem == "" {
		return nil
	}
	return &InputError{errors.New("level spec: " + problem)}
}

// generatorProblem says what is wrong with the generator-dependent keys ("" if nothing).
func generatorProblem(spec LevelSpec) string {
	switch spec.Generator {
	case 1:
		if spec.Seed == nil {
			return "generator 1 (infinite) needs a seed"
		}
		if spec.Ground != nil {
			return "generator 1 (infinite) takes no ground"
		}
		return ""
	case 2:
		if spec.Spawn == nil {
			return "generator 2 (flat) needs a spawn"
		}
		if spec.Ground == nil {
			return "generator 2 (flat) needs ground"
		}
		if len(spec.Ground.Layers) == 0 {
			return "ground has no layers"
		}
		if err := checkGround(*spec.Ground); err != nil {
			return err.Error()
		}
		return ""
	}
	return fmt.Sprintf("generator must be 1 (infinite) or 2 (flat), got %d", spec.Generator)
}
