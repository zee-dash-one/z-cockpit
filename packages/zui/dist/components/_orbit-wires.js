// z-orbit connector paths: pure functions, no DOM.
// Output is an SVG path `d` with absolute M/L commands, rounded to 2 decimals.

const n2 = (v) => String(Math.round(v * 100) / 100);
const P = (p) => `${n2(p.x)} ${n2(p.y)}`;

/** A diagonal from `from` to `lineStart`, then horizontal to `lineEnd`. */
export function wireToHeader(from, lineStart, lineEnd) {
  return `M ${P(from)} L ${P(lineStart)} L ${P(lineEnd)}`;
}

/** From `from` diagonally to (to.x - elbow, to.y), then horizontal to `to`. */
export function wireToItem(from, to, elbow = 24) {
  return `M ${P(from)} L ${P({ x: to.x - elbow, y: to.y })} L ${P(to)}`;
}
