package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"source/internal/exit"
	"source/internal/store"
)

// devSettingsName is the file of <run> that gives the developer session the
// workspace and the restrictions of the project at <home>. The developer
// starts in <run>/dev, and Claude Code reads .claude/settings.json only in the
// folder where a session starts, so that session has neither by itself. The
// start command names the file with --settings.
const devSettingsName = "dev-settings.json"

// fileTools are the tools whose permission rule can hold a path pattern. A
// tool that takes none loses nothing by the second form of its rule.
var fileTools = []string{"Read", "Edit", "Write", "MultiEdit", "NotebookEdit", "NotebookRead", "Glob", "Grep", "LS"}

// errNoRules reports a settings file that is not a JSON object with lists of
// rules.
var errNoRules = errors.New("no permission rules")

// devSettings is the settings file of the developer session.
type devSettings struct {
	Permissions devPermissions `json:"permissions"`
}

type devPermissions struct {
	Dirs []string `json:"additionalDirectories"`
	Deny []string `json:"deny"`
	Ask  []string `json:"ask,omitempty"`
}

// carriedRule returns the forms of one permission rule of the project at home
// that keep its match for a session that starts in another folder. Only a
// rule of a file tool with a path pattern changes:
//
//   - //path and ~/path are absolute, and stay.
//   - /path starts at the project root, and becomes //<home>/path.
//   - path and ./path stay, and gain the form //<home>/path. Claude Code 2.1
//     matches such a pattern at any depth in any folder, and its documents
//     say that it starts at the folder of the session. The two forms together
//     hold the match of the project under each reading.
func carriedRule(rule, home string) []string {
	tool, rest, open := strings.Cut(rule, "(")
	pat, closed := strings.CutSuffix(rest, ")")
	if !open || !closed || pat == "" || !slices.Contains(fileTools, tool) {
		return []string{rule}
	}
	abs := func(dir, p string) string { return tool + "(/" + strings.TrimSuffix(dir, "/") + "/" + p + ")" }
	switch {
	case strings.HasPrefix(pat, "//"), pat == "~", strings.HasPrefix(pat, "~/"):
		return []string{rule}
	case strings.HasPrefix(pat, "/"):
		return []string{abs(home, pat[1:])}
	}
	dir := home
	for {
		if p, ok := strings.CutPrefix(pat, "./"); ok {
			pat = p
		} else if p, ok := strings.CutPrefix(pat, "../"); ok {
			pat, dir = p, filepath.Dir(dir)
		} else {
			return []string{rule, abs(dir, pat)}
		}
	}
}

// projectRules returns the deny rules, the ask rules, and the additional
// working directories of the settings file at path. A missing or blank file
// holds none, and a file of another shape is errNoRules.
func projectRules(path string) (deny, ask, dirs []string, err error) {
	data, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) || err == nil && len(bytes.TrimSpace(data)) == 0 {
		return nil, nil, nil, nil
	} else if err != nil {
		return nil, nil, nil, err
	}
	var f struct {
		Permissions struct {
			Deny []string `json:"deny"`
			Ask  []string `json:"ask"`
			Dirs []string `json:"additionalDirectories"`
		} `json:"permissions"`
	}
	if json.Unmarshal(data, &f) != nil {
		return nil, nil, nil, errNoRules
	}
	return f.Permissions.Deny, f.Permissions.Ask, f.Permissions.Dirs, nil
}

// writeDevSettings writes <run>/dev-settings.json for the command cmd, and
// returns its path. The file gives the developer session the working
// directories of the Brain project: <home>, and each additional directory of
// .claude/settings.json and .claude/settings.local.json of <home>. It carries
// the deny and ask rules of these two files (carriedRule), and it denies an
// edit of itself. It carries no allow rule and no mode, so a path outside
// these folders needs approval as before. A settings file that is not
// readable as rules is exit 2 and writes nothing, so no restriction is lost.
func writeDevSettings(cmd, run string) (string, error) {
	home, err := runHome(run)
	if err != nil {
		return "", err
	}
	path := filepath.Join(run, devSettingsName)
	p := devPermissions{Dirs: []string{home}, Deny: []string{"Edit(/" + path + ")"}}
	add := func(list *[]string, values ...string) {
		for _, v := range values {
			if !slices.Contains(*list, v) {
				*list = append(*list, v)
			}
		}
	}
	for _, name := range []string{"settings.json", "settings.local.json"} {
		file := filepath.Join(home, ".claude", name)
		deny, ask, dirs, err := projectRules(file)
		if errors.Is(err, errNoRules) {
			return "", exit.New(exit.Refused, "%s: %s is not a JSON object with lists of permission rules, so the developer would start without its rules", cmd, file)
		} else if err != nil {
			return "", err
		}
		for _, d := range dirs {
			if d != "~" && !strings.HasPrefix(d, "~/") && !filepath.IsAbs(d) {
				d = filepath.Join(home, d) // a relative folder starts at the folder of the Brain session
			}
			add(&p.Dirs, d)
		}
		for _, r := range deny {
			add(&p.Deny, carriedRule(r, home)...)
		}
		for _, r := range ask {
			add(&p.Ask, carriedRule(r, home)...)
		}
	}
	data, err := json.MarshalIndent(devSettings{Permissions: p}, "", "  ")
	if err != nil {
		return "", err
	}
	return path, store.WriteFileAtomic(path, append(data, '\n'), 0o644)
}
