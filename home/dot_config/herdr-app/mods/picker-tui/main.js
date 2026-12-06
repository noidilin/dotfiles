// Go to a tab by what you know about it. A clone of the shipped `picker`.
//
// One list of tabs, grouped by a lens: Status (needs you, finished, working,
// idle, no agent), Program (what its main pane runs), Space, or Machine (only
// with remote spaces). Tab / shift-Tab switch lens. Typing filters; property
// filters narrow it: is:done app:nvim in:kgi cwd:ase br:feat on:mini. Tab after
// "key:" completes the value from what's there. ↑/↓ move, Enter goes, ⇧Enter
// peeks (the tab's screen, live and read-only, in the menu; Esc goes back),
// ctrl-g jumps to the next tab that needs you, ctrl-d closes a tab, Esc clears
// the search, then leaves. The selected row shows its agent's (or first
// terminal's) last screen line, read with `hc read`. Monochrome: status is
// glyph and weight, never color.

import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex, InputState, Input } from "gpui-base";
import { agents, spaces, terminals, panes, run, hc, exec, checking, theme, settings, props, closeOverlay, shared, setShared } from "herdr";

const MARK = { ansi6: "#22a99a", ansi3: "#e3814f", ansi4: "#5b8def", ansi5: "#8b7cf6", ansi2: "#3fae6a", ansi1: "#d9649a" };

// Space colors, kept by space id in shared "space.colors": a theme
// color name ("ansi6") or a picked #rrggbb. A space seen without one gets
// the theme color fewest spaces use, once; every mod does the same in the
// same order, so they agree, and adding or renaming spaces moves nothing.
// (mono-spaces keeps them gray.)
const PROJECT_COLORS = ["ansi6", "ansi3", "ansi4", "ansi5", "ansi2", "ansi1"];
function spaceColors() {
  const ids = new Set(spaces().map((p) => p.id));
  const kept = Object.fromEntries(Object.entries(shared("space.colors") ?? {}).filter(([id]) => ids.has(id)));
  let changed = Object.keys(kept).length !== Object.keys(shared("space.colors") ?? {}).length;
  for (const p of spaces()) {
    if (kept[p.id] || p.name === "~") continue;
    const uses = (c) => Object.values(kept).filter((v) => v === c).length;
    kept[p.id] = PROJECT_COLORS.reduce((best, c) => (uses(c) < uses(best) ? c : best));
    changed = true;
  }
  if (changed) setShared("space.colors", kept);
  return kept;
}
function spaceColor(t, p) {
  if (p.name === "~") return t.dim;
  const c = spaceColors()[p.id] ?? PROJECT_COLORS[0];
  return c.startsWith("#") ? c : (MARK[c] ?? t[c]);
}

// Keep the whole leading emoji in the avatar (same rule in spaces and picker).
// Newer pictographs such as 🖥 may be drawn as emoji without VS16. A trailing
// selector, modifier or joiner can signal that we matched only part of a glyph.
const EMOJI = /^(?:[#*0-9]️?⃣|\p{Regional_Indicator}{2}|(?:\p{Emoji_Presentation}|(?=[\u{1F000}-\u{1FFFF}])\p{Extended_Pictographic}|\p{Extended_Pictographic}(?=️)|\p{Emoji_Modifier_Base}(?=\p{Emoji_Modifier}))️?[\p{Emoji_Modifier}\u{E0020}-\u{E007F}]*(?:‍\p{Extended_Pictographic}️?\p{Emoji_Modifier}?)*)(?![\p{Grapheme_Extend}\p{Emoji_Modifier}‍])/u;
function spaceAvatar(name) {
  return EMOJI.exec(name)?.[0] ?? ([...name][0]?.toUpperCase() ?? "?");
}

const RANK = { blocked: 0, done: 1, working: 2, idle: 3 };
const PEEK_FRESH = 3000;
const PEEK_LIVE = 1000;
const KEYS_VERSION = "tab+escape";
const GIT_FRESH = 30000;
const HERE = "this computer";

const LENSES = [
  { key: "status", label: "Status" },
  { key: "program", label: "Program" },
  { key: "space", label: "Space" },
  { key: "machine", label: "Machine" },
];

// Status groups, in order, with the words is: accepts for each.
const STATUS = [
  { key: "blocked", label: "NEEDS YOU", words: ["blocked", "needs", "waiting"] },
  { key: "done", label: "FINISHED", words: ["done", "finished"] },
  { key: "working", label: "WORKING", words: ["working", "busy", "running"] },
  { key: "idle", label: "IDLE", words: ["idle"] },
  { key: "none", label: "NO AGENT", words: ["none", "quiet"] },
];
const FILTER = /^(is|app|in|cwd|br|on):(.*)$/;

// Home folders read as ~, here and on other machines.
const tilde = (p) => (p ? p.replace(/^\/(?:Users|home)\/[^/]+(?=\/|$)/, "~") : "");

function ago(ms) {
  if (!ms) return "";
  const s = (Date.now() - ms) / 1000;
  if (s < 60) return "<1m";
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return `${Math.floor(s / 86400)}d`;
}

// "claude", "nvim", "lazygit"; generic keys (a shell, an unlisted program) by name.
function progLabel(p) {
  if (!p) return "?";
  if (!p.terminal) return p.mod ?? p.title ?? "mod";
  const k = p.program?.key;
  return (!k || k === "shell" || k === "program" || k === "agent" ? p.program?.name : k) || "?";
}

// "nvim · claude · zsh ×2"
function progSummary(ps) {
  const counts = new Map();
  for (const p of ps) {
    const l = progLabel(p);
    counts.set(l, (counts.get(l) ?? 0) + 1);
  }
  return [...counts].map(([l, n]) => (n > 1 ? `${l} ×${n}` : l)).join(" · ");
}

// The last line worth reading on a terminal's screen. TUIs such as Claude Code
// frame their input box with rules near the bottom: cut at the highest one, then
// skip blanks, rules, Claude's "✻ Cogitated for 1m 27s" summary and its tips.
const isRule = (l) => {
  const s = l.trim();
  return s.length >= 8 && /^[╭╰┌└├]?[─━═╌┄╍\-]+[╮╯┐┘┤]?$/.test(s);
};
function lastLine(text) {
  const lines = text.replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, "").split("\n");
  let end = lines.length;
  for (let i = lines.length - 1; i >= Math.max(0, lines.length - 12); i--) if (isRule(lines[i])) end = i;
  for (let i = end - 1; i >= 0; i--) {
    const l = lines[i].trim();
    // A line pushed far right is a notice ("Update available · …"), not output.
    const rightAligned = lines[i].length - lines[i].trimStart().length >= 30;
    if (!l || rightAligned || isRule(l) || /^[✻✢✳✶✽*·]\s+\S+ for \d/.test(l) || /^⎿?\s*Tip:/.test(l)) continue;
    return l.replace(/^[⏺●⎿│✻✢✳✶✽*·]\s*/, "").replace(/\s{3,}/g, "  ").slice(0, 240);
  }
  return "";
}

// The screen as lines, for the in-menu peek: no escapes, no trailing blank lines.
function screenLines(text) {
  const lines = text.replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, "").split("\n").map((l) => l.replace(/\s+$/, ""));
  while (lines.length && !lines[lines.length - 1]) lines.pop();
  return lines.slice(-60);
}

// "is:done app:claude raydium" → property filters and plain words, lowercased.
function parseQuery(text) {
  const q = { is: [], app: [], in: [], cwd: [], br: [], on: [], words: [] };
  for (const tok of text.toLowerCase().split(/\s+/).filter(Boolean)) {
    const m = FILTER.exec(tok);
    if (m) {
      if (m[2]) q[m[1]].push(m[2]);
    } else q.words.push(tok);
  }
  return q;
}

const statusOf = (item) => item.ctx.status ?? "none";
const machineOf = (item) => item.w.machine ?? HERE;

function matches(item, q) {
  const has = (vals, test) => vals.every(test);
  const progs = item.tabPanes.map((p) => progLabel(p).toLowerCase());
  const cwd = tilde(item.main?.cwd).toLowerCase();
  const branch = (item.main?.branch ?? item.w.branch ?? "").toLowerCase();
  if (!has(q.is, (v) => STATUS.find((s) => s.key === statusOf(item))?.words.some((w) => w.startsWith(v)))) return false;
  if (!has(q.app, (v) => progs.some((p) => p.includes(v)))) return false;
  if (!has(q.in, (v) => item.w.name.toLowerCase().includes(v))) return false;
  if (!has(q.cwd, (v) => cwd.includes(v))) return false;
  if (!has(q.br, (v) => branch.includes(v))) return false;
  if (!has(q.on, (v) => machineOf(item).toLowerCase().includes(v))) return false;
  const hay = [item.ctx.name, item.w.name, ...progs, cwd, branch, ...item.mine.map((a) => a.title ?? "")].join(" ").toLowerCase();
  return q.words.every((w) => hay.includes(w));
}

export default class Picker extends View {
  init(_props, cx) {
    this.filter = "";
    this.lens = "status";
    this.input = InputState.new({ placeholder: "Go to…   is:  app:  in:  cwd:  br:  on:" });
    this.input.on("change", (_e, cx) => {
      this.filter = this.input.value();
      if (this.filter !== this.completion?.last) this.completion = null;
      this.at = Math.max(0, this.pickable().findIndex((r) => r.kind === "ctx"));
      cx.notify();
    });
    this.input.on("submit", (e, cx) => {
      const r = this.pickable()[this.at];
      if (!e.shift) return this.go(r, cx);
      // ⇧⏎ toggles the peek: the selected tab's screen, read-only, inside the menu.
      this.peeking = !this.peeking && r?.kind === "ctx";
      cx.notify();
    });
    // Tab is the window's focus-next and Esc closes the popup, both before a key
    // handler sees them, unless something nearer binds them: bind them to this
    // menu's own actions, in its own key context. The keymap is app-wide and
    // outlives the popup, so install it once per set of keys.
    if (globalThis.__pickerTuiKeys !== KEYS_VERSION) {
      cx.bind_keys([
        { keystroke: "tab", action: "picker_tui_tab", context: "PickerTui" },
        { keystroke: "shift-tab", action: "picker_tui_backtab", context: "PickerTui" },
        { keystroke: "escape", action: "picker_tui_escape", context: "PickerTui" },
      ]);
      globalThis.__pickerTuiKeys = KEYS_VERSION;
    }
    this.peeking = false;
    this.input.focus();
    cx.timer.after(600, () => this.input.focus());
    this.at = null;
    this.scroll = 0;
    this.machines = [];
    this.completion = null; // { stem, key, list, i, last } while Tab cycles a filter's values
    this.git = {}; // JSON [machine, cwd] -> { ahead, behind, at } | null
    this.peeks = {}; // terminal -> { text, screen, at, pending }
    this.peekFor = null; // the selected row's terminal, set by render
    this.handle = cx.focus_handle();
    if (checking()) return;
    cx.spawn(async (cx) => {
      try {
        const r = await hc(["machine", "ls", "--json"]);
        if (r.code === 0) this.machines = (JSON.parse(r.stdout).machines ?? []).filter((m) => m.state === "connected" && !m.temporary).map((m) => m.name);
      } catch {}
      cx.notify();
    });
    cx.spawn(async (cx) => {
      for (const w of spaces()) await this.checkGit(w.machine, this.spaceCwd(w));
      cx.notify();
    });
    // Follow the selection with the preview, refresh it while it shows, and keep the ages current.
    cx.timer.every(400, (cx) => this.refreshPeek(cx));
    cx.timer.every(30000, (cx) => cx.notify());
  }

  close() {
    this.done = true;
    closeOverlay(props().overlay);
  }

  // Machine only means something with a remote space.
  lenses() {
    return spaces().some((w) => w.machine) ? LENSES : LENSES.filter((l) => l.key !== "machine");
  }

  cycleLens(by) {
    const ls = this.lenses();
    const sel = this.pickable()[this.at];
    const i = Math.max(0, ls.findIndex((l) => l.key === this.lens));
    this.lens = ls[(i + by + ls.length) % ls.length].key;
    this.at = null; // reopen on the same tab, now in its new group
    this.keepTab = sel?.kind === "ctx" ? sel.ctx.id : null;
  }

  // The pane a tab is "about": its most urgent agent, else the focused terminal, else the first.
  mainPane(mine, tabPanes) {
    const a = [...mine].sort((x, y) => (RANK[x.status] ?? 9) - (RANK[y.status] ?? 9))[0];
    return tabPanes.find((p) => a && p.pane === a.pane) ?? tabPanes.find((p) => p.terminal && p.focused) ?? tabPanes.find((p) => p.terminal) ?? null;
  }

  spaceCwd(w) {
    const tab = w.tabs.find((t) => t.active) ?? w.tabs[0];
    if (!tab) return w.folder || null;
    const ps = panes().filter((p) => p.tab === tab.id);
    return (ps.find((p) => p.terminal && p.focused) ?? ps.find((p) => p.terminal))?.cwd ?? w.folder ?? null;
  }

  // Ahead/behind its upstream, from refs only (no worktree scan).
  async checkGit(on, cwd) {
    if (!cwd) return;
    const key = JSON.stringify([on ?? null, cwd]);
    if (this.git[key] && Date.now() - this.git[key].at < GIT_FRESH) return;
    try {
      const r = await exec("git", ["rev-list", "--left-right", "--count", "HEAD...@{upstream}"], { cwd, on: on ?? undefined, timeout: 5000 });
      const [ahead, behind] = r.code === 0 ? r.stdout.trim().split(/\s+/).map(Number) : [0, 0];
      this.git[key] = { ahead, behind, at: Date.now() };
    } catch {
      this.git[key] = null;
    }
  }

  // One read serves both the row's last line and the peek's screen; faster while peeking.
  refreshPeek(cx) {
    const term = this.peekFor;
    if (!term) return;
    const p = this.peeks[term];
    if (p && (p.pending || Date.now() - p.at < (this.peeking ? PEEK_LIVE : PEEK_FRESH))) return;
    this.peeks[term] = { ...p, at: p?.at ?? 0, pending: true };
    cx.spawn(async (cx) => {
      let { text = null, screen = null } = p ?? {};
      try {
        const r = await hc(["read", term]);
        if (r.code === 0) {
          text = lastLine(r.stdout);
          screen = screenLines(r.stdout);
        }
      } catch {}
      this.peeks[term] = { text, screen, at: Date.now(), pending: false };
      cx.notify();
    });
  }

  // Every tab, with what the lenses and filters look at.
  items() {
    const all = agents();
    const allPanes = panes();
    const live = terminals().filter((x) => x.state === "live");
    const teamOf = (addrs) => {
      let n = 0;
      const walk = (a) => live.filter((x) => x.parent === a).forEach((k) => (n++, walk(k.address)));
      addrs.forEach(walk);
      return n;
    };
    return spaces().flatMap((w, wi) =>
      w.tabs.map((ctx) => {
        const mine = all.filter((a) => a.tab === ctx.id);
        const tabPanes = allPanes.filter((p) => p.tab === ctx.id);
        const main = this.mainPane(mine, tabPanes);
        const agent = main && mine.find((a) => a.pane === main.pane);
        let term = agent?.address ?? main?.terminal ?? null;
        if (term && w.machine && !term.includes("/")) term = `${w.machine}/${term}`;
        return { w, wi, ctx, mine, tabPanes, main, term, prog: progLabel(main), team: teamOf(mine.map((a) => a.address)) };
      }),
    );
  }

  rows() {
    const q = parseQuery(this.filter);
    const items = this.items().filter((it) => matches(it, q));
    const byRecent = (a, b) => (b.ctx.changed_at ?? 0) - (a.ctx.changed_at ?? 0) || a.wi - b.wi || a.ctx.index - b.ctx.index;
    const byPlace = (a, b) => a.wi - b.wi || a.ctx.index - b.ctx.index;
    let groups;
    if (this.lens === "status") {
      groups = STATUS.map((s) => ({ label: s.label, items: items.filter((it) => statusOf(it) === s.key).sort(byRecent) }));
    } else if (this.lens === "program") {
      const names = [...new Set(items.map((it) => it.prog))];
      groups = names
        .map((n) => ({ label: n, items: items.filter((it) => it.prog === n).sort(byPlace) }))
        .sort((a, b) => b.items.length - a.items.length || a.label.localeCompare(b.label));
    } else if (this.lens === "space") {
      groups = spaces().map((w) => ({ w, label: w.name, items: items.filter((it) => it.w.id === w.id).sort(byPlace) }));
    } else {
      const names = [...new Set(items.map(machineOf))].sort((a, b) => (a === HERE ? -1 : b === HERE ? 1 : a.localeCompare(b)));
      groups = names.map((n) => ({ label: n, items: items.filter((it) => machineOf(it) === n).sort(byPlace) }));
    }
    const out = [];
    for (const g of groups.filter((g) => g.items.length)) {
      out.push({ kind: "head", label: g.label, count: g.items.length, w: g.w });
      for (const it of g.items) out.push({ kind: "ctx", ...it });
    }
    out.push({ kind: "new" });
    out.push({ kind: "space", machine: null });
    for (const m of this.machines) out.push({ kind: "space", machine: m });
    return out;
  }

  pickable() {
    return this.rows().filter((r) => r.kind !== "head");
  }

  go(r, cx) {
    if (!r || this.done) return;
    this.close();
    if (r.kind === "ctx") run("tab.select", { id: r.ctx.id });
    else if (r.kind === "new") run("tab.new");
    else if (r.kind === "space") run("space.new", { machine: r.machine ?? "" });
  }


  // Tab after "key:" fills in a value that's there; Tab again cycles them.
  complete() {
    const text = this.input.value();
    let c = this.completion;
    if (c && text === c.last) c.i = (c.i + 1) % c.list.length;
    else {
      const m = /(^|\s)(is|app|in|cwd|br|on):(\S*)$/.exec(text);
      if (!m) return false;
      const items = this.items();
      const values = {
        is: STATUS.map((s) => s.words[0]),
        app: items.flatMap((it) => it.tabPanes.map(progLabel)),
        in: spaces().map((w) => w.name),
        cwd: items.map((it) => tilde(it.main?.cwd).split("/").pop()),
        br: items.map((it) => it.main?.branch ?? it.w.branch),
        on: ["this", ...spaces().map((w) => w.machine)],
      }[m[2]];
      const prefix = m[3].toLowerCase();
      const list = [...new Set(values.filter(Boolean).filter((v) => !/\s/.test(v)))]
        .filter((v) => v.toLowerCase().startsWith(prefix))
        .sort();
      if (!list.length) return true;
      c = this.completion = { stem: text.slice(0, text.length - m[3].length), list, i: 0 };
    }
    c.last = `${c.stem}${c.list[c.i]} `;
    this.input.set_value(c.last);
    this.input.set_selected_range({ start: c.last.length, end: c.last.length });
    return true;
  }

  // Monochrome: blocked ● and done ✓ in full ink, working spins muted, idle ○ dim.
  glyph(t, st) {
    if (st === "working") return svg("mods/workspace-chrome/spinner.svg").size(12).flex_none().text_color(t.muted).spin(900);
    const ink = st === "blocked" || st === "done" ? t.foreground : t.dim;
    return div().w(12).flex_none().text_color(ink).child(st === "blocked" ? "●" : st === "done" ? "✓" : st === "idle" ? "○" : "·");
  }

  // "needs you 2m", "finished 12m", "working 3m", "idle 1h"; just the age where the group says it.
  stateLabel(t, ctx, short) {
    const st = ctx.status;
    if (!st) return "";
    const words = { blocked: "needs you", done: "finished", working: "working", idle: "idle" }[st];
    const age = ago(st === "working" ? ctx.working_since : ctx.changed_at);
    return short ? age : age ? `${words} ${age}` : words;
  }

  // "1 needs you · 2 working · 3 tabs" for one space, or "1 needs you · 1 working" for all.
  tally(tabs, withCount) {
    const n = (s) => tabs.filter((x) => x.status === s).length;
    const parts = [];
    if (n("blocked")) parts.push(`${n("blocked")} needs you`);
    if (n("done")) parts.push(`${n("done")} finished`);
    if (n("working")) parts.push(`${n("working")} working`);
    if (withCount) parts.push(`${tabs.length} tab${tabs.length > 1 ? "s" : ""}`);
    return parts.join(" · ");
  }

  render() {
    const t = theme();
    const rows = this.rows();
    const pickable = rows.filter((r) => r.kind !== "head");
    // Opens on where you are; a lens switch keeps the tab you were on.
    if (this.at === null) {
      const want = (r) => (this.keepTab ? r.ctx.id === this.keepTab : r.w.active && r.ctx.active);
      this.at = Math.max(0, pickable.findIndex((r) => r.kind === "ctx" && want(r)));
      this.keepTab = null;
    }
    this.at = Math.min(this.at, pickable.length - 1);
    const sel = pickable[this.at];
    this.peekFor = sel?.kind === "ctx" ? sel.term : null;
    const peek = this.peekFor ? this.peeks[this.peekFor]?.text : null;
    const lens = this.lens;
    // One continuous strip: each row (and the group title before it) at a fixed
    // y. Scrolling moves the strip only as far as it takes to keep the selected
    // row in view, so the arrows can't run the selection off the list.
    const H = { head: 28, new: 36, ctx: 30, space: 32 };
    const hOf = (r) => (r.kind === "ctx" && r === sel ? 48 : (H[r.kind] ?? 32));
    const tops = [];
    let y = 0;
    rows.forEach((r) => { tops.push(y); y += hOf(r); });
    const total = y;
    // The popup's own height cap (mod.json) squeezes the list; it reports what it got.
    const height = Math.min(total, this.listHeight ?? total);
    const fixed = total > height;
    const maxScroll = Math.max(0, total - height);
    this.scroll = Math.max(0, Math.min(this.scroll, maxScroll));
    const si = rows.indexOf(sel);
    if (si >= 0) {
      if (tops[si] < this.scroll) this.scroll = tops[si];
      if (tops[si] + hOf(sel) > this.scroll + height) this.scroll = tops[si] + hOf(sel) - height;
    }
    const place = (el, i) =>
      fixed
        ? el.absolute().left(0).right(0).top(tops[i] - this.scroll).bottom(height - (tops[i] + hOf(rows[i]) - this.scroll))
        : el;
    const visible = (i) => !fixed || (tops[i] + hOf(rows[i]) > this.scroll && tops[i] < this.scroll + height);

    const head = (r) => {
      const el = h_flex().h(28).px(10).pt(8).pb(2).gap(8).items_center().text_size(11).text_color(t.dim);
      if (!r.w) return el.child(div().font_semibold().text_color(t.muted).child(r.label)).child(div().child(String(r.count)));
      // Space lens: the space itself.
      const g = this.git[JSON.stringify([r.w.machine ?? null, this.spaceCwd(r.w)])];
      const sync = g ? [g.ahead ? `↑${g.ahead}` : "", g.behind ? `↓${g.behind}` : ""].filter(Boolean).join(" ") : "";
      return el
        .child(h_flex().size(16).flex_none().rounded(4).bg(spaceColor(t, r.w)).items_center().justify_center().text_size(10).font_bold().text_color("#ffffff").child(spaceAvatar(r.w.name)))
        .child(div().flex_none().font_semibold().text_color(t.muted).child(r.w.name))
        .when(!!r.w.machine, (el) => el.child(div().flex_none().child(`@${r.w.machine}`)))
        .when(!!r.w.branch, (el) => el.child(div().truncate().child(r.w.branch + (sync ? `  ${sync}` : ""))))
        .child(div().flex_1())
        .child(div().flex_none().child(this.tally(r.w.tabs, true)));
    };

    const row = (r) => {
      if (r.kind === "head") return head(r);
      const on = r === sel;
      if (r.kind === "new" || r.kind === "space") {
        const label = r.kind === "new" ? "new tab" : r.machine ? `new space on ${r.machine}` : "new space";
        return h_flex()
          .id(r.kind === "new" ? "pk-new" : `pk-space-${r.machine ?? "here"}`)
          .mx(4)
          .when(r.kind === "new", (el) => el.mt(4))
          .px(10)
          .h(32)
          .items_center()
          .rounded(7)
          .gap(8)
          .text_color(t.muted)
          .cursor_pointer()
          .when(on, (el) => el.bg(t.hover))
          .hover((s) => s.bg(t.hover))
          .on_click(() => this.go(r))
          .child(div().w(12).child("+"))
          .child(label);
      }
      const here = r.w.active && r.ctx.active;
      const urgent = r.ctx.status === "blocked" || r.ctx.status === "done";
      const progs = progSummary(r.tabPanes) || r.mine.map((a) => a.program?.name ?? "agent").join(" · ");
      const branch = r.main?.branch && r.main.branch !== r.w.branch ? `  ${r.main.branch}` : "";
      const state = this.stateLabel(t, r.ctx, lens === "status");
      const cell = (w, text, color = t.dim) => div().w(w).flex_none().truncate().text_size(11).text_color(color).child(text);
      return v_flex()
        .id(`pk-${r.ctx.id}`)
        .mx(4)
        .px(10)
        .h(hOf(r))
        .justify_center()
        .gap(2)
        .rounded(7)
        .cursor_pointer()
        .when(on, (el) => el.bg(t.hover))
        .hover((s) => s.bg(t.hover))
        .on_click(() => this.go(r))
        .child(
          h_flex()
            .gap(12)
            .items_center()
            .child(this.glyph(t, r.ctx.status))
            .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).when(here, (d) => d.font_semibold()).child(r.ctx.name))
            .when(lens !== "space", (el) => el.child(cell(96, r.w.name + (r.w.machine && lens !== "machine" ? `@${r.w.machine}` : ""))))
            .when(lens !== "program", (el) => el.child(cell(120, progs + (r.team ? `  +${r.team}` : ""), t.muted)))
            .child(cell(190, tilde(r.main?.cwd) + branch))
            .child(div().w(84).flex_none().text_size(11).text_right().when(urgent, (d) => d.font_bold().text_color(t.foreground)).when(!urgent, (d) => d.text_color(r.ctx.status === "working" ? t.muted : t.dim)).child(state)),
        )
        .when(on, (el) =>
          el.child(
            h_flex()
              .gap(12)
              .text_size(11)
              .text_color(t.muted)
              .child(div().w(12).flex_none())
              .child(div().flex_1().truncate().child(peek ? `› ${peek}` : peek === "" ? "› (blank)" : "› …")),
          ));
    };

    const lensStrip = h_flex().flex_1().gap(6).items_center().text_size(12);
    this.lenses().forEach((l, i) => {
      if (i) lensStrip.child(div().text_color(t.dim).child("·"));
      lensStrip.child(
        div()
          .id(`pk-lens-${l.key}`)
          .px(4)
          .rounded(4)
          .cursor_pointer()
          .when(l.key === lens, (d) => d.font_bold().text_color(t.foreground))
          .when(l.key !== lens, (d) => d.text_color(t.dim).hover((s) => s.text_color(t.foreground)))
          .on_click((_e, cx) => {
            this.lens = l.key;
            this.at = null;
            this.keepTab = sel?.kind === "ctx" ? sel.ctx.id : null;
            this.input.focus();
            cx.notify();
          })
          .child(l.label),
      );
    });
    const allTabs = spaces().flatMap((w) => w.tabs);
    const peeking = this.peeking && sel?.kind === "ctx";
    const hint = peeking
      ? "↑↓ next tab   ⏎ go   ⇧⏎ / esc back to the list"
      : "↑↓ move   ⏎ go   ⇧⏎ peek   ⇥ lens   ^g next urgent   ^d close   esc";
    const onTab = (shift, cx) => {
      if (shift) this.cycleLens(-1);
      else if (!this.complete()) this.cycleLens(1);
      cx.notify();
    };
    // Esc steps back: out of the peek, then clears the search, then leaves.
    const onEscape = (cx) => {
      if (this.peeking) this.peeking = false;
      else if (this.filter) {
        this.input.set_value("");
        this.filter = "";
      } else return this.close();
      cx.notify();
    };

    // The peek: the selected tab's screen, live and read-only, where the list was.
    const screen = peeking ? (this.peeks[this.peekFor]?.screen ?? null) : null;
    const peekPanel = () =>
      v_flex()
        .id("pk-peek")
        .h(560)
        .min_h(0)
        .gap(6)
        .child(
          h_flex()
            .flex_none()
            .gap(10)
            .items_center()
            .child(this.glyph(t, sel.ctx.status))
            .child(div().flex_1().min_w(0).truncate().font_semibold().text_color(t.foreground).child(sel.ctx.name))
            .child(div().flex_none().text_size(11).text_color(t.dim).child(`${sel.w.name}  ${tilde(sel.main?.cwd)}`))
            .child(div().flex_none().text_size(11).text_color(t.muted).child(this.stateLabel(t, sel.ctx, false))),
        )
        .child(
          v_flex()
            .flex_1()
            .min_h(0)
            .overflow_hidden()
            .justify_end()
            .rounded(7)
            .border_1()
            .border_color(t.border)
            .bg(t.background)
            .px(10)
            .py(6)
            .text_size(11.5)
            .text_color(t.muted)
            .children(
              screen === null
                ? [div().text_color(t.dim).child(sel.term ? "reading…" : "no terminal in this tab")]
                : screen.map((l) => div().flex_none().truncate().child(l || " ")),
            ),
        );

    return v_flex()
      .id("picker")
      .key_context("PickerTui")
      .on_action("picker_tui_tab", (_e, cx) => onTab(false, cx))
      .on_action("picker_tui_backtab", (_e, cx) => onTab(true, cx))
      .on_action("picker_tui_escape", (_e, cx) => onEscape(cx))
      .track_focus(this.handle)
      .w_full()
      .min_h(0)
      .p(18)
      .gap(10)
      .bg(t.popover)
      .text_size(13)
      .on_key_down((e, cx) => {
        const k = e.key;
        const ctrl = e.modifiers.control;
        if (k === "escape") return onEscape(cx), cx.stop_propagation();
        else if (k === "down") this.at = (this.at + 1) % pickable.length;
        else if (k === "up") this.at = (this.at + pickable.length - 1) % pickable.length;
        else if (k === "tab") return onTab(e.modifiers.shift, cx), cx.stop_propagation();
        else if (k === "g" && ctrl) {
          // The next tab that needs you, then the next finished one, from here round.
          const order = [...pickable.slice(this.at + 1), ...pickable.slice(0, this.at + 1)];
          const next = order.find((r) => r.kind === "ctx" && r.ctx.status === "blocked") ?? order.find((r) => r.kind === "ctx" && r.ctx.status === "done");
          if (next) this.at = pickable.indexOf(next);
        } else if (k === "d" && ctrl) {
          if (sel?.kind === "ctx") {
            this.close();
            run("tab.close", { id: sel.ctx.id });
          }
        } else return;
        cx.stop_propagation();
        cx.notify();
      })
      .child(
        h_flex()
          .gap(14)
          .items_center()
          .child(div().flex_none().text_size(15).font_semibold().text_color(t.foreground).child("Go to…"))
          .child(lensStrip)
          .child(div().id("picker-esc").px(6).py(2).rounded(5).text_size(11).text_color(t.dim).cursor_pointer().hover((s) => s.bg(t.hover).text_color(t.foreground)).on_click(() => this.close()).child("Esc")),
      )
      .child(
        h_flex().h(36).flex_none().px(10).gap(8).items_center().rounded(9).border_1().border_color(t.accent).bg(t.background)
          .child(svg("mods/workspace-chrome/search.svg").size(15).text_color(t.dim))
          .child(Input.new(this.input).flex_1().h_full().text_size(12.8).text_color(t.foreground)),
      )
      .when(peeking, (el) => el.child(peekPanel()))
      .when(!peeking, (el) => el.child(
        v_flex()
          .id("pk-list")
          .on_size_change((size, cx) => {
            this.listHeight = size.height / settings().zoom;
            cx.notify();
          })
          .h(total)
          .min_h(0)
          .when(fixed, (el) =>
            el.overflow_hidden().on_scroll_wheel((e, cx) => {
              this.scroll = Math.max(0, Math.min(this.scroll - e.delta.y, maxScroll));
              // The selection follows the wheel, so the next frame doesn't scroll back to it.
              while (this.at < pickable.length - 1 && tops[rows.indexOf(pickable[this.at])] < this.scroll) this.at++;
              while (this.at > 0 && tops[rows.indexOf(pickable[this.at])] + hOf(pickable[this.at]) > this.scroll + height) this.at--;
              cx.notify();
            }))
          .children(rows.map((r, i) => (visible(i) ? place(row(r), i) : null)).filter(Boolean)),
      ))
      .child(
        h_flex()
          .flex_none()
          .pt(8)
          .border_t(1)
          .border_color(t.border)
          .gap(12)
          .text_size(11)
          .text_color(t.dim)
          .child(div().flex_1().truncate().child(hint))
          .child(div().flex_none().text_color(t.muted).child(this.tally(allTabs, false))),
      );
  }
}
