package main

import (
	"encoding/json"
	"errors"
	"math"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"

	"github.com/df-mc/dragonfly/server/world/mcdb/leveldat"
)

const levelFixture = "testdata/level/level.json"

const wantFlatLayers = `{"biome_id":1,"block_layers":[` +
	`{"block_name":"minecraft:bedrock","count":1},{"block_name":"minecraft:stone","count":20},` +
	`{"block_name":"minecraft:dirt","count":2},{"block_name":"minecraft:grass_block","count":1}],` +
	`"encoding_version":6,"structure_options":null,"world_version":"version.post_1_18"}`

// writeLevelSpec writes the fixture, changed by edit, to a temp file and returns its path.
func writeLevelSpec(t *testing.T, edit func(m map[string]any)) string {
	t.Helper()
	data, err := os.ReadFile(levelFixture)
	if err != nil {
		t.Fatal(err)
	}
	var m map[string]any
	if err := json.Unmarshal(data, &m); err != nil {
		t.Fatal(err)
	}
	edit(m)
	out, _ := json.Marshal(m)
	path := filepath.Join(t.TempDir(), "level.json")
	if err := os.WriteFile(path, out, 0o644); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestLevelNewWorldReadsBack(t *testing.T) {
	spec, err := LoadLevelSpec(levelFixture)
	if err != nil {
		t.Fatal(err)
	}
	dir := filepath.Join(t.TempDir(), "world")
	if err := NewWorld(spec, dir); err != nil {
		t.Fatal(err)
	}
	entries, _ := os.ReadDir(dir)
	var names []string
	for _, e := range entries {
		names = append(names, e.Name())
	}
	sort.Strings(names)
	if strings.Join(names, ",") != "level.dat,levelname.txt" {
		t.Fatalf("world dir holds %v", names)
	}
	if name, _ := os.ReadFile(filepath.Join(dir, "levelname.txt")); string(name) != "Pink castle" {
		t.Errorf("levelname.txt = %q", name)
	}
	ldat, err := leveldat.ReadFile(filepath.Join(dir, "level.dat"))
	if err != nil {
		t.Fatal(err)
	}
	var d leveldat.Data
	if err := ldat.Unmarshal(&d); err != nil {
		t.Fatal(err)
	}
	checks := []struct {
		field     string
		got, want any
	}{
		{"LevelName", d.LevelName, "Pink castle"},
		{"Generator", d.Generator, int32(2)},
		{"FlatWorldLayers", d.FlatWorldLayers, wantFlatLayers},
		{"GameType", d.GameType, int32(1)},
		{"CheatsEnabled", d.CheatsEnabled, true},
		{"CommandsEnabled", d.CommandsEnabled, true},
		{"DoFireTick", d.DoFireTick, false},
		{"SpawnRadius", d.SpawnRadius, int32(0)},
		{"Weather", [2]float32{d.RainLevel, d.LightningLevel}, [2]float32{0, 0}},
		{"PlayerPermissionsLevel", d.PlayerPermissionsLevel, int32(1)},
		{"Spawn", [3]int32{d.SpawnX, d.SpawnY, d.SpawnZ}, [3]int32{0, -40, 0}},
		{"StorageVersion", ldat.Ver(), leveldat.Version},
	}
	for _, c := range checks {
		if c.got != c.want {
			t.Errorf("%s = %v, want %v", c.field, c.got, c.want)
		}
	}
}

func TestLevelFlatWorldLayers(t *testing.T) {
	spec, err := LoadLevelSpec(levelFixture)
	if err != nil {
		t.Fatal(err)
	}
	got, err := FlatWorldLayers(*spec.Ground)
	if err != nil || got != wantFlatLayers {
		t.Fatalf("FlatWorldLayers = %s, %v", got, err)
	}
}

func TestLevelInvalidSpec(t *testing.T) {
	ground := func(m map[string]any) map[string]any { return m["ground"].(map[string]any) }
	layer0 := func(m map[string]any) map[string]any {
		return ground(m)["layers"].([]any)[0].(map[string]any)
	}
	rules := func(m map[string]any) map[string]any { return m["game_rules"].(map[string]any) }
	infinite := func(m map[string]any) { m["generator"], m["seed"], m["ground"] = 1, 7, nil }
	cases := map[string]func(m map[string]any){
		"missing name":       func(m map[string]any) { delete(m, "level_name") },
		"empty name":         func(m map[string]any) { m["level_name"] = "" },
		"empty layers":       func(m map[string]any) { ground(m)["layers"] = []any{} },
		"zero count":         func(m map[string]any) { layer0(m)["count"] = 0 },
		"format 2":           func(m map[string]any) { m["format"] = 2 },
		"generator 3":        func(m map[string]any) { m["generator"] = 3 },
		"infinite no seed":   func(m map[string]any) { infinite(m); m["seed"] = nil },
		"infinite ground":    func(m map[string]any) { g := m["ground"]; infinite(m); m["ground"] = g },
		"flat no spawn":      func(m map[string]any) { m["spawn"] = nil },
		"flat no ground":     func(m map[string]any) { m["ground"] = nil },
		"game type 7":        func(m map[string]any) { m["game_type"] = 7 },
		"difficulty 4":       func(m map[string]any) { m["difficulty"] = 4 },
		"spawn too high":     func(m map[string]any) { m["spawn"] = []any{0, 320, 0} },
		"seed too big":       func(m map[string]any) { m["seed"] = 1e19 },
		"extra key":          func(m map[string]any) { m["hardcore"] = true },
		"unknown rule":       func(m map[string]any) { rules(m)["flyingcows"] = true },
		"bool rule as int":   func(m map[string]any) { rules(m)["pvp"] = 1 },
		"int rule as bool":   func(m map[string]any) { rules(m)["spawnradius"] = true },
		"negative int rule":  func(m map[string]any) { rules(m)["randomtickspeed"] = -1 },
		"fractional rule":    func(m map[string]any) { rules(m)["randomtickspeed"] = 1.5 },
		"too much ground":    func(m map[string]any) { layer0(m)["count"] = 400 },
		"infinite bad rules": func(m map[string]any) { infinite(m); rules(m)["pvp"] = "yes" },
	}
	for name, edit := range cases {
		t.Run(name, func(t *testing.T) {
			_, err := LoadLevelSpec(writeLevelSpec(t, edit))
			var in *InputError
			if !errors.As(err, &in) {
				t.Fatalf("want *InputError, got %v", err)
			}
		})
	}
}

func TestLevelInfiniteWorld(t *testing.T) {
	path := writeLevelSpec(t, func(m map[string]any) {
		m["generator"], m["seed"], m["ground"], m["spawn"] = 1, -1234567890123, nil, nil
		m["difficulty"], m["game_type"], m["bonus_chest"], m["starting_map"] = 3, 0, true, true
		m["game_rules"] = map[string]any{"keepinventory": true, "randomtickspeed": 3, "pvp": false}
	})
	spec, err := LoadLevelSpec(path)
	if err != nil {
		t.Fatal(err)
	}
	dir := filepath.Join(t.TempDir(), "world")
	if err := NewWorld(spec, dir); err != nil {
		t.Fatal(err)
	}
	d := readLevel(t, dir)
	checks := []struct {
		field     string
		got, want any
	}{
		{"Generator", d.Generator, int32(1)},
		{"RandomSeed", d.RandomSeed, int64(-1234567890123)},
		{"FlatWorldLayers", d.FlatWorldLayers, ""},
		{"Spawn", [3]int32{d.SpawnX, d.SpawnY, d.SpawnZ}, [3]int32{math.MinInt32, math.MinInt32, math.MinInt32}},
		{"Difficulty", d.Difficulty, int32(3)},
		{"GameType", d.GameType, int32(0)},
		{"BonusChestEnabled", d.BonusChestEnabled, true},
		{"StartWithMapEnabled", d.StartWithMapEnabled, true},
		{"KeepInventory", d.KeepInventory, true},
		{"RandomTickSpeed", d.RandomTickSpeed, int32(3)},
		{"PVP", d.PVP, false},
		{"DoFireTick (default)", d.DoFireTick, true},
	}
	for _, c := range checks {
		if c.got != c.want {
			t.Errorf("%s = %v, want %v", c.field, c.got, c.want)
		}
	}
}

func TestLevelExplicitNaturalSpawn(t *testing.T) {
	seed, spawn := int64(12345), [3]int32{7, 90, -11}
	spec := LevelSpec{Format: 1, LevelName: "Explicit", Generator: 1, Seed: &seed, Spawn: &spawn}
	dir := t.TempDir()
	if err := NewWorld(spec, dir); err != nil {
		t.Fatal(err)
	}
	d := readLevel(t, dir)
	if got := [3]int32{d.SpawnX, d.SpawnY, d.SpawnZ}; got != spawn {
		t.Fatalf("spawn = %v, want %v", got, spawn)
	}
}

func TestLevelGameRulesAreFields(t *testing.T) {
	var d leveldat.Data
	for _, name := range gameRules {
		field, ok := ruleField(&d, name)
		if !ok || (field.Kind() != reflect.Bool && field.Kind() != reflect.Int32) {
			t.Errorf("game rule %s has no bool or int32 leveldat.Data field", name)
		}
	}
}

// readLevel reads dir/level.dat into a leveldat.Data.
func readLevel(t *testing.T, dir string) leveldat.Data {
	t.Helper()
	ldat, err := leveldat.ReadFile(filepath.Join(dir, "level.dat"))
	if err != nil {
		t.Fatal(err)
	}
	var d leveldat.Data
	if err := ldat.Unmarshal(&d); err != nil {
		t.Fatal(err)
	}
	return d
}

func TestLevelNewWorldRejects(t *testing.T) {
	spec, err := LoadLevelSpec(levelFixture)
	if err != nil {
		t.Fatal(err)
	}
	var in *InputError
	dir := t.TempDir()
	if err := NewWorld(spec, dir); err != nil {
		t.Fatal(err)
	}
	if err := NewWorld(spec, dir); !errors.As(err, &in) {
		t.Errorf("existing level.dat: want *InputError, got %v", err)
	}
	spec.Ground.Layers[0].States = map[string]any{"infiniburn_bit": 0.5}
	if err := NewWorld(spec, t.TempDir()); !errors.As(err, &in) {
		t.Errorf("fractional state: want *InputError, got %v", err)
	}
}

func TestLevelUnknownGroundBlocks(t *testing.T) {
	spec, err := LoadLevelSpec(levelFixture)
	if err != nil {
		t.Fatal(err)
	}
	spec.Ground.Layers[0].Name = "minecraft:bedrok"
	spec.Ground.Layers[2].States = map[string]any{"weirdo_direction": json.Number("9")}
	dir := filepath.Join(t.TempDir(), "world")
	err = NewWorld(spec, dir)
	var off *OffenderError
	if !errors.As(err, &off) {
		t.Fatalf("want *OffenderError, got %v", err)
	}
	want := []Offender{
		{Where: "ground:0", Reason: "unknown_name", Name: "minecraft:bedrok", ID: "-"},
		{Where: "ground:2", Reason: "unknown_state", Name: "minecraft:dirt", ID: "-"},
	}
	if len(off.Offenders) != len(want) {
		t.Fatalf("offenders = %+v", off.Offenders)
	}
	for i, o := range off.Offenders {
		w := want[i]
		if o.Where != w.Where || o.Reason != w.Reason || o.Name != w.Name || o.ID != w.ID {
			t.Errorf("offender %d = %+v, want %+v", i, o, w)
		}
	}
	if _, err := os.Stat(dir); !os.IsNotExist(err) {
		t.Errorf("world dir created despite unknown blocks: %v", err)
	}
}
