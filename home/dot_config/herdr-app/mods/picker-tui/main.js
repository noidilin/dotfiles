// Go to a tab, with a glimpse of what each space and tab is doing. A clone of
// the shipped `picker`. Spaces with something that needs you come first, quiet
// spaces (no agent running) fold into "earlier". Type to filter, ↑/↓ and Enter
// to go, ctrl+d to close a tab, Esc to leave. Last rows: new work (a tab here,
// a space on this computer or on each connected machine).
//
// Space header: avatar, name, @machine, branch ↑ahead ↓behind, a status tally.
// Tab row: glyph, name, state and for how long; then what its panes run, its
// cwd and its branch when that differs from the space's. The selected row adds
// the last line its agent (or first terminal) printed, read with `hc read`.
// Monochrome: status is glyph and weight, never color.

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
const GIT_FRESH = 30000;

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
    if (!l || isRule(l) || /^[✻✢✳✶✽*·]\s+\S+ for \d/.test(l) || /^⎿?\s*Tip:/.test(l)) continue;
    return l.replace(/^[⏺●⎿│✻✢✳✶✽*·]\s*/, "").replace(/\s{3,}/g, "  ").slice(0, 240);
  }
  return "";
}

export default class Picker extends View {
  init(_props, cx) {
    this.filter = "";
    this.input = InputState.new({ placeholder: "Go to a tab, space or agent…" });
    this.input.on("change", (_e, cx) => {
      this.filter = this.input.value();
      this.at = this.filter ? Math.max(0, this.rows().filter(r => r.kind !== "head").findIndex(r => r.kind === "ctx")) : 0;
      cx.notify();
    });
    this.input.on("submit", (_e, cx) => this.go(this.rows().filter(r => r.kind !== "head")[this.at], cx));
    this.input.focus();
    cx.timer.after(600, () => this.input.focus());
    this.at = null;
    this.scroll = 0;
    this.showEarlier = false;
    this.machines = [];
    this.git = {}; // JSON [machine, cwd] -> { ahead, behind, at } | null
    this.peeks = {}; // terminal -> { text, at, pending }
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
    closeOverlay(props().overlay);
  }

  // The pane a tab is "about": its most urgent agent, else the focused terminal, else the first.
  mainPane(ctx, mine, tabPanes) {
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

  refreshPeek(cx) {
    const term = this.peekFor;
    if (!term) return;
    const p = this.peeks[term];
    if (p && (p.pending || Date.now() - p.at < PEEK_FRESH)) return;
    this.peeks[term] = { text: p?.text ?? null, at: p?.at ?? 0, pending: true };
    cx.spawn(async (cx) => {
      let text = p?.text ?? null;
      try {
        const r = await hc(["read", term]);
        if (r.code === 0) text = lastLine(r.stdout);
      } catch {}
      this.peeks[term] = { text, at: Date.now(), pending: false };
      cx.notify();
    });
  }

  rows() {
    const f = this.filter.toLowerCase();
    const all = agents();
    const allPanes = panes();
    const live = terminals().filter((x) => x.state === "live");
    const teamOf = (addrs) => {
      let n = 0;
      const walk = (a) => live.filter((x) => x.parent === a).forEach((k) => (n++, walk(k.address)));
      addrs.forEach(walk);
      return n;
    };
    const groups = spaces().map((w) => {
      const ctxs = w.tabs
        .map((ctx) => {
          const mine = all.filter((a) => a.tab === ctx.id);
          const tabPanes = allPanes.filter((p) => p.tab === ctx.id);
          const main = this.mainPane(ctx, mine, tabPanes);
          const agent = main && mine.find((a) => a.pane === main.pane);
          let term = agent?.address ?? main?.terminal ?? null;
          if (term && w.machine && !term.includes("/")) term = `${w.machine}/${term}`;
          return { w, ctx, mine, tabPanes, main, term, team: teamOf(mine.map((a) => a.address)) };
        })
        .filter((c) => !f || [w.name, c.ctx.name, ...c.mine.map((a) => a.program?.name ?? ""), ...c.tabPanes.map(progLabel), c.main?.cwd ?? "", c.main?.branch ?? ""].join(" ").toLowerCase().includes(f));
      return { w, ctxs };
    });
    const busy = groups.filter((p) => p.w.status && p.ctxs.length);
    const quiet = groups.filter((p) => !p.w.status && p.ctxs.length);
    busy.sort((a, b) => (b.w.status === "blocked") - (a.w.status === "blocked"));
    const out = [];
    const add = (p) => {
      out.push({ kind: "head", w: p.w });
      for (const c of p.ctxs) out.push({ kind: "ctx", ...c });
    };
    busy.forEach(add);
    if (quiet.length) {
      out.push({ kind: "earlier", count: quiet.length });
      if (this.showEarlier || f) quiet.forEach(add);
    }
    out.push({ kind: "new" });
    out.push({ kind: "space", machine: null });
    for (const m of this.machines) out.push({ kind: "space", machine: m });
    return out;
  }

  go(r, cx) {
    if (!r) return;
    if (r.kind === "earlier") {
      this.at = this.rows().filter(r => r.kind !== "head").findIndex(r => r.kind === "earlier");
      this.showEarlier = !this.showEarlier;
      this.input.focus();
      cx.notify();
      return;
    }
    this.close();
    if (r.kind === "ctx") run("tab.select", { id: r.ctx.id });
    else if (r.kind === "new") run("tab.new");
    else if (r.kind === "space") run("space.new", { machine: r.machine ?? "" });
  }

  // Monochrome: blocked ● and done ✓ in full ink, working spins muted, idle ○ dim.
  glyph(t, st) {
    if (st === "working") return svg("mods/workspace-chrome/spinner.svg").size(12).flex_none().text_color(t.muted).spin(900);
    const ink = st === "blocked" || st === "done" ? t.foreground : t.dim;
    return div().w(12).flex_none().text_color(ink).child(st === "blocked" ? "●" : st === "done" ? "✓" : st === "idle" ? "○" : "·");
  }

  // "needs you 2m", "finished 12m", "working 3m", "idle 1h".
  stateLabel(t, ctx) {
    const st = ctx.status;
    if (!st) return null;
    const words = { blocked: "needs you", done: "finished", working: "working", idle: "idle" }[st];
    const age = ago(st === "working" ? ctx.working_since : ctx.changed_at);
    const el = div().flex_none().text_size(11).child(age ? `${words} ${age}` : words);
    if (st === "blocked" || st === "done") return el.font_bold().text_color(t.foreground);
    return el.text_color(st === "working" ? t.muted : t.dim);
  }

  // "1 needs you · 2 working · 3 tabs"
  tally(w) {
    const n = (s) => w.tabs.filter((x) => x.status === s).length;
    const parts = [];
    if (n("blocked")) parts.push(`${n("blocked")} needs you`);
    if (n("done")) parts.push(`${n("done")} finished`);
    if (n("working")) parts.push(`${n("working")} working`);
    parts.push(`${w.tabs.length} tab${w.tabs.length > 1 ? "s" : ""}`);
    return parts.join(" · ");
  }

  render() {
    const t = theme();
    const rows = this.rows();
    const pickable = rows.filter((r) => r.kind !== "head");
    // Opens on where you are.
    if (this.at === null) this.at = Math.max(0, pickable.findIndex((r) => r.kind === "ctx" && r.w.active && r.ctx.active));
    this.at = Math.min(this.at, pickable.length - 1);
    const sel = pickable[this.at];
    this.peekFor = sel?.kind === "ctx" ? sel.term : null;
    const peek = this.peekFor ? this.peeks[this.peekFor]?.text : null;
    // One continuous strip: each row (and the group title before it) at a fixed
    // y. Scrolling moves the strip only as far as it takes to keep the selected
    // row in view, so the arrows can't run the selection off the list.
    // A tab row is two lines; the selected one adds its preview line.
    const H = { head: 31, earlier: 35, new: 36, ctx: 46, space: 32 };
    const hOf = (r) => (r.kind === "ctx" && r === sel ? 63 : (H[r.kind] ?? 32));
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

    const row = (r) => {
      if (r.kind === "head") {
        const g = this.git[JSON.stringify([r.w.machine ?? null, this.spaceCwd(r.w)])];
        const sync = g ? [g.ahead ? `↑${g.ahead}` : "", g.behind ? `↓${g.behind}` : ""].filter(Boolean).join(" ") : "";
        return h_flex()
          .h(31)
          .px(10)
          .pt(10)
          .pb(3)
          .gap(8)
          .items_center()
          .text_size(11)
          .text_color(t.dim)
          .child(h_flex().size(18).flex_none().rounded(5).bg(spaceColor(t, r.w)).items_center().justify_center().text_size(10.5).font_bold().text_color("#ffffff").child(spaceAvatar(r.w.name)))
          .child(div().flex_none().font_semibold().text_color(t.muted).child(r.w.name))
          .when(!!r.w.machine, (el) => el.child(div().flex_none().child(`@${r.w.machine}`)))
          .when(!!r.w.branch, (el) => el.child(div().truncate().child(r.w.branch + (sync ? `  ${sync}` : ""))))
          .child(div().flex_1())
          .child(div().flex_none().child(this.tally(r.w)));
      }
      if (r.kind === "earlier") {
        return h_flex()
          .id("pk-earlier")
          .mt(6)
          .px(10)
          .py(6)
          .border_t(1)
          .border_color(t.border)
          .text_size(12)
          .text_color(t.dim)
          .cursor_pointer()
          .when(r === sel, (el) => el.bg(t.hover).text_color(t.foreground))
          .hover((s) => s.bg(t.hover).text_color(t.foreground))
          .on_click((_e, cx) => this.go(r, cx))
          .child(`earlier: ${r.count} quiet space${r.count > 1 ? "s" : ""} ${this.showEarlier ? "▴" : "▾"}`);
      }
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
      const progs = progSummary(r.tabPanes) || r.mine.map((a) => a.program?.name ?? "agent").join(" · ");
      const branch = r.main?.branch && r.main.branch !== r.w.branch ? r.main.branch : "";
      const line2 = h_flex()
        .gap(10)
        .text_size(11)
        .text_color(t.dim)
        .child(div().flex_none().text_color(t.muted).child(progs + (r.team ? `  +${r.team}` : "")))
        .child(div().flex_1().truncate().child(tilde(r.main?.cwd) + (branch ? `  ${branch}` : "")));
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
            .gap(10)
            .items_center()
            .child(this.glyph(t, r.ctx.status))
            .child(div().flex_1().truncate().text_color(t.foreground).when(here, (d) => d.font_semibold()).child(r.ctx.name))
            .when(!!r.ctx.status, (el) => el.child(this.stateLabel(t, r.ctx))),
        )
        .child(h_flex().gap(10).child(div().w(12).flex_none()).child(line2.flex_1().min_w(0)))
        .when(on, (el) =>
          el.child(
            h_flex()
              .gap(10)
              .text_size(11)
              .text_color(t.muted)
              .child(div().w(12).flex_none())
              .child(div().flex_1().truncate().child(peek ? `› ${peek}` : peek === "" ? "› (blank)" : "› …")),
          ));
    };

    return v_flex()
      .id("picker")
      .track_focus(this.handle)
      .w_full()
      .min_h(0)
      .p(18)
      .gap(10)
      .bg(t.popover)
      .text_size(13)
      .on_key_down((e, cx) => {
        const k = e.key;
        if (k === "escape") return this.close();
        if (k === "down") this.at = (this.at + 1) % pickable.length;
        else if (k === "up") this.at = (this.at + pickable.length - 1) % pickable.length;
        else if (k === "d" && e.modifiers.control) {
          if (sel?.kind === "ctx") {
            this.close();
            run("tab.close", { id: sel.ctx.id });
          }
        } else return;
        cx.stop_propagation();
        cx.notify();
      })
      .child(h_flex().items_center().child(div().flex_1().text_size(15).font_semibold().text_color(t.foreground).child("Go to…")).child(div().id("picker-esc").px(6).py(2).rounded(5).text_size(11).text_color(t.dim).cursor_pointer().hover((s) => s.bg(t.hover).text_color(t.foreground)).on_click(() => this.close()).child("Esc")))
      .child(
        h_flex().h(36).flex_none().px(10).gap(8).items_center().rounded(9).border_1().border_color(t.accent).bg(t.background)
          .child(svg("mods/workspace-chrome/search.svg").size(15).text_color(t.dim))
          .child(Input.new(this.input).flex_1().h_full().text_size(12.8).text_color(t.foreground)),
      )
      .child(
        v_flex()
          .id("pk-list")
          .on_size_change((size, cx) => {
            this.listHeight = size.height / settings().zoom;
            cx.notify();
          })
          .h(total)
          .min_h(0)
          .mb(6)
          .when(fixed, (el) =>
            el.overflow_hidden().on_scroll_wheel((e, cx) => {
              this.scroll = Math.max(0, Math.min(this.scroll - e.delta.y, maxScroll));
              // The selection follows the wheel, so the next frame doesn't scroll back to it.
              while (this.at < pickable.length - 1 && tops[rows.indexOf(pickable[this.at])] < this.scroll) this.at++;
              while (this.at > 0 && tops[rows.indexOf(pickable[this.at])] + hOf(pickable[this.at]) > this.scroll + height) this.at--;
              cx.notify();
            }))
          .children(rows.map((r, i) => (visible(i) ? place(row(r), i) : null)).filter(Boolean)),
      );
  }
}
