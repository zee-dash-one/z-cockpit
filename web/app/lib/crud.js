// DOM pieces for the CRUD screens: a field-driven form in a z-dialog, a one-time token dialog and the write helper.
// Validation logic lives in forms.js (pure). Everything shown is set through h(), so API text stays text.
import { h } from "./dom.js";
import { mapApiErrors } from "./forms.js";
import { errorMessage } from "./errors.js";
import { alertBox, nextId, button } from "./ui.js";

/**
 * field: { name, label, type: text|textarea|select|checkbox|checkboxes|number|datetime-local,
 *          options?: [{ value, label }], hint?, maxlength?, rows?, counter?, readonly?, placeholder?, show?(values) }
 * Resolves with onSubmit's result after a successful save, or null when the dialog is cancelled.
 */
export function formDialog({ title, intro, fields, values = {}, submitLabel = "Salvar", validate, onSubmit, danger = false, mapError = mapApiErrors }) {
  return new Promise((resolve) => {
    const tid = nextId("frm-t");
    const wrappers = new Map();
    const controls = new Map();
    const errorEls = new Map();
    const general = h("div", { class: "z-stack z-gap-2", role: "alert" });

    const read = () => {
      const out = {};
      for (const f of fields) {
        const c = controls.get(f.name);
        if (f.type === "checkbox") out[f.name] = c.checked;
        else if (f.type === "checkboxes") out[f.name] = [...c.querySelectorAll("input:checked")].map((i) => i.value);
        else out[f.name] = c.value;
      }
      return out;
    };
    const applyShow = () => {
      const v = read();
      for (const f of fields) if (f.show) wrappers.get(f.name).hidden = !f.show(v);
    };
    const showErrors = (fieldErrors) => {
      for (const f of fields) {
        const msg = fieldErrors[f.name];
        const el = errorEls.get(f.name);
        el.textContent = msg || "";
        el.hidden = !msg;
        const c = controls.get(f.name);
        const target = f.type === "checkboxes" ? c : c;
        if (msg) target.setAttribute("aria-invalid", "true"); else target.removeAttribute("aria-invalid");
      }
    };

    for (const f of fields) {
      const id = nextId(`f-${f.name}`);
      const init = values[f.name];
      let control;
      if (f.type === "textarea") {
        control = h("textarea", { id, rows: f.rows || 5, maxlength: f.maxlength, placeholder: f.placeholder, readonly: f.readonly });
        control.value = init ?? "";
      } else if (f.type === "select") {
        control = h("select", { id }, (f.options || []).map((o) => h("option", { value: o.value }, o.label)));
        control.value = init ?? "";
      } else if (f.type === "checkbox") {
        control = h("input", { id, type: "checkbox" });
        control.checked = !!init;
      } else if (f.type === "checkboxes") {
        const chosen = new Set(init || []);
        control = h("div", { id, class: "app-actions", role: "group", "aria-labelledby": `${id}-l` },
          (f.options || []).map((o) => { const cb = h("input", { type: "checkbox", value: o.value }); cb.checked = chosen.has(o.value); return h("label", { class: "z-check" }, cb, h("span", null, o.label)); }));
      } else {
        control = h("input", { id, type: f.type || "text", maxlength: f.maxlength, placeholder: f.placeholder, readonly: f.readonly, autocomplete: "off" });
        control.value = init ?? "";
      }
      const errEl = h("span", { class: "z-field__error", id: `${id}-e`, hidden: true });
      const hint = f.hint ? h("span", { class: "z-field__hint", id: `${id}-h` }, f.hint) : null;
      control.setAttribute("aria-describedby", [hint ? `${id}-h` : "", `${id}-e`].filter(Boolean).join(" "));
      const counter = f.counter ? h("span", { class: "z-field__hint", "aria-live": "off" }) : null;
      if (counter) { const upd = () => { counter.textContent = `${Array.from(control.value).length} caracteres`; }; control.addEventListener("input", upd); upd(); }
      const label = f.type === "checkbox"
        ? h("label", { class: "z-check", for: id }, control, h("span", null, f.label))
        : h("label", { class: "z-field__label", for: f.type === "checkboxes" ? undefined : id, id: `${id}-l` }, f.label);
      const holder = f.type === "textarea" ? h("div", { class: "z-textarea" }, control) : f.type === "checkbox" || f.type === "checkboxes" ? control : h("span", { class: `z-input${f.type === "select" ? " z-select" : ""}` }, control);
      wrappers.set(f.name, h("div", { class: "z-field" }, f.type === "checkbox" ? null : label, f.type === "checkbox" ? label : holder, counter, hint, errEl));
      controls.set(f.name, control);
      errorEls.set(f.name, errEl);
      control.addEventListener("change", applyShow);
      control.addEventListener("input", () => { if (control.getAttribute("aria-invalid")) { control.removeAttribute("aria-invalid"); const e = errorEls.get(f.name); e.hidden = true; e.textContent = ""; } });
    }

    const submit = h("button", { type: "submit", class: `z-btn ${danger ? "z-btn--danger" : "z-btn--primary"}` }, submitLabel);
    const cancel = h("button", { type: "button", class: "z-btn", onclick: () => dlg.close() }, "Cancelar");
    const form = h("form", { class: "z-dialog__form app-form", novalidate: true },
      h("h4", { class: "z-dialog__title", id: tid }, title),
      h("div", { class: "z-dialog__body z-stack z-gap-3" }, intro ? h("p", { class: "app-sub" }, intro) : null, general, [...wrappers.values()]),
      h("div", { class: "z-dialog__actions" }, cancel, submit));
    const dlg = h("dialog", { class: `z-dialog app-dialog app-dialog--full${danger ? " z-dialog--danger" : ""}`, "aria-labelledby": tid }, form);
    let result = null;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      general.replaceChildren();
      const v = read();
      const errors = validate ? validate(v) : {};
      showErrors(errors);
      const first = fields.find((f) => errors[f.name]);
      if (first) { const c = controls.get(first.name); (c.matches("input,select,textarea") ? c : c.querySelector("input"))?.focus(); return; }
      submit.setAttribute("aria-busy", "true");
      submit.disabled = true;
      try {
        result = await onSubmit(v);
        dlg.close();
      } catch (err) {
        const { fields: fe0, general: ge } = mapError(err, fields.map((f) => f.name));
        const known = new Set(fields.map((f) => f.name));
        const fe = Object.fromEntries(Object.entries(fe0).filter(([k]) => known.has(k)));
        showErrors(fe);
        if (ge || !Object.keys(fe).length) general.replaceChildren(alertBox("fail", "Não foi possível salvar", ge || errorMessage(err)));
      } finally {
        submit.removeAttribute("aria-busy");
        submit.disabled = false;
      }
    });
    dlg.addEventListener("close", () => { dlg.remove(); resolve(result); });
    document.body.appendChild(dlg);
    applyShow();
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    const firstControl = [...controls.values()].find((c) => c.matches?.("input:not([readonly]),select,textarea"));
    firstControl?.focus();
  });
}

/**
 * Shows a secret exactly once. The value lives only in this dialog (input value and the copy button); closing removes the
 * whole dialog, so nothing stays in the DOM. Never stored in localStorage, the URL or any variable that outlives the call.
 */
export function secretDialog({ title, warning, secret, label = "Token" }) {
  return new Promise((resolve) => {
    const tid = nextId("sec-t"), iid = nextId("sec-i"), sid = nextId("sec-s");
    const input = h("input", { id: iid, type: "text", readonly: true, autocomplete: "off", spellcheck: "false", onfocus: (e) => e.target.select() });
    input.value = secret;
    const status = h("p", { id: sid, class: "app-sub", role: "status", "aria-live": "polite" }, "Copie agora: depois que você fechar esta janela, o valor não aparece de novo.");
    const copy = h("button", { type: "button", class: "z-btn z-btn--primary", "data-z": "copy", "data-z-copy": secret, "data-z-copy-status": sid }, "Copiar");
    const dlg = h("dialog", { class: "z-dialog z-dialog--danger app-dialog", "aria-labelledby": tid },
      h("form", { method: "dialog", class: "z-dialog__form" },
        h("h4", { class: "z-dialog__title", id: tid }, title),
        h("div", { class: "z-dialog__body z-stack z-gap-3" }, alertBox("warn", "Mostrado uma única vez", warning),
          h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: iid }, label), h("span", { class: "z-input" }, input)), copy, status),
        h("div", { class: "z-dialog__actions" }, h("button", { type: "submit", class: "z-btn", value: "done" }, "Já guardei, fechar"))));
    dlg.addEventListener("close", () => { input.value = ""; copy.removeAttribute("data-z-copy"); dlg.remove(); resolve(); });
    document.body.appendChild(dlg);
    import("/cockpit/zui/zui.js").then((z) => z.init(dlg));
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  });
}

/** Opens a form and, when it saved, tells the screen (toast + reload). */
export async function runForm(ctx, opts, okTitle, okText) {
  const result = await formDialog(opts);
  if (result !== null) {
    ctx.notify("ok", okTitle, typeof okText === "function" ? okText(result) : okText);
    ctx.reload();
  }
  return result;
}

/** Runs a write (button busy, toast on error). Returns true on success. */
export async function doWrite(ctx, btn, fn, okTitle, okText) {
  btn.setAttribute("aria-busy", "true");
  btn.disabled = true;
  try {
    await fn();
    ctx.notify("ok", okTitle, okText);
    ctx.reload();
    return true;
  } catch (err) {
    ctx.notify("fail", "Não deu certo", errorMessage(err));
    return false;
  } finally {
    btn.removeAttribute("aria-busy");
    btn.disabled = false;
  }
}

export { button };

/** A labelled project <select> that navigates to `#/<base>/<slug>` when changed. */
export function projectPicker({ projects, slug, base, label = "Projeto" }) {
  const id = nextId("pick");
  const sel = h("select", { id, onchange: (e) => { location.hash = `#/${base}/${encodeURIComponent(e.target.value)}`; } },
    projects.map((p) => h("option", { value: p.slug }, p.name || p.slug)));
  sel.value = slug;
  return h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: id }, label), h("span", { class: "z-input z-select" }, sel));
}

/** Writes a typed filter state into a toolbar select; calls onChange with the new value. */
export function filterSelect({ label, value, options, onChange }) {
  const id = nextId("flt");
  const sel = h("select", { id, onchange: (e) => onChange(e.target.value) }, options.map((o) => h("option", { value: o.value }, o.label)));
  sel.value = value;
  return h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: id }, label), h("span", { class: "z-input z-select" }, sel));
}
