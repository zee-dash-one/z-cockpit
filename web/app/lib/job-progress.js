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

const TASK_WORD = { aberta: "aberta", em_andamento: "em andamento", feita: "feita", aguardando: "aguardando", proposta: "proposta", descartada: "descartada" };

function taskBit(taskStatus) {
  const word = TASK_WORD[taskStatus];
  return word ? ` A tarefa está ${word}.` : "";
}

function needsNextSteps(job, taskStatus) {
  if (job.report && (job.report.attention || !job.report.structured)) return true;
  return !!taskStatus && taskStatus !== "feita";
}

/** { title, text, tone, final, actions: approve|cancel|failure|retry|refresh } */
export function progress({ job = null, sending = false, sendError = null, offline = false, hasDoc = false, now = Date.now(), taskStatus = null }) {
  const out = (title, text, tone, actions = [], final = false) => ({ title, text, tone, actions, final });
  if (sendError) return out("O pedido não foi enviado", sendError, "fail", [], true);
  if (sending) return out("Enviando tarefa…", "O pedido está saindo. O card acompanha assim que a execução nascer.", "info");
  if (!job) return out("Consultando a tarefa…", offline ? "Sem resposta do cockpit, tentando de novo." : "Lendo o estado da execução.", "info");
  const retrying = offline && !FINAL.has(job.state) ? " (sem resposta do cockpit, tentando de novo)" : "";
  const action = !!job.kind && job.kind !== "run_agent";
  switch (job.state) {
    case "requested":
      if (action) return out("Aguardando aprovação", `A ação ainda não começou. Aprove para executar no servidor.${retrying}`, "warn", ["approve"]);
      return out("Aguardando aprovação", `A execução ainda não começou. Aprove para o agente iniciar.${retrying}`, "warn", ["approve"]);
    case "approved": if (isScheduled(job, now)) return out("Agendada", `${action ? "A ação" : "O agente"} começa em ${when(job.not_before)}. Cancele se não quiser essa hora.${retrying}`, "info", ["cancel"]);
      return out("Na fila", `${job.wait_reason || (action ? "A ação foi aprovada. O runner começa em até 1 minuto." : "A execução foi aprovada. O agente começa em até 1 minuto.")}${retrying}`, "info");
    case "running": {
      const ago = elapsed(job.started_at, now);
      if (action) return out("Em execução", `A ação está rodando${ago ? ` ${ago}` : ""}. Recolher a pilha não interrompe o acompanhamento.${retrying}`, "info");
      return out("Em execução", `O agente está trabalhando${ago ? ` ${ago}` : ""}. Recolher a pilha não interrompe o acompanhamento.${retrying}`, "info");
    }
    case "done": {
      const rep = job.report ? ["report"] : [];
      const actions = [...rep, ...(hasDoc ? ["refresh"] : [])];
      if (action) return out("Ação concluída", `A ação terminou com sucesso.${job.report ? " Leia o relatório para o detalhe." : ""}`, "ok", actions, true);
      if (needsNextSteps(job, taskStatus)) {
        return out("Execução encerrada", `A execução terminou. Ainda há próximos passos: leia o relatório.${taskBit(taskStatus)}`, "warn", actions, true);
      }
      return out("Tarefa concluída", `A execução terminou e a tarefa está feita. Leia o relatório para o detalhe.${taskBit(taskStatus)}`, "ok", actions, true);
    }
    case "failed": {
      const err = lastError(job.error) || "Sem detalhe do erro.";
      const stop = /[.!?]$/.test(err) ? err : `${err}.`;
      if (action) return out("A ação falhou", `${stop}${retrying}`, "fail", [...(job.report && job.report.structured ? ["report"] : [])], true);
      return out("A execução falhou", `${stop} Verifique a entrega anterior e retome se o trabalho válido puder continuar.`, "fail", ["failure", ...(job.report && job.report.structured ? ["report"] : []), "retry"], true);
    }
    case "rejected":
      if (action) return out("Ação recusada", "A ação foi recusada. Nada foi executado.", "warn", [], true);
      if (job.not_before) return out("Agendamento cancelado", "A tarefa continua aberta. Nada foi executado.", "warn", [], true);
      return out("Execução recusada", "A tarefa continua aberta. Nada foi executado.", "warn", [], true);
    case "expired": if (action) return out("A ação expirou sem aprovação", "A ação expirou sem aprovação. Peça de novo se ainda fizer sentido.", "warn", [], true);
      return out("O pedido expirou sem aprovação", "A tarefa continua aberta. Verifique a entrega e retome se ainda fizer sentido.", "warn", ["retry"], true);
    default: return out(`Estado: ${job.state}`, "", "info");
  }
}
