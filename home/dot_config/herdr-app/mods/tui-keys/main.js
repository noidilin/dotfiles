// Key commands that need a little logic, sent from keys.json as tui-keys.<command>.
// Lives in a 0px block of the layout so a copy is always running to receive them.
//
// left/down/up/right: Ctrl+H/J/K/L like smart-splits.nvim in the herdr TUI. In
// (n)vim the key goes to the editor, so its own window moves keep working;
// anywhere else it moves between Herdr panes. smart-splits' herdr backend stays
// off in Herdr Desktop (no $HERDR_PANE_ID), so at nvim's edge window the key
// stops there instead of crossing panes.
//
// sidebar: between the full sidebar and the slim rail (spaces as numbers with
// their status), as the title bar's sidebar button does, rather than hiding it.
import { View, div } from "gpui-kit";
import { focused, hc, layout, nextCommand, panes, run, setShared, shared, window } from "herdr";

const EDITORS = new Set(["nvim", "vim", "vi"]);
const KEYS = { left: "ctrl+h", down: "ctrl+j", up: "ctrl+k", right: "ctrl+l" };

function find(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children ?? []) {
    const found = find(child, id);
    if (found) return found;
  }
  return null;
}

// Same rule as Herdr's workspace-chrome and Better Sidebar: narrower than 160px is the rail.
function toggleSidebar() {
  const width = find(layout(), "sidebar")?.size?.px ?? Infinity;
  const narrow = width < 160;
  if (!narrow) setShared("sidebar.width", width);
  setShared("sidebar.collapsed", !narrow);
  // 44px on macOS too: better-tabs pads the tab bar for the traffic lights.
  const rail = 44;
  run("layout.resize", { id: "sidebar", px: narrow ? (shared("sidebar.width") ?? 240) : rail });
}

export default class TuiKeys extends View {
  init(_props, cx) {
    cx.spawn(async (cx) => {
      for (;;) {
        const command = await nextCommand();
        if (command === "sidebar") toggleSidebar();
        else this.move(command, cx);
      }
    });
  }

  move(direction, cx) {
    const key = KEYS[direction];
    if (!key) return;
    const at = focused();
    const pane = at?.pane ? panes().find((p) => p.pane === at.pane) : null;
    if (at?.terminal && EDITORS.has(pane?.program?.key)) {
      const pending = hc(["keys", at.terminal, key]);
      cx.spawn(async () => {
        const result = await pending;
        if (result.code !== 0) console.log(`tui-keys: ${result.stderr}`);
      });
      return;
    }
    run("pane.go", { direction });
  }

  render() {
    return div();
  }
}
