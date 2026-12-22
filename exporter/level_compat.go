package main

import (
	"encoding/binary"
	"errors"
	"fmt"
	"os"
	"path/filepath"

	"github.com/sandertv/gophertunnel/minecraft/nbt"
)

// prepareLevelFile omits BDS 1.26.60.6's editor tag while Dragonfly opens the world.
// Call only inside withWorld: its snapshot restores the original file, including this tag.
func prepareLevelFile(dir string) error {
	path := filepath.Join(dir, "level.dat")
	data, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	if len(data) < 8 || uint64(binary.LittleEndian.Uint32(data[4:8])) != uint64(len(data)-8) {
		return fmt.Errorf("invalid level.dat header length")
	}
	var tags map[string]any
	if err := nbt.UnmarshalEncoding(data[8:], &tags, nbt.LittleEndian); err != nil {
		return err
	}
	if _, exists := tags["editorLevelMigrationVersion"]; !exists {
		return nil
	}
	delete(tags, "editorLevelMigrationVersion")
	payload, err := nbt.MarshalEncoding(tags, nbt.LittleEndian)
	if err != nil {
		return err
	}
	// Preserve the storage version so mcdb still rejects unsupported world formats.
	binary.LittleEndian.PutUint32(data[4:8], uint32(len(payload)))
	return os.WriteFile(path, append(data[:8], payload...), 0644)
}
