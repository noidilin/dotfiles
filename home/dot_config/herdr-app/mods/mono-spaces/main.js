// Keeps every space's avatar color gray, to match the monochrome herdr TUI.
// Herdr's own mods (picker, spaces) give each new space a color name once and
// keep it in shared "space.colors"; they also accept a #rrggbb there, so this
// writes one gray for every space and checks again each second for new ones.
// Lives in a 0px block of the layout so it always runs.
import { View, div } from "gpui-kit";
import { shared, setShared, spaces } from "herdr";

const GRAY = "#707070"; // white avatar letters stay readable in light and dark
const EVERY_MS = 1000;

export default class MonoSpaces extends View {
  init(_props, cx) {
    const tick = () => {
      this.paint();
      cx.timer.after(EVERY_MS, tick);
    };
    tick();
  }

  paint() {
    const colors = shared("space.colors") ?? {};
    const next = Object.fromEntries(spaces().map((p) => [p.id, GRAY]));
    const same = Object.keys(next).length === Object.keys(colors).length
      && Object.entries(next).every(([id, c]) => colors[id] === c);
    if (!same) setShared("space.colors", next);
  }

  render() {
    return div();
  }
}
