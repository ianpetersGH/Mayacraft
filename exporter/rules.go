package main

import (
	"encoding/json"
	"fmt"
	"math"
	"reflect"
	"slices"
	"sort"
	"strings"

	"github.com/df-mc/dragonfly/server/world/mcdb/leveldat"
)

// gameRules are the level.dat game rules a level spec may set. Each is the nbt tag of a bool or
// int32 field of leveldat.Data; int32 rules take a non-negative integer.
var gameRules = []string{
	"commandblockoutput", "commandblocksenabled", "dodaylightcycle", "doentitydrops", "dofiretick",
	"doimmediaterespawn", "doinsomnia", "dolimitedcrafting", "domobloot", "domobspawning",
	"dotiledrops", "doweathercycle", "drowningdamage", "falldamage", "firedamage", "freezedamage",
	"keepinventory", "mobgriefing", "naturalregeneration", "projectilescanbreakblocks", "pvp",
	"recipesunlock", "respawnblocksexplode", "sendcommandfeedback", "showbordereffect",
	"showcoordinates", "showdaysplayed", "showdeathmessages", "showrecipemessages", "showtags",
	"tntexplodes", "tntexplosiondropdecay",
	"functioncommandlimit", "maxcommandchainlength", "playerssleepingpercentage",
	"randomtickspeed", "spawnradius",
}

// gameRulesProblem says what is wrong with rules ("" if nothing): an unknown rule, or a value
// of the wrong type or out of range. Numbers are json.Number (LoadLevelSpec decodes with
// UseNumber). Example: gameRulesProblem(map[string]any{"pvp": 1}) -> "game rule pvp ...".
func gameRulesProblem(rules map[string]any) string {
	names := make([]string, 0, len(rules))
	for name := range rules {
		names = append(names, name)
	}
	sort.Strings(names)
	var d leveldat.Data
	for _, name := range names {
		field, ok := ruleField(&d, name)
		if !ok {
			return fmt.Sprintf("unknown game rule %q", name)
		}
		value := rules[name]
		if _, isBool := value.(bool); field.Kind() == reflect.Bool && !isBool {
			return fmt.Sprintf("game rule %s must be true or false, got %v", name, value)
		}
		if _, isInt := ruleInt(value); field.Kind() == reflect.Int32 && !isInt {
			return fmt.Sprintf("game rule %s must be an integer 0 to %d, got %v", name, math.MaxInt32, value)
		}
	}
	return ""
}

// setGameRules sets each rule in d; rules must have passed gameRulesProblem.
func setGameRules(d *leveldat.Data, rules map[string]any) {
	for name, value := range rules {
		field, _ := ruleField(d, name)
		if field.Kind() == reflect.Bool {
			field.SetBool(value.(bool))
		} else {
			n, _ := ruleInt(value)
			field.SetInt(n)
		}
	}
}

// ruleField returns the field of d that game rule name sets, if name is one of gameRules.
func ruleField(d *leveldat.Data, name string) (reflect.Value, bool) {
	if !slices.Contains(gameRules, name) {
		return reflect.Value{}, false
	}
	v := reflect.ValueOf(d).Elem()
	for i := range v.NumField() {
		tag, _, _ := strings.Cut(v.Type().Field(i).Tag.Get("nbt"), ",")
		if tag == name {
			return v.Field(i), true
		}
	}
	return reflect.Value{}, false
}

// ruleInt returns value as a non-negative int32-range integer, if it is one.
func ruleInt(value any) (int64, bool) {
	number, ok := value.(json.Number)
	if !ok {
		return 0, false
	}
	n, err := number.Int64()
	return n, err == nil && n >= 0 && n <= math.MaxInt32
}
