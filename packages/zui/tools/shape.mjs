// Corner shape engine. Each corner is drawn with 5 points; a per-corner factor --z-k-{tl,tr,br,bl}
// blends them from a straight chamfer (0) to a quarter circle (1). --z-corner sets the size and
// --z-corner-scale scales it (0 = square corner). Components only set --z-corner and use the tokens:
//   --z-clip       outer outline
//   --z-clip-fill  inner fill, for an element inset by 1px (border made from the parent background)
//   --z-ring-1/2   1px / 2px ring (outer minus inner, evenodd), for borders and focus rings
//   --z-pts-{c}    the 5 points of one corner, for custom outlines (arrows, single-cut buttons)

const DX = [0, -0.1739, -0.2071, -0.1327, 0];
const DY = [0, -0.1327, -0.2071, -0.1739, 0];
const CORNERS = ['tl', 'tr', 'br', 'bl'];

/** Fractions of the corner size for point i (0..4) of the top-left corner: linear chord + delta to the arc. */
export function cornerFactors(i) {
  return { lx: i / 4, ly: 1 - i / 4, dx: DX[i], dy: DY[i] };
}

function term(base, delta, k) {
  if (!delta) return `${base}`;
  return `${base} - ${Math.abs(delta)} * var(--z-k-${k})`;
}

function factor(i, k) {
  const f = cornerFactors(i);
  return { fx: `(${term(f.lx, f.dx, k)})`, fy: `(${term(f.ly, f.dy, k)})` };
}

/** Points of one corner, clockwise. TL and BR use the index as is; TR and BL mirror it. */
export function cornerPoints(corner, size, offset) {
  const out = [];
  for (let j = 0; j < 5; j++) {
    const i = corner === 'tr' || corner === 'bl' ? 4 - j : j;
    const { fx, fy } = factor(i, corner);
    const x = `${offset} + ${size} * ${fx}`;
    const y = `${offset} + ${size} * ${fy}`;
    if (corner === 'tl') out.push(`calc(${x}) calc(${y})`);
    if (corner === 'tr') out.push(`calc(100% - ${offset} - ${size} * ${fx}) calc(${y})`);
    if (corner === 'br') out.push(`calc(100% - ${offset} - ${size} * ${fx}) calc(100% - ${offset} - ${size} * ${fy})`);
    if (corner === 'bl') out.push(`calc(${x}) calc(100% - ${offset} - ${size} * ${fy})`);
  }
  return out;
}

/** 20 points, clockwise from the top-left corner. sizes: { tl, tr, br, bl } as CSS lengths. */
export function points(sizes, offset) {
  return CORNERS.flatMap((c) => cornerPoints(c, sizes[c], offset));
}

const OUTER = { tl: 'var(--z-e)', tr: 'var(--z-e)', br: 'var(--z-e)', bl: 'var(--z-e)' };
const inner = (t) => Object.fromEntries(CORNERS.map((c) => [c, `var(--z-e${t}-${c})`]));

function ring(t) {
  const o = points(OUTER, '0px');
  const i = points(inner(t), `${t}px`);
  return `polygon(evenodd, ${o.join(', ')}, ${o[0]}, ${i.join(', ')}, ${i[0]})`;
}

/** The generated rules: clip tokens on `selectors`, ring tokens on `ringSelectors`. */
export function shapeCss(selectors, ringSelectors) {
  const out = [];
  if (selectors.length) {
    const decl = ['--z-e: calc(var(--z-corner) * var(--z-corner-scale));'];
    for (const c of CORNERS) {
      // inner size keeps the border 1px (2px) thick on the diagonal (0.586 = 1 - tan 22.5°·√2) and on the arc
      decl.push(`--z-e1-${c}: max(0px, calc(var(--z-e) - 1px * (0.586 + 0.414 * var(--z-k-${c}))));`);
      decl.push(`--z-e2-${c}: max(0px, calc(var(--z-e) - 2px * (0.586 + 0.414 * var(--z-k-${c}))));`);
    }
    decl.push(`--z-clip: polygon(${points(OUTER, '0px').join(', ')});`);
    decl.push(`--z-clip-fill: polygon(${points(inner(1), '0px').join(', ')});`);
    for (const c of CORNERS) decl.push(`--z-pts-${c}: ${cornerPoints(c, 'var(--z-e)', '0px').join(', ')};`);
    out.push(`${selectors.join(', ')} {\n  ${decl.join('\n  ')}\n}`);
  }
  if (ringSelectors.length) {
    out.push(`${ringSelectors.join(', ')} {\n  --z-ring-1: ${ring(1)};\n  --z-ring-2: ${ring(2)};\n}`);
  }
  return out.join('\n');
}
