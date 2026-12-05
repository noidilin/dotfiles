// Ctrl+Q prefix with a which-key style hint at the bottom of the window,
// mirroring the herdr TUI's [keys] in herdr/config.toml. Adapted from
// herdrdev/herdr-layout-examples tmux-prefix.
//
// It is a floating block on the layout's `main` node (edge bottom, align
// center), not a popup: mod.json popups only anchor at "top". It draws nothing
// until keys.json sends `prefix.open`, then takes the keyboard, and hands it
// back to the pane that had it when it closes.
//
// The hint stays hidden for DELAY_MS, so a fast Ctrl+Q <key> never flashes it.
// Ctrl+Q Ctrl+Q sends a literal Ctrl+Q through `hc keys`.
//
// Ctrl+Q s is a resize mode, like the TUI's resize_mode: h/j/k/l (or the
// arrows) move the focused pane's border until Esc, Enter or q.
//
// Ctrl+Q y (or e) opens the focused terminal's scrollback in nvim, like the
// TUI's copy_mode/edit_scrollback and `wlog` for wezterm. See scrollbackArgv().
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { focused, hc, home, layout, nextCommand, run, setShared, shared, theme, window } from "herdr";

const PREFIX = "ctrl+q";
const DELAY_MS = 200;
const WIDTH = 1040;
const FOCUS_CHECK_MS = 150;

// Each group is one column. Entries: [keys, label, command, args].
// Keys match the typed character, so "T" is shift+t and "&" is shift+7; the
// first key is the one shown.
const GROUPS = [
  ["tabs", [
    [["c"], "new", "tab.new"],
    [["T"], "rename", "tab.rename"],
    [["&"], "close", "tab.close"],
    [["n"], "next", "tab.next"],
    [["p"], "previous", "tab.prev"],
    [["<"], "move left", "tab.move", { by: -1 }],
    [[">"], "move right", "tab.move", { by: 1 }],
  ]],
  ["panes", [
    [["-"], "split down", "pane.split", { direction: "down" }],
    [["\\"], "split right", "pane.split", { direction: "right" }],
    [["x"], "close", "pane.close"],
    [["z"], "zoom", "pane.zoom"],
    [["P"], "rename", "pane.rename"],
    [["s"], "resize mode", "resize"],
    [["y", "e"], "scrollback", "scrollback"],
  ]],
  ["spaces", [
    [["g", "w"], "go to", "mod.open", { name: "picker-tui" }],
    [["N"], "new", "space.new"],
    [["W"], "rename", "space.rename"],
    [["D"], "close", "space.close"],
  ]],
  ["app", [
    [["b"], "sidebar", "sidebar"],
    [["S"], "settings", "app.settings"],
    [["d"], "minimize", "window.minimize"],
    [[":"], "commands", "app.palette"],
  ]],
  // Each opens a new tab named after the program, in the focused terminal's folder.
  // Spaces are ctrl-1..9 and agents ctrl-shift-1..9 in keys.json.
  ["launch", [
    [["1"], "yazi", "launch", { argv: ["yazi"] }],
    [["2"], "nvim", "launch", { argv: ["nvim"] }],
    [["3"], "leaf", "launch", { argv: ["leaf", "-w"] }],
    [["4"], "lazygit", "launch", { argv: ["lazygit"] }],
    [["5"], "lazydocker", "launch", { argv: ["lazydocker"] }],
    [["6"], "k9s", "launch", { argv: ["k9s"] }],
  ]],
];

const BY_KEY = new Map();
for (const [, entries] of GROUPS)
  for (const [keys, label, command, args = {}] of entries)
    for (const key of keys) BY_KEY.set(key, { label, command, args });

// Resize mode: each press moves the nearest border 40px (pane.resize's default).
const RESIZE = { h: "left", j: "down", k: "up", l: "right", left: "left", down: "down", up: "up", right: "right" };

// The scrollback tab: the last SCROLLBACK_LINES lines in nvim, opened at the
// end, from the temp dir so no project config loads. On quit the file goes
// and the tab ends its own terminal (HC_TERMINAL_ID), which closes the tab.
// The first read of a long history takes a few seconds while core stitches it.
const SCROLLBACK_LINES = 5000;
function scrollbackArgv(terminal) {
  const script = [
    `print "reading scrollback…"`,
    `let file = ($nu.temp-dir | path join $"herdr-scrollback-(date now | format date '%Y%m%d-%H%M%S').txt")`,
    `^hc read --json --lines ${SCROLLBACK_LINES} ${JSON.stringify(terminal)} | from json | get text | save --raw --force $file`,
    `cd $nu.temp-dir`,
    `^nvim + $file`,
    `rm -f $file`,
    `^herdr-app do terminal.kill --terminal $env.HC_TERMINAL_ID | ignore`,
  ];
  return ["nu", "-c", script.join("; ")];
}

// tab.new {argv} wraps the program in the macOS login shell, which takes over
// when it quits (/bin/zsh -lic '"$@"; exec "$0" -li'). Run it from nu -e so
// quitting lands at a nu prompt; env as in herdr-core/config.toml.
const NU = "/opt/homebrew/bin/nu";
function inNu(argv) {
  return ["/usr/bin/env", `XDG_CONFIG_HOME=${home()}/.config`, `SHELL=${NU}`, NU, "-e", argv.join(" ")];
}

// The slim rail, as in mods/tui-keys (mods can't import each other).
function find(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children ?? []) {
    const found = find(child, id);
    if (found) return found;
  }
  return null;
}

function toggleSidebar() {
  const width = find(layout(), "sidebar")?.size?.px ?? Infinity;
  const narrow = width < 160;
  if (!narrow) setShared("sidebar.width", width);
  setShared("sidebar.collapsed", !narrow);
  const rail = 44;
  run("layout.resize", { id: "sidebar", px: narrow ? (shared("sidebar.width") ?? 240) : rail });
}


export default class Prefix extends View {
  init(_props, cx) {
    this.handle = cx.focus_handle();
    this.active = false;
    this.shown = false;
    this.resizing = false;
    this.generation = 0;
    cx.spawn(async (cx) => {
      this.cx = cx; // redraws this copy from timers and close()
      for (;;) {
        const command = await nextCommand();
        if (command === "open") this.open(cx);
        // keys.json sends this for ctrl-q while the hint has the keyboard; in a mode it leaves.
        else if (command === "send-prefix") {
          if (this.resizing) this.close();
          else this.send(PREFIX, cx);
        }
      }
    });
  }

  open(cx) {
    if (this.active) return this.close();
    const at = focused();
    this.pane = at?.pane ?? null;
    this.terminal = at?.terminal ?? null;
    this.cwd = at?.cwd ?? null;
    this.active = true;
    this.shown = false;
    this.resizing = false;
    const generation = ++this.generation;
    this.handle.focus();
    cx.timer.after(DELAY_MS, () => {
      if (this.generation !== generation || !this.active) return;
      this.shown = true;
      cx.notify();
    });
    this.watchFocus(cx, generation);
    cx.notify();
  }

  // Clicking elsewhere takes the keyboard without a key event: close then.
  watchFocus(cx, generation) {
    cx.timer.after(FOCUS_CHECK_MS, () => {
      if (!this.active || this.generation < generation) return;
      if (!this.handle.is_focused()) return this.close({ restore: false });
      this.watchFocus(cx, generation);
    });
  }

  close({ restore = true } = {}) {
    if (!this.active) return;
    this.active = false;
    this.shown = false;
    this.resizing = false;
    this.generation++;
    if (restore && this.pane) run("pane.focus", { pane: this.pane });
    this.cx?.notify();
  }

  send(key, cx) {
    const terminal = this.terminal ?? focused()?.terminal;
    this.close();
    if (!terminal) return;
    // hc starts its subprocess at the call, before anything is cancelled.
    const pending = hc(["keys", terminal, key]);
    cx.spawn(async () => {
      const result = await pending;
      if (result.code !== 0) console.log(`prefix: ${result.stderr}`);
    });
  }

  key(e, cx) {
    cx.stop_propagation();
    const m = e.modifiers;
    const plain = !m.control && !m.alt && !m.platform;
    if (this.resizing) return this.resize(e, plain);
    if (e.key === "escape" || e.key === "backspace") return this.close();
    if (m.control && e.key === "q") return this.send(PREFIX, cx);
    const key = plain ? (e.key_char ?? (m.shift && e.key.length === 1 ? e.key.toUpperCase() : e.key)) : e.key;
    const binding = plain && BY_KEY.get(key);
    if (!binding) return this.close();
    if (binding.command === "resize") {
      // Keep the keyboard until Esc; the hint shows the mode at once.
      this.resizing = true;
      this.shown = true;
      cx.notify();
      return;
    }
    // Give the keyboard back first, so the command acts where you were.
    this.close();
    if (binding.command === "sidebar") toggleSidebar();
    else if (binding.command === "scrollback") {
      if (this.terminal) run("tab.new", { name: "scrollback", argv: scrollbackArgv(this.terminal) });
    } else if (binding.command === "launch")
      run("tab.new", { name: binding.label, argv: inNu(binding.args.argv), ...(this.cwd ? { folder: this.cwd } : {}) });
    else run(binding.command, binding.args);
  }

  // Other keys are ignored, so a stray press doesn't end the mode.
  resize(e, plain) {
    if (["escape", "enter", "q"].includes(e.key) || (e.modifiers.control && e.key === "q")) return this.close();
    const direction = plain && RESIZE[e.key];
    // Name the pane, since this block holds the keyboard.
    if (direction) run("pane.resize", this.pane ? { direction, pane: this.pane } : { direction });
  }

  row(t, key, label) {
    return h_flex().h(20).flex_none().items_center().gap(8)
      .child(div().w(36).flex_none().text_color(t.muted).font_semibold().child(key))
      .child(div().text_color(t.dim).child("→"))
      .child(div().text_color(t.foreground).child(label));
  }

  render() {
    const root = div().id("prefix").track_focus(this.handle).on_key_down((e, cx) => this.key(e, cx));
    if (!this.shown) return root;
    const t = theme();
    if (this.resizing)
      return root.px(16).py(8).text_color(t.foreground).text_size(13)
        .child(h_flex().gap(16).items_center()
          .child(div().text_color(t.accent).font_semibold().child("resize"))
          .child(h_flex().gap(16).children([["h", "left"], ["j", "down"], ["k", "up"], ["l", "right"]]
            .map(([key, label]) => this.row(t, key, label))))
          .child(div().text_color(t.dim).child("esc/⏎/q done")));
    const columns = GROUPS.map(([title, entries]) =>
      v_flex().flex_1().min_w(0).gap(2)
        .child(div().h(20).text_color(t.dim).child(`+${title}`))
        .children(entries.map(([keys, label]) => this.row(t, keys[0], label))));
    return root.w(WIDTH).px(16).py(8).text_color(t.foreground).text_size(13)
      .child(v_flex().gap(8)
        .child(h_flex().justify_between()
          .child(div().text_color(t.accent).font_semibold().child("ctrl-q"))
          .child(div().text_color(t.dim).child("esc/⌫ close · ^q send ctrl-q")))
        .child(h_flex().items_start().gap(24).children(columns)));
  }
}
