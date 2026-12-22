package main

import (
	"bytes"
	"encoding/binary"
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"github.com/sandertv/gophertunnel/minecraft/nbt"
)

func TestSetCheatsPreservesNBT(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "level.dat")
	tags := map[string]any{
		"commandsEnabled": uint8(1), "cheatsEnabled": uint8(1),
		"hasBeenLoadedInCreative": uint8(1), "RandomSeed": int64(9223372036854775807),
		"unknownBDS": map[string]any{"byte": uint8(7), "list": []int32{1, 2}},
		"SpawnX":     int32(-3), "LevelName": "Keep me", "dofiretick": uint8(0),
	}
	payload, err := nbt.MarshalEncoding(tags, nbt.LittleEndian)
	if err != nil {
		t.Fatal(err)
	}
	header := make([]byte, 8)
	binary.LittleEndian.PutUint32(header, 10)
	binary.LittleEndian.PutUint32(header[4:], uint32(len(payload)))
	if err := os.WriteFile(path, append(header, payload...), 0640); err != nil {
		t.Fatal(err)
	}
	for _, value := range []string{"false", "true", "false"} {
		var diagnostics bytes.Buffer
		if code := run([]string{"set-cheats", dir, value}, &diagnostics); code != 0 {
			t.Fatalf("exit %d: %s", code, &diagnostics)
		}
		data, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		var got map[string]any
		if err := nbt.UnmarshalEncoding(data[8:], &got, nbt.LittleEndian); err != nil {
			t.Fatal(err)
		}
		want := uint8(0)
		if value == "true" {
			want = 1
		}
		tags["commandsEnabled"], tags["cheatsEnabled"] = want, want
		if !reflect.DeepEqual(got, tags) {
			t.Fatalf("changed unrelated NBT: %#v", got)
		}
		if binary.LittleEndian.Uint32(data[:4]) != 10 {
			t.Fatal("changed storage version")
		}
		info, _ := os.Stat(path)
		if info.Mode().Perm() != 0640 {
			t.Fatal("changed file permissions")
		}
	}
}

func TestSetCheatsRefusesInvalidFilesAndValues(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "level.dat")
	for _, data := range [][]byte{[]byte("broken"), make([]byte, 8), {1, 2, 3, 4, 255, 255, 255, 255}} {
		os.WriteFile(path, data, 0644)
		var diagnostics bytes.Buffer
		if code := run([]string{"set-cheats", dir, "false"}, &diagnostics); code != exitIO {
			t.Fatalf("exit %d, expected IO failure: %s", code, &diagnostics)
		}
		got, _ := os.ReadFile(path)
		if !bytes.Equal(got, data) {
			t.Fatal("corrupt file changed on failure")
		}
	}
	var diagnostics bytes.Buffer
	if code := run([]string{"set-cheats", dir, "off"}, &diagnostics); code != exitUsage {
		t.Fatal("non-literal boolean accepted")
	}
	os.Remove(path)
	os.Symlink(filepath.Join(dir, "outside"), path)
	if code := run([]string{"set-cheats", dir, "false"}, &diagnostics); code != exitIO {
		t.Fatal("symlink accepted")
	}
}
