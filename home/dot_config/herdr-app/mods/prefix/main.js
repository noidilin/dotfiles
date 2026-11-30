// Ctrl+Q prefix that mirrors the herdr TUI's [keys] in herdr/config.toml.
// Adapted from herdrdev/herdr-layout-examples tmux-prefix (RECIPE.md).
// Ctrl+Q Ctrl+Q sends a literal Ctrl+Q through `hc keys`.
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { closeOverlay, focused, hc, nextCommand, props, run, theme } from "herdr";

const PREFIX = "ctrl+q";
const REPEAT_MS = 500;
// [key, label, command, args, repeatable]. Keys match the typed character, so
// "T" is shift+t and "&" is shift+7; "shift+N" catches the other shifted digits.
const BINDINGS = [
  ["c", "New tab", "tab.new"],
  ["T", "Rename tab", "tab.rename"],
  ["&", "Close tab", "tab.close"],
  ["n", "Next tab", "tab.next"],
  ["p", "Previous tab", "tab.prev"],
  ["<", "Move tab left", "tab.move", { by: -1 }],
  [">", "Move tab right", "tab.move", { by: 1 }],
  ["-", "Split down", "pane.split", { direction: "down" }],
  ["\\", "Split right", "pane.split", { direction: "right" }],
  ["x", "Close pane", "pane.close"],
  ["z", "Zoom pane", "pane.zoom"],
  ["P", "Rename pane", "pane.rename"],
  ["h", "Focus left", "pane.go", { direction: "left" }],
  ["j", "Focus down", "pane.go", { direction: "down" }],
  ["k", "Focus up", "pane.go", { direction: "up" }],
  ["l", "Focus right", "pane.go", { direction: "right" }],
  ["H", "Resize left", "pane.resize", { direction: "left" }, true],
  ["J", "Resize down", "pane.resize", { direction: "down" }, true],
  ["K", "Resize up", "pane.resize", { direction: "up" }, true],
  ["L", "Resize right", "pane.resize", { direction: "right" }, true],
  ["g", "Go to (picker)", "mod.open", { name: "picker" }],
  ["w", "Go to (picker)", "mod.open", { name: "picker" }],
  ["N", "New space", "space.new"],
  ["W", "Rename space", "space.rename"],
  ["D", "Close space", "space.close"],
  ["b", "Toggle sidebar", "layout.toggle", { id: "sidebar" }],
  ["S", "Settings", "app.settings"],
  ["d", "Minimize window", "window.minimize"],
  ["left", "Focus left", "pane.go", { direction: "left" }, true],
  ["down", "Focus down", "pane.go", { direction: "down" }, true],
  ["up", "Focus up", "pane.go", { direction: "up" }, true],
  ["right", "Focus right", "pane.go", { direction: "right" }, true],
  ...Array.from({ length: 9 }, (_, i) => [String(i + 1), `Tab ${i + 1}`, "tab.select", { index: i + 1 }]),
  ...Array.from({ length: 9 }, (_, i) => [`shift+${i + 1}`, `Space ${i + 1}`, "space.select", { index: i + 1 }]),
];
const HIDDEN = (key) => ["left", "right", "up", "down"].includes(key) || /^(shift\+)?\d$/.test(key);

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
    this.handle.focus();
    this.repeat = false;
    this.generation = 0;
    this.all = false;
    // The mod:prefix key binding beats the global opener while we're open.
    cx.spawn(async (cx) => {
      for (;;) {
        await nextCommand();
        this.sendPrefix(cx);
      }
    });
  }

  dismiss() {
    closeOverlay(props().overlay);
  }

  send(key, cx) {
    this.generation++;
    const terminal = focused()?.terminal;
    if (!terminal) return this.dismiss();
    // hc starts its subprocess at the call, before closing cancels this view's tasks.
    const pending = hc(["keys", terminal, key]);
    cx.spawn(async () => {
      const result = await pending;
      if (result.code !== 0) console.log(`prefix: ${result.stderr}`);
    });
    this.dismiss();
  }

  sendPrefix(cx) {
    this.send(PREFIX, cx);
  }

  key(e, cx) {
    cx.stop_propagation();
    const m = e.modifiers;
    if (e.key === "escape") return this.dismiss();
    if (m.control && e.key === "q") return this.sendPrefix(cx);
    const plain = !m.control && !m.alt && !m.platform;
    const key = plain ? (e.key_char ?? (m.shift && e.key.length === 1 ? e.key.toUpperCase() : e.key)) : e.key;
    if (plain && key === "?") {
      this.all = !this.all;
      this.repeat = false;
      this.generation++;
      cx.notify();
      return;
    }
    const shiftDigit = plain && m.shift && /^[1-9]$/.test(e.key) ? `shift+${e.key}` : null;
    const binding = plain && (BINDINGS.find((b) => b[0] === key) ?? BINDINGS.find((b) => b[0] === shiftDigit));
    if (!binding) {
      const forwarded = this.repeat && plain && forwardKey(e, key);
      if (forwarded) return this.send(forwarded, cx);
      return this.dismiss();
    }
    const [, , command, args = {}, repeatable = false] = binding;
    if (!repeatable) this.dismiss();
    run(command, args);
    if (repeatable) {
      this.repeat = true;
      const generation = ++this.generation;
      cx.timer.after(REPEAT_MS, () => {
        if (this.generation === generation) this.dismiss();
      });
      cx.notify();
    }
  }

  render() {
    const t = theme();
    const rows = this.all ? BINDINGS : BINDINGS.filter(([key]) => !HIDDEN(key));
    return v_flex().id("prefix").track_focus(this.handle)
      .on_key_down((e, cx) => this.key(e, cx))
      .p(14).gap(8).bg(t.popover).text_color(t.foreground).text_size(12)
      .child(h_flex().justify_between().child(div().font_semibold().child(this.repeat ? `Repeat · ${REPEAT_MS} ms` : "Ctrl+Q · waiting for a key"))
        .child(div().text_color(t.muted).child("Esc cancel · ^Q send prefix")))
      .child(v_flex().h(280).min_h(0).overflow_y_scrollbar().children(rows.map(([key, label, , , repeatable]) =>
        h_flex().h(20).flex_none().items_center().gap(12).child(div().w(52).text_color(t.accent).child(key))
          .child(div().flex_1().child(label)).child(div().text_color(t.dim).child(repeatable ? "repeat" : "")))))
      .child(div().text_color(t.muted).child("1–9 tabs · ⇧1–9 spaces (⇧7 is & close tab) · ? all bindings"));
  }
}
