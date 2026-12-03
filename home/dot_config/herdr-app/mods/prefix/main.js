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
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { focused, hc, layout, nextCommand, run, setShared, shared, theme, window } from "herdr";

const PREFIX = "ctrl+q";
const DELAY_MS = 200;
const REPEAT_MS = 500;
const WIDTH = 1040;
const FOCUS_CHECK_MS = 150;

// Each group is one column. Entries: [keys, label, command, args, repeatable].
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
  ]],
  ["focus", [
    [["h", "left"], "left", "pane.go", { direction: "left" }],
    [["j", "down"], "down", "pane.go", { direction: "down" }],
    [["k", "up"], "up", "pane.go", { direction: "up" }],
    [["l", "right"], "right", "pane.go", { direction: "right" }],
  ]],
  ["resize", [
    [["H"], "left", "pane.resize", { direction: "left" }, true],
    [["J"], "down", "pane.resize", { direction: "down" }, true],
    [["K"], "up", "pane.resize", { direction: "up" }, true],
    [["L"], "right", "pane.resize", { direction: "right" }, true],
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
];
const TAB_DIGITS = ["1-9", "tab 1-9"];

const BY_KEY = new Map();
for (const [, entries] of GROUPS)
  for (const [keys, label, command, args = {}, repeatable = false] of entries)
    for (const key of keys) BY_KEY.set(key, { label, command, args, repeatable });
for (let i = 1; i <= 9; i++) BY_KEY.set(String(i), { label: `tab ${i}`, command: "tab.select", args: { index: i } });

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
  const rail = window()?.platform === "macos" ? 76 : 44;
  run("layout.resize", { id: "sidebar", px: narrow ? (shared("sidebar.width") ?? 240) : rail });
}

function forwardKey(e, key) {
  if (["enter", "tab", "backspace", "left", "right", "up", "down", "space"].includes(e.key)) return e.key;
  if (key === " ") return "space";
  if (/^[A-Z]$/.test(key)) return `shift+${key.toLowerCase()}`;
  if (key.length === 1 && "abcdefghijklmnopqrstuvwxyz0123456789`\\[],=-.';/".includes(key)) return key === "\\" ? "backslash" : key;
  return null;
}

export default class Prefix extends View {
  init(_props, cx) {
    this.handle = cx.focus_handle();
    this.active = false;
    this.shown = false;
    this.repeat = false;
    this.generation = 0;
    cx.spawn(async (cx) => {
      this.cx = cx; // redraws this copy from timers and close()
      for (;;) {
        const command = await nextCommand();
        if (command === "open") this.open(cx);
        else if (command === "send-prefix") this.send(PREFIX, cx);
      }
    });
  }

  open(cx) {
    if (this.active) return this.close();
    const at = focused();
    this.pane = at?.pane ?? null;
    this.terminal = at?.terminal ?? null;
    this.active = true;
    this.shown = false;
    this.repeat = false;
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
    this.repeat = false;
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
    if (e.key === "escape" || (e.key === "backspace" && !this.repeat)) return this.close();
    if (m.control && e.key === "q") return this.send(PREFIX, cx);
    const plain = !m.control && !m.alt && !m.platform;
    const key = plain ? (e.key_char ?? (m.shift && e.key.length === 1 ? e.key.toUpperCase() : e.key)) : e.key;
    const binding = plain && BY_KEY.get(key);
    if (!binding) {
      const forwarded = this.repeat && plain && forwardKey(e, key);
      if (forwarded) return this.send(forwarded, cx);
      return this.close();
    }
    if (binding.repeatable) {
      // Keep the keyboard for repeats; name the pane, since the hint holds focus.
      run(binding.command, this.pane ? { ...binding.args, pane: this.pane } : binding.args);
      this.repeat = true;
      this.shown = true;
      const generation = ++this.generation;
      cx.timer.after(REPEAT_MS, () => {
        if (this.generation === generation) this.close();
      });
      this.watchFocus(cx, generation);
      cx.notify();
      return;
    }
    // Give the keyboard back first, so the command acts where you were.
    this.close();
    if (binding.command === "sidebar") toggleSidebar();
    else run(binding.command, binding.args);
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
    const columns = GROUPS.map(([title, entries]) =>
      v_flex().flex_1().min_w(0).gap(2)
        .child(div().h(20).text_color(t.dim).child(`+${title}`))
        .children(entries.map(([keys, label]) => this.row(t, keys[0], label)))
        .children(title === "tabs" ? [this.row(t, TAB_DIGITS[0], TAB_DIGITS[1])] : []));
    return root.w(WIDTH).px(16).py(8).text_color(t.foreground).text_size(13)
      .child(v_flex().gap(8)
        .child(h_flex().justify_between()
          .child(h_flex().gap(8).child(div().text_color(t.accent).font_semibold().child("ctrl-q"))
            .child(div().text_color(t.muted).child(this.repeat ? `resize · repeat ${REPEAT_MS}ms` : "")))
          .child(div().text_color(t.dim).child("esc/⌫ close · ^q send ctrl-q")))
        .child(h_flex().items_start().gap(24).children(columns)));
  }
}
