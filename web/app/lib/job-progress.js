// What the toast says about an agent run (pure). Only the states the API can tell apart: there is no live agent output.

const FINAL = new Set(["done", "failed", "rejected", "expired"]);

/** The line of a job error worth reading: the last "Error:" line, else the last line (the field is a cut tail). */
export function lastError(text) {
  const lines = String(text || "").split("\n").map((l) => l.trim()).filter(Boolean);
  const line = [...lines].reverse().find((l) => /^error\b/i.test(l)) || lines.at(-1) || "";
  return line.length > 200 ? `${line.slice(0, 197)}...` : line;
}

function elapsed(from, now) {
  const s = Math.floor((now - Date.parse(from)) / 1000);
  if (!Number.isFinite(s) || s < 0) return "";
  return s < 60 ? `há ${s} s` : `há ${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}

/** True while an approved run is still waiting for its date and time. */
export const isScheduled = (job, now = Date.now()) => !!job && job.state === "approved" && Date.parse(job.not_before || "") > now;

const when = (iso) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

/** { title, text, tone, final, actions: approve|cancel|failure|retry|refresh } */
export function progress({ job = null, sending = false, sendError = null, offline = false, hasDoc = false, now = Date.now() }) {
  const out = (title, text, tone, actions = [], final = false) => ({ title, text, tone, actions, final });
  if (sendError) return out("O pedido não foi enviado", sendError, "fail", [], true);
  if (sending) return out("Enviando tarefa…", "", "info");
  if (!job) return out("Consultando a tarefa…", offline ? "Sem resposta do cockpit, tentando de novo." : "", "info");
  const retrying = offline && !FINAL.has(job.state) ? " (sem resposta do cockpit, tentando de novo)" : "";
  switch (job.state) {
    case "requested": return out("Aguardando a sua aprovação", `O agente só começa depois que você aprovar.${retrying}`, "warn", ["approve"]);
    case "approved": if (isScheduled(job, now)) return out("Agendada", `O agente começa em ${when(job.not_before)}.${retrying}`, "info", ["cancel"]);
      return out("Na fila", `${job.wait_reason || "O agente começa em até 1 minuto."}${retrying}`, "info");
    case "running": return out("Agente trabalhando", `Em execução ${elapsed(job.started_at, now)}`.trim() + `.${retrying}`, "info");
    case "done": {
      const rep = job.report ? ["report"] : [];
      if (job.report && (job.report.attention || !job.report.structured)) return out("Concluída, mas com pendências", "O agente terminou, mas deixou algo por fazer ou sem relatório claro. Leia o relatório.", "warn", [...rep, ...(hasDoc ? ["refresh"] : [])], true);
      return out("Tarefa concluída", "O agente terminou sem erro.", "ok", [...rep, ...(hasDoc ? ["refresh"] : [])], true);
    }
    case "failed": return out("A execução falhou", lastError(job.error) || "Sem detalhe do erro.", "fail", ["failure", ...(job.report && job.report.structured ? ["report"] : []), "retry"], true);
    case "rejected": if (job.not_before) return out("Agendamento cancelado", "A tarefa continua aberta.", "warn", [], true);
      return out("Execução recusada", "A tarefa continua aberta.", "warn", [], true);
    case "expired": return out("O pedido expirou sem aprovação", "A tarefa continua aberta.", "warn", ["retry"], true);
    default: return out(`Estado: ${job.state}`, "", "info");
  }
}
