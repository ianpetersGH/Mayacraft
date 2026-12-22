// Command mayacraft-export writes Mayacraft builds into Bedrock worlds with Dragonfly.
//
// Usage:
//
//	mayacraft-export new-world --spec level.json <world-dir>
//	mayacraft-export set-cheats <world-dir> true|false
//	mayacraft-export write <world-dir> <bundle-dir>
//	mayacraft-export verify <world-dir> <bundle-dir>
//	mayacraft-export heights [--through <regexp>] <world-dir> <x0> <z0> <x1> <z1>
//
// Formats and failure diagnostics are in FORMAT.md.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"regexp"
	"strconv"

	"github.com/df-mc/dragonfly/server/world"
)

// Finalize the registry once, before any command resolves blocks or opens a world.
func init() {
	world.DefaultBlockRegistry.Finalize()
}

// Exit codes returned by the CLI.
const (
	exitOK       = 0
	exitIO       = 1
	exitUsage    = 2
	exitInput    = 3
	exitUnknown  = 4
	exitMismatch = 5
)

// InputError marks invalid input (schema, size or range); main exits 3 on it.
type InputError struct{ Err error }

// Error returns the wrapped message. Example: (&InputError{err}).Error().
func (e *InputError) Error() string { return e.Err.Error() }

// Unwrap returns the wrapped error.
func (e *InputError) Unwrap() error { return e.Err }

// usageError marks bad flags or arguments; main exits 2 on it.
type usageError struct{ msg string }

// Error returns the usage message.
func (e *usageError) Error() string { return e.msg }

// main runs the subcommand in os.Args and exits with its code.
func main() {
	os.Exit(run(os.Args[1:], os.Stderr))
}

// run dispatches one subcommand and returns the process exit code.
func run(args []string, stderr io.Writer) int {
	if len(args) == 0 {
		fmt.Fprintln(stderr, "usage: mayacraft-export new-world|set-cheats|write|verify|heights ... (see -h of each)")
		return exitUsage
	}
	var err error
	switch args[0] {
	case "new-world":
		err = runNewWorld(args[1:], stderr)
	case "set-cheats":
		err = runSetCheats(args[1:], stderr)
	case "write":
		err = runWrite(args[1:], stderr)
	case "verify":
		err = runVerify(args[1:], stderr)
	case "heights":
		err = runHeights(args[1:], os.Stdout, stderr)
	case "-h", "--help", "help":
		fmt.Fprintln(stderr, "usage: mayacraft-export new-world|set-cheats|write|verify|heights ... (see -h of each)")
		return exitOK
	default:
		err = &usageError{fmt.Sprintf("unknown subcommand %q", args[0])}
	}
	return report(err, stderr)
}

// report prints err's details and final line to stderr and maps it to an exit code.
func report(err error, stderr io.Writer) int {
	if err == nil || errors.Is(err, flag.ErrHelp) {
		return exitOK
	}
	code := exitIO
	var off *OffenderError
	var mis *mismatchError
	var in *InputError
	var use *usageError
	switch {
	case errors.As(err, &off):
		printOffenders(off.Offenders, stderr)
		code = exitUnknown
	case errors.As(err, &mis):
		printMismatches(mis.list, stderr)
		code = exitMismatch
	case errors.As(err, &in):
		code = exitInput
	case errors.As(err, &use):
		code = exitUsage
	}
	fmt.Fprintf(stderr, "mayacraft-export: %v\n", err)
	return code
}

// newFlags returns a flag set for one subcommand whose usage names its arguments.
func newFlags(name, args string, stderr io.Writer) *flag.FlagSet {
	fs := flag.NewFlagSet(name, flag.ContinueOnError)
	fs.SetOutput(stderr)
	fs.Usage = func() {
		fmt.Fprintf(stderr, "usage: mayacraft-export %s %s\n", name, args)
		fs.PrintDefaults()
	}
	return fs
}

// positional parses args and checks that exactly n positional arguments remain.
func positional(fs *flag.FlagSet, args []string, n int) ([]string, error) {
	if err := fs.Parse(args); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return nil, err
		}
		return nil, &usageError{err.Error()}
	}
	if fs.NArg() != n {
		fs.Usage()
		return nil, &usageError{fmt.Sprintf("%s takes %d arguments, got %d", fs.Name(), n, fs.NArg())}
	}
	return fs.Args(), nil
}

// runNewWorld parses `new-world --spec level.json <world-dir>` and calls NewWorld.
func runNewWorld(args []string, stderr io.Writer) error {
	fs := newFlags("new-world", "--spec level.json <world-dir>", stderr)
	spec := fs.String("spec", "", "level spec JSON file (FORMAT.md \"Level spec\")")
	rest, err := positional(fs, args, 1)
	if err != nil {
		return err
	}
	if *spec == "" {
		return &usageError{"new-world needs --spec"}
	}
	ls, err := LoadLevelSpec(*spec)
	if err != nil {
		return err
	}
	return NewWorld(ls, rest[0])
}

// runWrite parses `write <world-dir> <bundle-dir>` and calls Write.
func runWrite(args []string, stderr io.Writer) error {
	fs := newFlags("write", "<world-dir> <bundle-dir>", stderr)
	rest, err := positional(fs, args, 2)
	if err != nil {
		return err
	}
	b, err := LoadBundle(rest[1])
	if err != nil {
		return err
	}
	return Write(rest[0], b)
}

// runVerify parses `verify <world-dir> <bundle-dir>` and calls Verify.
func runVerify(args []string, stderr io.Writer) error {
	fs := newFlags("verify", "<world-dir> <bundle-dir>", stderr)
	rest, err := positional(fs, args, 2)
	if err != nil {
		return err
	}
	b, err := LoadBundle(rest[1])
	if err != nil {
		return err
	}
	list, err := Verify(rest[0], b)
	if err != nil {
		return err
	}
	if len(list) > 0 {
		return &mismatchError{list}
	}
	return nil
}

// runHeights parses `heights <world-dir> <x0> <z0> <x1> <z1>` and prints Heights as JSON.
func runHeights(args []string, stdout, stderr io.Writer) error {
	fs := newFlags("heights", "[--through <regexp>] <world-dir> <x0> <z0> <x1> <z1>", stderr)
	pattern := fs.String("through", "", "block names (Go regexp) the ground search passes through")
	rest, err := positional(fs, args, 5)
	if err != nil {
		return err
	}
	var through *regexp.Regexp
	if *pattern != "" {
		if through, err = regexp.Compile(*pattern); err != nil {
			return &usageError{fmt.Sprintf("heights --through: %v", err)}
		}
	}
	var bounds [4]int
	for i, arg := range rest[1:] {
		if bounds[i], err = strconv.Atoi(arg); err != nil {
			return &usageError{fmt.Sprintf("heights: %q is not an integer", arg)}
		}
	}
	report, err := Heights(rest[0], Area{bounds[0], bounds[1], bounds[2], bounds[3]}, through)
	if err != nil {
		return err
	}
	return json.NewEncoder(stdout).Encode(report)
}

// maxMismatchLines caps the mismatch lines printed before the summary line.
const maxMismatchLines = 100

// mismatchError carries Verify's mismatches to main, which prints them and exits 5.
type mismatchError struct{ list []Mismatch }

// Error summarises the mismatch count. Example: "3 mismatches".
func (e *mismatchError) Error() string { return fmt.Sprintf("%d mismatches", len(e.list)) }

// printOffenders writes one tab-separated `offender` line per offender (FORMAT.md).
func printOffenders(list []Offender, w io.Writer) {
	for _, o := range list {
		fmt.Fprintf(w, "offender\t%s\t%s\t%s\t%s\t%s\n", o.Where, o.Reason, o.Name, statesJSON(o.States), o.ID)
	}
}

// printMismatches writes up to maxMismatchLines tab-separated `mismatch` lines (FORMAT.md).
func printMismatches(list []Mismatch, w io.Writer) {
	for i, m := range list {
		if i == maxMismatchLines {
			break
		}
		fmt.Fprintf(w, "mismatch\t%d\t%d\t%d\t%s\t%s\t%s\t%s\n", m.Pos.X(), m.Pos.Y(), m.Pos.Z(),
			m.WantName, statesJSON(m.WantStates), m.GotName, statesJSON(m.GotStates))
	}
}

// statesJSON renders states as compact JSON with sorted keys; nil renders as {}.
func statesJSON(states map[string]any) string {
	if states == nil {
		return "{}"
	}
	out, _ := json.Marshal(states) // encoding/json sorts map keys; string/bool/number never fail
	return string(out)
}
