"""Runner de jobs: processo separado do HTTP. Uso: python -m server.runner --once [--max-jobs N].

- Reivindica um job `approved` de forma atômica (approved -> running): cada job roda uma só vez,
  mesmo com vários runners.
- Executa por lista de argumentos, shell=False, timeout por kind e ambiente mínimo.
- Comandos por kind vêm da configuração do servidor (allowlist), nunca do payload:
  run_agent -> wrapper; restart_service -> systemctl restart <unidade>; deploy/backup -> script fixo.
- Grava done|failed, exit_code, log_path (0600, sem segredo) e um event.
- Concorrência global (plano 09): no máximo N jobs `run_agent` e M scripts (deploy, backup, restart_service)
  `running` ao mesmo tempo (padrão 1 e 2, `routine_settings`), e nunca dois jobs do mesmo agente. O resto continua
  `approved`, esperando a vez.
- Batimento: enquanto o job roda, uma thread com conexão própria grava `jobs.heartbeat_at` a cada minuto
  (o tick usa isso para o timeout sem batimento das rotinas).
- Publicação (plano 09): ao concluir um `deploy` (done, failed ou abandonado), grava uma linha em `deploys` com
  projeto e ambiente do ALVO (forma objeto da allowlist; nunca do payload), o commit que o script imprimiu na linha
  `z-cockpit-deploy-commit: <sha>` (a última vale; formato estrito) e o resultado. Alvo antigo (só o script) não
  grava e deixa um evento dizendo por quê. Nada novo é executado.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
from datetime import timedelta
from typing import Optional

from server import jobs_core as jc
from server import delegations, run_report, scaffold
from server.taskref import job_task_ref
from server.agent_wrapper import CwdError, resolve_cwd, run_agent_job
from server.collectors import iso
from server.collectors._util import redact
from server.collectors import knowledge
from server.config import agent_timeout, job_log_dir, job_timeout, script_timeout, systemctl_path
from server.db import connect, migrate
from server.execproc import ExecResult, ExecTimeout, minimal_env, run_limited

ABANDON_AFTER = timedelta(hours=2)     # `running` além disso: o runner morreu no meio
COMMIT_MARKER = re.compile(rb"^z-cockpit-deploy-commit: ([0-9a-f]{7,40})[ \t]*\r?$", re.M)
ERROR_MAX = 500
HEARTBEAT_EVERY_S = 60.0


def _allowed_kinds(conn: sqlite3.Connection, kinds: Optional[list[str]]) -> list[str]:
    """Tipos que ainda têm vaga na concorrência global (lido dentro da transação do claim)."""
    from server.routines import concurrency_limits

    max_agent, max_script = concurrency_limits(conn)
    running = {r["kind"]: r["n"] for r in conn.execute(
        "SELECT kind, COUNT(*) AS n FROM jobs WHERE state = 'running' GROUP BY kind")}
    agents = running.get("run_agent", 0)
    scripts = sum(n for k, n in running.items() if k != "run_agent")
    out = []
    for k in (kinds or list(jc.RUNNER_KINDS)):
        if (k == "run_agent" and agents < max_agent) or (k != "run_agent" and scripts < max_script):
            out.append(k)
    return out


def wait_reason(conn: sqlite3.Connection, row: sqlite3.Row) -> Optional[str]:
    """Por que um job de agente aprovado ou pedido ainda não está rodando. Segue a mesma regra do `claim`, na mesma ordem.

    None só para job fora desses estados; sempre há um motivo por escrito (inclusive "nada a segura, entra no próximo disparo").
    """
    if row["kind"] != "run_agent":
        return None
    if row["state"] == "requested":
        return "Aguardando a sua aprovação."
    if row["state"] != "approved":
        return None
    from server.routines import concurrency_limits

    if row["not_before"] and iso(jc.utcnow()) < row["not_before"]:
        return "Agendada: começa na data marcada."
    payload = json.loads(row["payload_json"]) if row["payload_json"] else {}
    agent = payload.get("agent") if isinstance(payload, dict) else None
    running = conn.execute("SELECT id, project_id, summary, payload_json FROM jobs WHERE state = 'running' AND kind = 'run_agent' "
                           "ORDER BY id").fetchall()

    def who(j):
        try:
            payload = json.loads(j["payload_json"])
            a = payload.get("agent") or "outro agente"
        except (ValueError, AttributeError):
            payload, a = {}, "outro agente"
        return a, (job_task_ref(conn, payload, j["summary"]) or "outra tarefa")

    for j in running:
        a, task = who(j)
        if agent and a == agent:
            return f"O agente {agent} já está na tarefa {task}: um agente faz uma tarefa por vez."
    for j in running:
        if (j["project_id"] or -1) == (row["project_id"] or -1):
            a, task = who(j)
            slug = (conn.execute("SELECT slug FROM projects WHERE id = ?", (row["project_id"],)).fetchone() or [None])[0] \
                if row["project_id"] is not None else None
            place = f"no projeto {slug}" if slug else "nas tarefas de servidor" if row["project_id"] is None else "neste projeto"
            return f"O {a} já está trabalhando {place} (tarefa {task}): uma tarefa por vez por projeto."
    max_agent, _ = concurrency_limits(conn)
    if len(running) >= max_agent:
        return f"Sem vaga: {len(running)} de {max_agent} agentes em execução (limite configurado)."
    return "Nada a segura: o runner a pega no próximo disparo (até 1 minuto)."


def claim(conn: sqlite3.Connection, kinds: Optional[list[str]] = None) -> Optional[sqlite3.Row]:
    """Reivindicação atômica: o primeiro runner a trocar approved -> running leva o job.

    kinds limita os tipos que este runner pega (ex.: o runner de agentes só pega run_agent). `docs_write` nunca é
    pego aqui (só pelo executor próprio, server.docs_writer), mesmo sem kinds.
    """
    if kinds is not None and any(k in jc.KNOWLEDGE_ONLY_KINDS for k in kinds):
        raise ValueError("docs_write só é executado por server.docs_writer")
    conn.execute("BEGIN IMMEDIATE")
    try:
        allowed = _allowed_kinds(conn, kinds)
        if not allowed:
            conn.rollback()
            return None
        # Só duas coisas seguram um job de agente, além do limite global: o mesmo agente já está com outra tarefa, ou o mesmo
        # projeto já tem um agente trabalhando (tarefa de servidor, sem projeto, conta como um "projeto" só). Agentes
        # diferentes em projetos diferentes rodam juntos, até `max_agent_jobs`.
        agent_of = "CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.agent') END"
        sql = ("SELECT id FROM jobs WHERE state = 'approved' AND kind IN (" + ",".join("?" * len(allowed)) + ") "
               "AND NOT (kind = 'script' AND coalesce(template_id, '') = 'browser-access') "
               f"AND NOT (kind = 'run_agent' AND COALESCE({agent_of}, '') IN "
               f"(SELECT COALESCE({agent_of}, '') FROM jobs WHERE state = 'running' AND kind = 'run_agent'))"
               " AND NOT (kind = 'run_agent' AND COALESCE(project_id, -1) IN "
               "(SELECT COALESCE(project_id, -1) FROM jobs WHERE state = 'running' AND kind = 'run_agent'))"
               " AND (not_before IS NULL OR julianday(not_before) <= julianday(?))")
        row = conn.execute(sql + " ORDER BY approved_at, id LIMIT 1", (*allowed, iso(jc.utcnow()))).fetchone()
        if row is None:
            conn.rollback()
            return None
        now = iso(jc.utcnow())
        cur = conn.execute("UPDATE jobs SET state = 'running', started_at = ?, heartbeat_at = ? WHERE id = ? "
                           "AND state = 'approved'", (now, now, row["id"]))
        if cur.rowcount != 1:
            conn.rollback()
            return None
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return conn.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone()


def deploy_commit(output: bytes) -> Optional[str]:
    """Commit da última linha `z-cockpit-deploy-commit: <sha>` (hex minúsculo, 7 a 40). Nada mais é aceito."""
    found = COMMIT_MARKER.findall(output or b"")
    return found[-1].decode("ascii") if found else None


def record_deploy(conn: sqlite3.Connection, row: sqlite3.Row, ok: bool, output: bytes = b"") -> bool:
    """Grava a publicação em `deploys` (dentro da transação de quem chama). Projeto e ambiente vêm do alvo no
    arquivo do servidor. Uma linha por job (índice único). Devolve True se gravou."""
    if row["kind"] != "deploy":
        return False
    try:
        target = json.loads(row["payload_json"]).get("target")
    except (ValueError, TypeError, AttributeError):
        target = None
    meta = jc.deploy_target_meta(target) if isinstance(target, str) else None
    project = conn.execute("SELECT id FROM projects WHERE slug = ?", (meta["project"],)).fetchone() if meta else None
    if project is None:
        why = "alvo sem projeto/ambiente na allowlist" if meta is None else "projeto do alvo não existe"
        jc.add_event(conn, row["project_id"], f"job #{row['id']} deploy não registrado em deploys ({why})", "warning")
        return False
    sha = deploy_commit(output)
    n = conn.execute("INSERT OR IGNORE INTO deploys (project_id, ts, ref, source, ok, note, env, commit_sha, job_id) "
                     "VALUES (?, ?, ?, 'job', ?, ?, ?, ?, ?)",
                     (project["id"], iso(jc.utcnow()), sha[:12] if sha else None, int(ok), f"job #{row['id']}",
                      meta["env"], sha, row["id"])).rowcount
    return n == 1


def reap_abandoned(conn: sqlite3.Connection) -> int:
    cutoff = iso(jc.utcnow() - ABANDON_AFTER)
    rows = conn.execute("SELECT * FROM jobs WHERE state = 'running' AND julianday(started_at) <= julianday(?)",
                        (cutoff,)).fetchall()
    n = 0
    for r in rows:
        cur = conn.execute(
            "UPDATE jobs SET state = 'failed', ended_at = ?, error = 'runner interrompido durante a execução' "
            "WHERE id = ? AND state = 'running'", (iso(jc.utcnow()), r["id"]))
        if cur.rowcount == 1:
            jc.add_event(conn, r["project_id"], f"job #{r['id']} abandonado (runner interrompido); não será reexecutado",
                         "warning")
            record_deploy(conn, r, ok=False)          # publicação interrompida conta como falha
            _release_task(conn, r)
            n += 1
    if rows:
        conn.commit()
    return n


def _write_log(job_id: int, header: str, body: bytes, dropped: int, footer: str) -> str:
    directory = job_log_dir()
    os.makedirs(directory, mode=0o700, exist_ok=True)
    path = os.path.join(directory, f"{int(job_id)}.log")
    text = redact(body.decode("utf-8", errors="replace"))
    if dropped:
        text += f"\n[... {dropped} bytes descartados ...]"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(header + text + ("\n" if text and not text.endswith("\n") else "") + footer + "\n")
    os.chmod(path, 0o600)
    return path


def _build(kind: str, payload: dict) -> list[str]:
    """argv do kind, resolvido pela allowlist do servidor. Levanta LookupError se o alvo não existe mais."""
    targets = jc.load_targets()
    if kind == "restart_service":
        return [systemctl_path(), "restart", targets[kind][payload["target"]]]
    if kind == "deploy":
        script = targets[kind][payload["target"]]
        commit = payload.get("commit")
        if commit is not None:
            if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{7,40}", commit):
                raise LookupError("commit inválido")
            if not jc.deploy_accepts_revision(payload["target"]):
                raise LookupError("alvo de deploy não aceita revisão")
            return [script, commit]
        return [script]
    if kind in ("backup", "script"):
        return [targets[kind][payload["target"]]]
    raise LookupError("kind sem comando")


def _finish(conn, row, state: str, exit_code: Optional[int], log_path: Optional[str], error: str,
            output: bytes = b"", report: Optional[dict] = None) -> None:
    cur = conn.execute(
        "UPDATE jobs SET state = ?, ended_at = ?, exit_code = ?, log_path = ?, error = ?, report_json = ? "
        "WHERE id = ? AND state = 'running'",
        (state, iso(jc.utcnow()), exit_code, log_path, error[:ERROR_MAX] or None,
         json.dumps(report, ensure_ascii=False) if report else None, row["id"]))
    if cur.rowcount != 1:
        conn.commit()                 # outro processo já fechou o job: não registra de novo
        return
    record_deploy(conn, row, ok=state == "done", output=output)
    undo = {"deploy": "reverter o deploy manualmente (ver o log)", "restart_service": "iniciar a unidade de novo se parou",
            "backup": "nada a desfazer", "script": "ver o log do script", "run_agent": "descartar o artefato do agente",
            "docs_write": "git revert do commit gravado"}.get(row["kind"], "ver o log")
    summary = redact(row["summary"])[:120]
    jc.add_event(conn, row["project_id"],
                 f"job #{row['id']} {row['kind']} {state} exit={exit_code} ({summary}); como voltar: {undo}"
                 + (f"; erro: {error[:160]}" if error else ""),
                 "info" if state == "done" else "warning")
    conn.commit()


def _prepare(conn: sqlite3.Connection, row: sqlite3.Row, slug: str) -> None:
    """Prepara a pasta do projeto (só o que falta) antes da execução; registra no projeto o que criou."""
    if not isinstance(slug, str):
        return                                  # resolve_cwd recusa logo depois
    p = conn.execute("SELECT name FROM projects WHERE slug = ?", (slug,)).fetchone()
    if p is None:
        return                                  # só projeto cadastrado ganha pasta; o resto resolve_cwd recusa
    try:
        made = scaffold.ensure_project(slug, p["name"])
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise CwdError(f"não preparou a pasta ({type(exc).__name__})") from None
    if made:
        jc.add_event(conn, row["project_id"], f"pasta do projeto preparada: {', '.join(made)}")
        conn.commit()


def _task_status(conn: sqlite3.Connection, task_id, from_states: tuple, to: str) -> None:
    """Move a tarefa despachada (o agente não precisa de permissão de escrita para isso)."""
    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return
    now = iso(jc.utcnow())
    if to == "feita" and conn.execute("SELECT 1 FROM tasks WHERE id = ? AND kind = 'recorrente'", (task_id,)).fetchone():
        to = "aberta"                 # recorrente nunca se conclui: fica pronta para a próxima vez
    marks = ", completed_at = ?" if to == "feita" else ""
    args = (to, now, now) if to == "feita" else (to, now)
    q = ",".join("?" * len(from_states))
    cur = conn.execute(f"UPDATE tasks SET status = ?, updated_at = ?{marks} WHERE id = ? AND status IN ({q})",
                       (*args, task_id, *from_states))
    if cur.rowcount:
        conn.execute("INSERT INTO task_events (task_id, task_ref, ts, actor, action, detail_json) "
                     "VALUES (?, ?, ?, 'cockpit', ?, ?)",
                     (task_id, _task_ref(conn, task_id) or f"tarefa #{task_id}", now, "complete" if to == "feita" else "update",
                      json.dumps({"message": f"execução: {to.replace('_', ' ')}", "status": to})))
        jc.sync_parent(conn, task_id)
    conn.commit()
    if to == "feita" and cur.rowcount:
        delegations.on_task_finished(conn, task_id, "feita")


def _release_task(conn: sqlite3.Connection, row: sqlite3.Row) -> None:
    """Run interrompido: a tarefa despachada volta para `aberta`."""
    if row["kind"] != "run_agent":
        return
    try:
        task_id = json.loads(row["payload_json"]).get("task_id")
    except (ValueError, AttributeError):
        return
    _task_status(conn, task_id, ("em_andamento",), "aberta")


def _task_ref(conn: sqlite3.Connection, task_id) -> Optional[str]:
    """Ref da tarefa despachada (`slug#code` ou `servidor#code`), lida na hora; None se não houver."""
    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return None
    t = conn.execute("SELECT t.scope, t.code, p.slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
                     "WHERE t.id = ?", (task_id,)).fetchone()
    if t is None:
        return f"tarefa #{task_id}"
    return f"{t['slug']}#{t['code']}" if t["scope"] == "projeto" else f"servidor#{t['code']}"


def _beat(job_id: int, stop: threading.Event) -> None:
    """Grava o batimento do job em conexão própria até `stop`. Erro de banco só perde aquele batimento."""
    try:
        c = connect()
    except sqlite3.Error:
        return
    try:
        while not stop.wait(HEARTBEAT_EVERY_S):
            try:
                c.execute("UPDATE jobs SET heartbeat_at = ? WHERE id = ? AND state = 'running'",
                          (iso(jc.utcnow()), job_id))
                c.commit()
            except sqlite3.Error:
                if c.in_transaction:
                    c.rollback()
    finally:
        c.close()


def execute(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    stop = threading.Event()
    beater = threading.Thread(target=_beat, args=(row["id"], stop), daemon=True)
    beater.start()
    try:
        return _execute(conn, row)
    finally:
        stop.set()
        beater.join(timeout=5)


def _limit(conn: sqlite3.Connection, row: sqlite3.Row) -> float:
    """Limite em segundos; o script de uma rotina ganha mais tempo a cada nova tentativa do mesmo disparo."""
    if row["kind"] != "script":
        return job_timeout(row["kind"])
    run = conn.execute("SELECT attempt FROM routine_runs WHERE id = ?", (row["routine_run_id"],)).fetchone()
    return script_timeout(run["attempt"] if run else 1)


def _execute(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    kind = row["kind"]
    try:
        payload = json.loads(row["payload_json"])
        if kind not in jc.RUNNER_KINDS or not isinstance(payload, dict):
            raise ValueError("job inválido")
    except ValueError:
        _finish(conn, row, "failed", None, None, "payload ilegível")
        return {"id": row["id"], "state": "failed"}

    header = f"# job {row['id']} kind={kind} target={payload.get('target', payload.get('agent', '-'))}\n"
    cwd_path = None
    result = ExecResult(rc=1, output=b"")
    error = ""
    try:
        if kind == "run_agent":
            # cwd revalidado aqui, na execução: o que valia na criação pode ter mudado (symlink, pasta removida,
            # payload gravado direto no banco). Recusado = job failed sem rodar nada.
            cwd = None
            refused = ""
            if payload.get("cwd_project") is not None:
                try:
                    _prepare(conn, row, payload["cwd_project"])
                    cwd = resolve_cwd(payload["cwd_project"])
                except CwdError as exc:
                    refused = redact(str(exc))
            if refused:
                result.rc, error = 1, f"cwd recusado: {refused}"
            else:
                cwd_path = str(cwd) if cwd else None
                _task_status(conn, payload.get("task_id"), ("aberta",), "em_andamento")
                result, error = run_agent_job(conn, job_id=row["id"], project_id=row["project_id"], payload=payload,
                                              cwd=cwd, task_ref=_task_ref(conn, payload.get("task_id")))
        else:
            try:
                argv = _build(kind, payload)
            except (LookupError, KeyError, TypeError):
                result.rc = 1
                error = "target não está mais na allowlist do servidor"
            else:
                limit = _limit(conn, row)
                try:
                    result = run_limited(argv, timeout=limit, env=minimal_env())
                    if result.rc != 0:
                        error = redact(result.output.decode("utf-8", errors="replace"))[-ERROR_MAX:] \
                            or f"saiu com código {result.rc}"
                except ExecTimeout as exc:
                    result, error = exc.result, f"timeout após {limit:g}s"
                    result.rc = 124
                except FileNotFoundError:
                    result.rc, error = 127, f"executável não encontrado: {argv[0]}"
                except PermissionError:
                    result.rc, error = 126, f"sem permissão para executar: {argv[0]}"
    except Exception as exc:  # noqa: BLE001 - o job termina como failed, nunca derruba o runner
        result.rc, error = 1, f"falha ao executar: {type(exc).__name__}"

    ok = result.rc == 0
    report = None
    if kind == "run_agent":
        report = run_report.extract(result.output.decode("utf-8", errors="replace"))
        if cwd_path:
            report["git"] = run_report.git_facts(cwd_path, row["started_at"] or iso(jc.utcnow()))
            from server import delivery_actions
            report["actions"] = delivery_actions.propose(
                payload.get("cwd_project") or payload.get("project"), report.get("git"),
                jc.load_targets(), cwd=cwd_path)
        if report.get("delegar"):    # o agente pediu continuidade em outro projeto: o servidor cria, com a identidade do job
            delegations.apply_from_report(conn, task_id=payload.get("task_id"), job_id=row["id"],
                                          agent=payload.get("agent", "agente"), report=report)
        report["attention"] = run_report.needs_attention(report)
        if result.rc == 124:   # o limite do nível acabou: o agente foi interrompido antes de escrever o relatório
            report["timed_out"] = True
            report["limit_min"] = round(agent_timeout(payload.get("tier")) / 60, 2)
            report["attention"] = True
    if kind == "run_agent" and ok and not run_report.unfinished(report):
        _task_status(conn, payload.get("task_id"), ("aberta", "em_andamento"), "feita")
    elif kind == "run_agent":   # falhou, ou terminou com pendência: continua aberta para uma nova rodada
        _task_status(conn, payload.get("task_id"), ("em_andamento",), "aberta")   # ninguém está trabalhando nela
    try:
        log_path = _write_log(row["id"], header, result.output, result.dropped,
                              f"# exit={result.rc}" + (f" erro={redact(error)[:200]}" if error else ""))
    except OSError as exc:
        log_path, error = None, (error + f" | log não gravado ({type(exc).__name__})").strip(" |")
    _finish(conn, row, "done" if ok else "failed", result.rc, log_path, error, output=result.output, report=report)
    if kind == "run_agent" and payload.get("cwd_project"):   # o que o agente escreveu nos docs já aparece na busca
        knowledge.refresh_project(conn, row["project_id"], jc.utcnow())
    return {"id": row["id"], "state": "done" if ok else "failed", "exit_code": result.rc}


def run_once(max_jobs: int = 1, kinds: Optional[list[str]] = None) -> list[dict]:
    migrate()
    conn = connect()
    done: list[dict] = []
    try:
        jc.expire_stale(conn)
        reap_abandoned(conn)
        for _ in range(max(1, max_jobs)):
            row = claim(conn, kinds)
            if row is None:
                break
            done.append(execute(conn, row))
    finally:
        conn.close()
    return done


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="server.runner", description="Executa jobs aprovados do z-cockpit")
    ap.add_argument("--once", action="store_true", required=True, help="processa e termina")
    ap.add_argument("--max-jobs", type=int, default=1)
    ap.add_argument("--kinds", default="", help="tipos que este runner pega, separados por vírgula (padrão: todos)")
    args = ap.parse_args(argv)
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    bad = [k for k in kinds if k not in jc.RUNNER_KINDS]
    if bad:
        print(f"kind desconhecido ou fora deste runner: {', '.join(bad)} (docs_write: python -m server.docs_writer)",
              file=sys.stderr)
        return 2
    results = run_once(args.max_jobs, kinds or None)
    print(json.dumps({"ran": results}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
