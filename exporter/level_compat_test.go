package main

import (
	"bytes"
	"encoding/binary"
	"errors"
	"os"
	"path/filepath"
	"testing"

	"github.com/df-mc/dragonfly/server/world/mcdb"
	"github.com/df-mc/dragonfly/server/world/mcdb/leveldat"
)

// bdsLevel writes the additional tag BDS 1.26.60.6 adds on its first save.
func bdsLevel(t *testing.T, dir string) []byte {
	t.Helper()
	spec, err := LoadLevelSpec(levelFixture)
	if err != nil {
		t.Fatal(err)
	}
	if err := NewWorld(spec, dir); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, "level.dat")
	ld, err := leveldat.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var tags map[string]any
	if err := ld.Unmarshal(&tags); err != nil {
		t.Fatal(err)
	}
	tags["editorLevelMigrationVersion"] = int32(0)
	if err := ld.Marshal(tags); err != nil {
		t.Fatal(err)
	}
	if err := ld.WriteFile(path); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func TestBDSLevelSupportsChunkOperationsWithoutChangingMetadata(t *testing.T) {
	dir := t.TempDir()
	original := bdsLevel(t, dir)
	bundle := loadTiny(t)
	steps := []struct {
		name string
		run  func(*testing.T) error
	}{
		{"write", func(*testing.T) error { return Write(dir, bundle) }},
		{"verify", func(t *testing.T) error {
			mismatches, err := Verify(dir, bundle)
			if len(mismatches) != 0 {
				t.Fatalf("mismatches: %v", mismatches)
			}
			return err
		}},
		{"heights", func(t *testing.T) error {
			report, err := Heights(dir, Area{0, 0, 1, 1}, nil)
			if err == nil && (len(report.Columns) != 4 || len(report.Missing) != 0) {
				t.Fatalf("unexpected terrain: %+v", report)
			}
			return err
		}},
	}
	for _, step := range steps {
		t.Run(step.name, func(t *testing.T) {
			if err := step.run(t); err != nil {
				t.Fatal(err)
			}
			got, _ := os.ReadFile(filepath.Join(dir, "level.dat"))
			if !bytes.Equal(got, original) {
				t.Fatal("level.dat changed")
			}
			name, _ := os.ReadFile(filepath.Join(dir, "levelname.txt"))
			if string(name) != "Pink castle" {
				t.Fatalf("level name changed: %q", name)
			}
		})
	}
}

func TestBDSLevelRestoredOnOperationAndOpenFailure(t *testing.T) {
	for _, failOpen := range []bool{false, true} {
		dir := t.TempDir()
		original := bdsLevel(t, dir)
		if failOpen {
			if err := os.WriteFile(filepath.Join(dir, "db"), []byte("not a directory"), 0644); err != nil {
				t.Fatal(err)
			}
		}
		operationError := errors.New("operation failed")
		err := withWorld(dir, func(*mcdb.DB) error { return operationError })
		if err == nil || (!failOpen && !errors.Is(err, operationError)) {
			t.Fatalf("unexpected error: %v", err)
		}
		got, _ := os.ReadFile(filepath.Join(dir, "level.dat"))
		if !bytes.Equal(got, original) {
			t.Fatal("level.dat changed on failure")
		}
	}
}

func TestBDSLevelStillRejectsUnsupportedStorageVersion(t *testing.T) {
	dir := t.TempDir()
	original := bdsLevel(t, dir)
	binary.LittleEndian.PutUint32(original[:4], 999)
	path := filepath.Join(dir, "level.dat")
	if err := os.WriteFile(path, original, 0644); err != nil {
		t.Fatal(err)
	}
	if err := Write(dir, loadTiny(t)); err == nil {
		t.Fatal("unsupported storage version accepted")
	}
	got, _ := os.ReadFile(path)
	if !bytes.Equal(got, original) {
		t.Fatal("unsupported level.dat changed")
	}
}
