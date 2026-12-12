// Rules over zui CSS.
//   prefix:  every class selector starts with "z-".
//   spacing: in layout, components and utilities, spacing properties use only 0, auto or --z-* tokens.
//   color:   in the same scopes, no #hex, rgb(), rgba(), hsl() or hsla() (use tokens, color-mix, transparent, currentColor).
//   motion:  in the same scopes, transition and animation times come from --z-dur-* (0s and 0ms pass).
const SPACING_PROP = /^(padding|margin|gap|grid-gap|row-gap|column-gap|grid-row-gap|grid-column-gap|inset|--z-gap)(-[a-z-]+)?$/i;
const MOTION_PROP = /^(transition|animation)(-duration|-delay)?$/i;
const URL_HEX = /url\([^)]*%23[0-9a-f]{3,8}(?![\w-])/i; // URL-encoded #hex inside a data: URI
const RAW_COLOR = /#[0-9a-f]{3,8}(?![\w-])|(?<![\w-])(?:rgba?|hsla?)\(/i;
const RAW_TIME = /(?<![\w.-])(\d*\.?\d+)m?s(?![\w-])/gi;
const SPACED_SCOPES = new Set(['layout', 'components', 'utilities']);
const UNITS = 'px|rem|em|%|vw|vh|vi|vb|vmin|vmax|dvh|svh|lvh|dvw|svw|lvw|cqi|cqb|cqw|cqh|cqmin|cqmax|ch|ex|cap|ic|lh|rlh|pt|pc|cm|mm|in|q';
const UNIT_NUMBER = new RegExp(`(?<![\\w-])-?\\d*\\.?\\d+(?:${UNITS})(?![\\w-])`, 'i');
// innermost var(): its argument holds no parentheses
const INNER_VAR = /var\(\s*(--[\w-]+)\s*(?:,([^()]*))?\)/i;

/** True when the value carries a hard-coded color. url(...) is skipped: "#id" there is a fragment. */
function rawColor(value) {
  return URL_HEX.test(value) || RAW_COLOR.test(value.replace(/url\([^)]*\)/gi, ' '));
}

/** True when the value carries a loose, non-zero time outside a var(). */
function rawTime(value) {
  let v = value;
  for (let m = v.match(INNER_VAR); m; m = v.match(INNER_VAR)) v = v.slice(0, m.index) + ' ' + v.slice(m.index + m[0].length);
  return [...v.matchAll(RAW_TIME)].some((m) => parseFloat(m[1]) !== 0);
}

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

/** True when the value carries a raw length: outside a var(), in a var() fallback, or through a non-zui variable. */
function rawSpacing(value) {
  let v = value;
  for (let m = v.match(INNER_VAR); m; m = v.match(INNER_VAR)) {
    if (!m[1].startsWith('--z-')) return true;
    if (m[2] && UNIT_NUMBER.test(m[2])) return true;
    v = v.slice(0, m.index) + ' ' + v.slice(m.index + m[0].length);
  }
  return UNIT_NUMBER.test(v);
}

export function lint(css, { scope } = {}) {
  const out = [];
  const src = stripComments(css);
  const stack = []; // { kind: 'at'|'rule', layer?: string, selector?: string }
  let buf = '';
  const layerOf = () => {
    if (scope) return scope;
    for (let i = stack.length - 1; i >= 0; i--) if (stack[i].layer) return stack[i].layer;
    return null;
  };
  const ruleOf = () => {
    for (let i = stack.length - 1; i >= 0; i--) if (stack[i].kind === 'rule') return stack[i];
    return null;
  };
  for (const ch of src) {
    if (ch === '{') {
      // nested blocks may sit after declarations: the prelude is the text after the last ';'
      const cut = buf.lastIndexOf(';') + 1;
      checkDeclarations(buf.slice(0, cut));
      const prelude = buf.slice(cut).trim();
      buf = '';
      if (prelude.startsWith('@')) {
        const m = prelude.match(/^@layer\s+zui\.(\w+)/);
        stack.push({ kind: 'at', layer: m ? m[1] : undefined });
        continue;
      }
      for (const m of prelude.matchAll(/\.(-?[A-Za-z_][\w-]*)/g)) {
        if (!m[1].startsWith('z-')) out.push({ rule: 'prefix', selector: `.${m[1]}`, detail: prelude });
      }
      stack.push({ kind: 'rule', selector: prelude });
    } else if (ch === '}') {
      checkDeclarations(buf);
      buf = '';
      stack.pop();
    } else {
      buf += ch;
    }
  }

  function checkDeclarations(text) {
    const rule = ruleOf();
    if (!rule || !SPACED_SCOPES.has(layerOf())) return;
    for (const decl of text.split(';')) {
      const i = decl.indexOf(':');
      if (i < 0) continue;
      const prop = decl.slice(0, i).trim();
      const value = decl.slice(i + 1).trim();
      if (SPACING_PROP.test(prop) && rawSpacing(value)) {
        out.push({ rule: 'spacing', selector: rule.selector, detail: `${prop}: ${value}` });
      }
      if (rawColor(value)) out.push({ rule: 'color', selector: rule.selector, detail: `${prop}: ${value}` });
      if (MOTION_PROP.test(prop) && rawTime(value)) {
        out.push({ rule: 'motion', selector: rule.selector, detail: `${prop}: ${value}` });
      }
    }
  }
  return out;
}
