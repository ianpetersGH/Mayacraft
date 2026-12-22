package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"path/filepath"

	"github.com/sandertv/gophertunnel/minecraft/nbt"
)

// runSetCheats edits only the two cheat flags in an offline world's level.dat.
// Decode to a map, not Dragonfly's Data struct: newer BDS tags must survive.
func runSetCheats(args []string, stderr io.Writer) error {
	fs := newFlags("set-cheats", "<world-dir> true|false (server must be stopped)", stderr)
	rest, err := positional(fs, args, 2)
	if err != nil {
		return err
	}
	if rest[1] != "true" && rest[1] != "false" {
		return &usageError{"set-cheats needs true or false"}
	}
	path := filepath.Join(rest[0], "level.dat")
	info, err := os.Lstat(path)
	if err != nil {
		return err
	}
	if !info.Mode().IsRegular() {
		return fmt.Errorf("level.dat must be a regular file")
	}
	data, err := os.ReadFile(path)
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
	value := uint8(0)
	if rest[1] == "true" {
		value = 1
	}
	tags["commandsEnabled"], tags["cheatsEnabled"] = value, value
	payload, err := nbt.MarshalEncoding(tags, nbt.LittleEndian)
	if err != nil {
		return err
	}
	// Keep the original storage version and all unrelated NBT, including achievement history.
	binary.LittleEndian.PutUint32(data[4:8], uint32(len(payload)))
	out := bytes.NewBuffer(data[:8])
	out.Write(payload)
	file, err := os.CreateTemp(rest[0], ".level.dat-*")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	if err := file.Chmod(info.Mode().Perm()); err != nil {
		file.Close()
		return err
	}
	_, writeErr := file.Write(out.Bytes())
	closeErr := file.Close()
	if writeErr != nil {
		return writeErr
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(file.Name(), path)
}
