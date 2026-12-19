// Fixed delivery actions offered by the server after an agent run:
// https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2336
// The agent's text never chooses a command, target or commit: explicit restart requests use the fixed server template
// and asks the server for the fixed action id; the server revalidates the allowlist and the commit.
import { h } from "./dom.js";
import { button } from "./ui.js";
import { errorMessage } from "./errors.js";
import { lastError } from "./job-progress.js";

const STATE_WORD = {
  requested: "Aguardando aprovação",
  approved: "Na fila",
  running: "Em execução",
  done: "Concluída",
  failed: "Falhou",
  rejected: "Recusada",
  expired: "Expirou",
};
const ACTIVE = new Set(["requested", "approved", "running", "done"]);
const RETRY = new Set(["failed", "rejected", "expired"]);

/** The action objects the server attached to a report (ignores malformed entries). */
export function actionsOf(report) {
  const list = report && Array.isArray(report.actions) ? report.actions : [];
  return list.filter((a) => a && typeof a === "object"
    && ["id", "label", "kind", "target"].every((k) => typeof a[k] === "string" && a[k]));
}

export async function createActionJob(api, sourceJobId, actionId) {
  return api(`jobs/${encodeURIComponent(sourceJobId)}/actions/${encodeURIComponent(actionId)}`, { method: "POST" });
}

/** Approves a prepared job, answering the server's double-confirmation (428 + confirm_token) in the same click. */
export async function approveJob(api, jobId) {
  try {
    return await api(`jobs/${jobId}/approve`, { method: "POST", body: {} });
  } catch (err) {
    if (err && err.status === 428 && err.data && err.data.confirm_token) {
      return api(`jobs/${jobId}/approve`, { method: "POST", body: { confirm_token: err.data.confirm_token } });
    }
    throw err;
  }
}

function stateText(action) {
  const state = action.job_state;
  if (!state || !STATE_WORD[state]) return "";
  const id = action.job_id ? `Job #${action.job_id}: ` : "";
  const err = state === "failed" && action.job_error ? ` — ${lastError(action.job_error)}` : "";
  return `${id}${STATE_WORD[state]}${err}`;
}

function defaultApi(...args) {
  return import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
}

const restartTemplate = {
  id: "restart_cockpit", label: "Reiniciar Cockpit", target: "z-cockpit.service",
  effect: "Ao clicar, você aprova o reinício da API com o código já instalado. O acesso pode cair por alguns segundos.",
};
const restartRequests = new Map();

function requestRestart(api, jobId) {
  if (!restartRequests.has(jobId)) {
    const request = api("jobs/from-template", { method: "POST", body: { template_id: "restart-cockpit" } })
      .catch((error) => { restartRequests.delete(jobId); throw error; });
    restartRequests.set(jobId, request);
  }
  return restartRequests.get(jobId);
}

function actionCard(action, { jobId, api, follow }) {
  const callApi = api || defaultApi;
  const state = action.job_state || null;
  const active = ACTIVE.has(state);
  const available = action.available !== false;
  let pending = null;
  let followed = false;

  const status = h("span", { class: "da__status app-sub", role: "status", "aria-live": "polite" });
  const initial = stateText(action) || (!available ? `Indisponível: ${action.reason || "fora da allowlist do servidor"}` : "");
  if (initial) status.textContent = initial;

  const meta = h("div", { class: "da__meta app-sub" },
    h("span", null, "Alvo: ", h("span", { class: "app-mono" }, action.target)),
    action.commit_short || action.commit
      ? h("span", null, "Commit: ", h("span", { class: "app-mono", title: action.commit || action.commit_short }, action.commit_short || String(action.commit).slice(0, 7)))
      : null);
  const effect = action.effect ? h("p", { class: "da__effect" }, action.effect) : null;
  const details = h("div", { class: "da__details" },
    h("strong", { class: "da__label" }, action.label), effect, meta, status);

  const retry = RETRY.has(state);
  let btn = null;
  if (!active) {
    const label = retry ? `${action.label} · tentar novamente` : action.label;
    btn = button(label, {
      kind: available ? "primary" : "",
      disabled: !available,
      title: available ? undefined : (action.reason || "ação indisponível"),
    });
    if (!available) btn.disabled = true;
    if (available) {
      btn.addEventListener("click", async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        btn.setAttribute("aria-busy", "true");
        status.textContent = pending && pending.state === "requested" ? "Aprovando a ação…" : "Pedindo a ação…";
        try {
          if (!pending || pending.state !== "requested") {
            pending = action === restartTemplate
              ? await requestRestart(callApi, jobId)
              : await createActionJob(callApi, jobId, action.id);
          }
          let job = pending;
          if (!job || job.state === "requested") {
            job = await approveJob(callApi, job.id);
            pending = job;
            if (action === restartTemplate) restartRequests.set(jobId, Promise.resolve(job));
          }
          status.textContent = `Job #${job.id}: ${STATE_WORD[job.state] || job.state}`;
          if (follow && !followed) {
            followed = true;
            const short = action.commit_short || (action.commit ? String(action.commit).slice(0, 7) : "");
            follow(job, { label: `${action.label}${short ? ` · ${short}` : ""}` });
          }
          btn.setAttribute("hidden", "");
          btn.disabled = true;
        } catch (err) {
          const duplicate = err && err.status === 409 && !pending;
          status.textContent = duplicate ? `Não foi pedida de novo: ${errorMessage(err)}` : `Não deu certo: ${errorMessage(err)}`;
          btn.disabled = !!duplicate;
          if (!duplicate) btn.removeAttribute("aria-busy");
        } finally {
          if (!btn.disabled) btn.removeAttribute("aria-busy");
        }
      });
    }
  }

  return h("article", { class: "da__card", "data-action": action.id, "data-available": available ? "true" : "false" },
    details, btn ? h("div", { class: "da__act" }, btn) : null);
}

/** DOM section of the delivery actions of a report, or null when the report has none. */
export function deliveryActionsView(report, { jobId = null, api = null, follow = null } = {}) {
  const actions = actionsOf(report);
  const requested = report?.structured && Array.isArray(report.precisa) && report.precisa.some(
    (item) => typeof item === "string" && /^(?:reiniciar (?:o )?(?:z-)?cockpit(?:\.service)?|restart (?:do )?(?:z-)?cockpit)\.?$/i.test(item.trim())
  );
  if (jobId && requested && !actions.some((a) => ["install_cockpit", "restart_cockpit"].includes(a.id))) {
    actions.push(restartTemplate);
  }
  if (!actions.length) return null;
  return h("section", { class: "rr__sec da", "data-sec": "actions" },
    h("h5", { class: "rr__head" }, "Ações desta entrega"),
    h("div", { class: "da__list" }, actions.map((a) => actionCard(a, { jobId, api, follow }))));
}
