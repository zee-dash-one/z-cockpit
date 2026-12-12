// pagination: <nav class="z-pagination" aria-label="…"><ul></ul></nav>, rendered as « ‹ 1 2 3 … 8 › ».
// The window shows the first and last page and the neighbours of the current one, with an ellipsis for each hole. The
// current page is the button with aria-current="page"; the arrows at an end are disabled. Focus survives a re-render.
//
//   pager(nav, { total, page, onChange })  -> { set(page, total?), get() }
//     builds the list inside nav's <ul>; the table (and any host) drives it through this. onChange(page, total) runs when
//     the USER picks a page, never from set(), so a host can call set() without looping.
//   data-z="pagination"  with data-z-total and data-z-page does the same on a bare element and fires a "z-pagination" event
//     (detail { page, total }) on the nav when the user picks a page.
// Without JS the markup ships a static list (docs) and works as a plain control that does nothing; the module re-renders it.
const bound = new WeakMap(); // nav -> teardown function

const GLYPH = { first: '«', prev: '‹', next: '›', last: '»' };
const LABEL = { first: 'Primeira página', prev: 'Página anterior', next: 'Próxima página', last: 'Última página' };

/** Page numbers to show around `cur`, with '…' for each hole (a hole of one page shows that page instead). */
function windowOf(cur, total) {
  const keep = new Set([1, total, cur - 1, cur, cur + 1]);
  if (cur <= 3) for (const n of [1, 2, 3]) keep.add(n);
  if (cur >= total - 2) for (const n of [total - 2, total - 1, total]) keep.add(n);
  const nums = [...keep].filter((n) => n >= 1 && n <= total).sort((a, b) => a - b);
  const out = [];
  nums.forEach((n, i) => {
    if (i && n - nums[i - 1] === 2) out.push(n - 1);
    else if (i && n - nums[i - 1] > 2) out.push('…');
    out.push(n);
  });
  return out;
}

export function pager(nav, { total = 1, page = 1, onChange } = {}) {
  const doc = nav.ownerDocument;
  let ul = nav.querySelector('ul');
  if (!ul) {
    ul = doc.createElement('ul');
    nav.append(ul);
  }
  let tot = Math.max(1, Math.floor(total));
  let cur = Math.max(1, Math.min(tot, Math.floor(page)));

  function item(go, label, text, off) {
    const li = doc.createElement('li');
    li.className = 'z-pagination__item';
    const b = doc.createElement('button');
    b.setAttribute('type', 'button');
    b.className = 'z-pagination__btn';
    b.setAttribute('data-go', go);
    b.setAttribute('aria-label', label);
    b.disabled = !!off;
    b.textContent = text;
    li.append(b);
    return li;
  }

  function render() {
    const active = doc.activeElement;
    const had = active && ul.contains(active) ? active.getAttribute('data-go') : null;
    ul.textContent = '';
    ul.append(item('first', LABEL.first, GLYPH.first, cur === 1));
    ul.append(item('prev', LABEL.prev, GLYPH.prev, cur === 1));
    for (const n of windowOf(cur, tot)) {
      if (n === '…') {
        const gap = doc.createElement('li');
        gap.className = 'z-pagination__gap';
        gap.setAttribute('aria-hidden', 'true');
        gap.textContent = '…';
        ul.append(gap);
        continue;
      }
      const li = item(String(n), `Página ${n}`, String(n), false);
      if (n === cur) li.children[0].setAttribute('aria-current', 'page');
      ul.append(li);
    }
    ul.append(item('next', LABEL.next, GLYPH.next, cur === tot));
    ul.append(item('last', LABEL.last, GLYPH.last, cur === tot));
    if (had) {
      const buttons = Array.from(ul.querySelectorAll('button'));
      const again = buttons.find((b) => b.getAttribute('data-go') === had && !b.disabled) || buttons.find((b) => b.getAttribute('aria-current') === 'page');
      if (again) again.focus();
    }
  }

  function go(n) {
    n = Math.max(1, Math.min(tot, n));
    if (n === cur) return;
    cur = n;
    render();
    if (onChange) onChange(cur, tot);
  }

  const onClick = (e) => {
    const b = e.target.closest('button');
    if (!b || b.disabled || !ul.contains(b)) return;
    const g = b.getAttribute('data-go');
    go(g === 'first' ? 1 : g === 'last' ? tot : g === 'prev' ? cur - 1 : g === 'next' ? cur + 1 : parseInt(g, 10));
  };
  ul.addEventListener('click', onClick);
  render();

  return {
    set(p, t) {
      if (t !== undefined) tot = Math.max(1, Math.floor(t));
      cur = Math.max(1, Math.min(tot, Math.floor(p)));
      render();
    },
    get: () => cur,
    /** Removes the click listener (the list stays as it is). */
    destroy: () => ul.removeEventListener('click', onClick),
  };
}

export function init(nav) {
  if (bound.has(nav)) return;
  const p = pager(nav, {
    total: Number(nav.getAttribute('data-z-total')) || 1,
    page: Number(nav.getAttribute('data-z-page')) || 1,
    onChange(page, total) {
      nav.dispatchEvent(new CustomEvent('z-pagination', { bubbles: true, detail: { page, total } }));
    },
  });
  bound.set(nav, p.destroy);
}

export function destroy(nav) {
  const off = bound.get(nav);
  if (!off) return;
  off();
  bound.delete(nav);
}
