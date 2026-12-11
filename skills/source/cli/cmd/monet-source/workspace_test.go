package main

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"source/internal/exit"
)

// A rule of a file tool keeps its match for a session in another folder: a
// path from the project root becomes absolute, a relative path stays and gains
// an absolute form under <home>, and each other rule stays as it is.
func TestCarriedRule(t *testing.T) {
	for _, tc := range []struct {
		rule string
		want []string
	}{
		{"Read(/secrets/**)", []string{"Read(//h/p/secrets/**)"}},
		{"Edit(/.env)", []string{"Edit(//h/p/.env)"}},
		{"Read(./secrets/**)", []string{"Read(./secrets/**)", "Read(//h/p/secrets/**)"}},
		{"Read(*.pem)", []string{"Read(*.pem)", "Read(//h/p/*.pem)"}},
		{"Write(deep/**)", []string{"Write(deep/**)", "Write(//h/p/deep/**)"}},
		{"Read(../other/**)", []string{"Read(../other/**)", "Read(//h/other/**)"}},
		{"Read(./../../x)", []string{"Read(./../../x)", "Read(//x)"}},
		{"Read(../../../x)", []string{"Read(../../../x)", "Read(//x)"}},
		{"NotebookEdit(nb/*.ipynb)", []string{"NotebookEdit(nb/*.ipynb)", "NotebookEdit(//h/p/nb/*.ipynb)"}},
		{"MultiEdit(/a)", []string{"MultiEdit(//h/p/a)"}},
		{"Glob(/gen/**)", []string{"Glob(//h/p/gen/**)"}},
		{"Grep(vendor/**)", []string{"Grep(vendor/**)", "Grep(//h/p/vendor/**)"}},
		{"Read(//etc/passwd)", []string{"Read(//etc/passwd)"}},
		{"Read(~/.ssh/**)", []string{"Read(~/.ssh/**)"}},
		{"Read(~)", []string{"Read(~)"}},
		{"Read", []string{"Read"}},
		{"Read()", []string{"Read()"}},
		{"Bash(rm -rf ./x)", []string{"Bash(rm -rf ./x)"}},
		{"WebFetch(domain:example.com)", []string{"WebFetch(domain:example.com)"}},
		{"mcp__notion__notion-fetch", []string{"mcp__notion__notion-fetch"}},
		{"Read(/a", []string{"Read(/a"}},
	} {
		if got := carriedRule(tc.rule, "/h/p"); !reflect.DeepEqual(got, tc.want) {
			t.Errorf("carriedRule(%q) = %q, want %q", tc.rule, got, tc.want)
		}
	}
	if got, want := carriedRule("Read(/a)", "/"), []string{"Read(//a)"}; !reflect.DeepEqual(got, want) {
		t.Errorf("carriedRule at the root = %q, want %q", got, want)
	}
}

// homeSettings writes the two project settings files of home. An empty text
// writes no file.
func homeSettings(t *testing.T, home, shared, local string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Join(home, ".claude"), 0o755); err != nil {
		t.Fatal(err)
	}
	for name, text := range map[string]string{"settings.json": shared, "settings.local.json": local} {
		p := filepath.Join(home, ".claude", name)
		if err := os.RemoveAll(p); err != nil {
			t.Fatal(err)
		}
		if text != "" {
			writeText(t, p, text)
		}
	}
}

// The developer settings give <home> and the working directories of its
// project settings, the deny and ask rules of both project settings files, and
// one deny rule on the file itself. Each rule and folder shows once.
func TestWriteDevSettings(t *testing.T) {
	home := t.TempDir()
	run := filepath.Join(home, ".planning", "source", "demo")
	if err := os.MkdirAll(run, 0o755); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(run, devSettingsName)
	self := `"Edit(/` + path + `)"`
	head := "{\n  \"permissions\": {\n    \"additionalDirectories\": [\n      \"" + home + "\""
	for _, tc := range []struct {
		name, shared, local, want string
	}{
		{"no project settings", "", "", head + "\n    ],\n    \"deny\": [\n      " + self + "\n    ]\n  }\n}\n"},
		{"empty objects and an empty file", "{}", " \n", head + "\n    ],\n    \"deny\": [\n      " + self + "\n    ]\n  }\n}\n"},
		{"rules and folders of both files",
			`{"model": "opus", "permissions": {"allow": ["Bash(ls:*)"], "deny": ["Read(/secrets/**)", "Bash(curl:*)"], "ask": ["Edit(docs/**)"], "additionalDirectories": ["../lib", "/abs/x", "~/notes", "."]}}`,
			`{"permissions": {"deny": ["Bash(curl:*)", "Read(//etc/**)"], "ask": null, "additionalDirectories": ["/abs/x"], "defaultMode": "plan"}}`,
			head + ",\n      \"" + filepath.Join(filepath.Dir(home), "lib") + "\",\n      \"/abs/x\",\n      \"~/notes\"\n    ],\n" +
				"    \"deny\": [\n      " + self + ",\n      \"Read(/" + home + "/secrets/**)\",\n      \"Bash(curl:*)\",\n      \"Read(//etc/**)\"\n    ],\n" +
				"    \"ask\": [\n      \"Edit(docs/**)\",\n      \"Edit(/" + home + "/docs/**)\"\n    ]\n  }\n}\n"},
	} {
		homeSettings(t, home, tc.shared, tc.local)
		got, err := writeDevSettings("dev start", run)
		text, rerr := os.ReadFile(path)
		if err != nil || got != path || rerr != nil || string(text) != tc.want {
			t.Errorf("%s: path %q, err %v, read err %v\ngot  %s\nwant %s", tc.name, got, err, rerr, text, tc.want)
		}
	}
}

// Project settings that the engine cannot read as permission rules refuse the
// command with exit 2 and leave the old file, so no restriction is lost.
func TestWriteDevSettingsRefusals(t *testing.T) {
	home := t.TempDir()
	run := filepath.Join(home, ".planning", "source", "demo")
	path := filepath.Join(run, devSettingsName)
	if err := os.MkdirAll(run, 0o755); err != nil {
		t.Fatal(err)
	}
	writeText(t, path, "old\n")
	shared := filepath.Join(home, ".claude", "settings.json")
	for _, tc := range []struct{ name, shared, local, file string }{
		{"not JSON", "{", "", shared},
		{"a list", "[]", "", shared},
		{"deny is not a list", `{"permissions": {"deny": "Read"}}`, "", shared},
		{"a rule is not a string", "{}", `{"permissions": {"ask": [1]}}`, filepath.Join(home, ".claude", "settings.local.json")},
		{"a folder is not a string", `{"permissions": {"additionalDirectories": [{}]}}`, "", shared},
	} {
		homeSettings(t, home, tc.shared, tc.local)
		got, err := writeDevSettings("relay prompt", run)
		var ee *exit.Error
		if !errors.As(err, &ee) || ee.Code != exit.Refused || got != "" || ee.Msg != "relay prompt: "+tc.file+" is not a JSON object with lists of permission rules, so the developer would start without its rules" {
			t.Errorf("%s: path %q, err %v", tc.name, got, err)
		}
		if text, _ := os.ReadFile(path); string(text) != "old\n" {
			t.Errorf("%s: the old file became %q", tc.name, text)
		}
	}
	// A settings path that is a folder is a read failure, not a missing file.
	homeSettings(t, home, "", "")
	if err := os.MkdirAll(shared, 0o755); err != nil {
		t.Fatal(err)
	}
	if got, err := writeDevSettings("dev start", run); err == nil || got != "" {
		t.Errorf("a folder at settings.json: path %q, err %v; want an error", got, err)
	}
	// A run outside <home>/.planning/source is refused before any read.
	if got, err := writeDevSettings("dev start", t.TempDir()); err == nil || got != "" {
		t.Errorf("a run of another shape: path %q, err %v; want an error", got, err)
	}
}
