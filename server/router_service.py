"""Orchestrate 9Router inventory, daily probes and revision-checked changes."""

from collections import defaultdict
from contextlib import closing
import os
import re
import threading
import time

from fastapi import HTTPException
from server import config, db, router_policy as policy
from server.router_admin import (
    DAY,
    RADAR,
    TYPES,
    RouterClient,
    catalog_snapshot,
    radar_alerts,
    classify,
    inventory,
    revision,
)

MAX_PROBES_PER_PROVIDER = 3


def ensure(condition, detail="Dados inválidos.", status=422):
    if not condition:
        raise HTTPException(status, detail)


def field(body, key, pattern=r"[^\x00-\x1f]{1,160}"):
    value = body.get(key)
    ensure(isinstance(value, str) and re.fullmatch(pattern, value) and value.strip())
    return value


def event(conn, message):
    conn.execute(
        "INSERT INTO router_events(at,message) VALUES(?,?)", (int(time.time()), message)
    )
    conn.commit()


class Management:
    def __init__(self, client):
        self.client = client
        self.lock = threading.RLock()
        self.error = ""
        self.stop = threading.Event()

    def snapshot(self, c, catalog):
        accounts = self.client.call("providers")["connections"]
        raw = self.client.call("models")["models"]
        approvals = dict(c.execute("SELECT account,stamp FROM router_checks"))
        history = defaultdict(list)
        for row in c.execute(
            "SELECT * FROM router_probes WHERE at>? ORDER BY at DESC",
            (time.time() - 3 * DAY,),
        ):
            history[row["account"], row["model"]].append((row["at"], row["status"]))
        providers, models = inventory(
            accounts, raw, catalog, approvals, history, time.time()
        )
        prefs = {r["combo"]: r for r in c.execute("SELECT * FROM router_policy")}
        combos = []
        alerts = radar_alerts()
        for item in self.client.call("combos")["combos"]:
            if item.get("kind") not in (None, "llm", "chat") or not all(
                isinstance(m, str) for m in item["models"]
            ):
                continue
            pref = prefs.get(item["id"])
            rev = revision(item)
            auto = bool(pref and pref["auto"] and pref["revision"] == rev)
            if pref and pref["auto"] and not auto:
                alerts.append(
                    dict(
                        id=item["id"],
                        level="warning",
                        title="Automação pausada",
                        message=f"Revise {item['name']} após edição externa.",
                    )
                )
            combos.append(
                dict(
                    id=item["id"],
                    name=item["name"],
                    models=item["models"],
                    task=pref["task"] if pref else "coding",
                    auto=auto,
                    revision=rev,
                )
            )
        suggestions, changes, warnings = (
            policy.evaluate(combos, models, catalog) if catalog else ([], [], [])
        )
        if not catalog or self.error:
            alerts.append(
                dict(
                    id="sync",
                    level="warning",
                    title="Monitoramento pausado",
                    message=self.error or "Catálogo ausente ou com mais de 48 horas.",
                )
            )
        for m in models:
            if m["status"] and m["status"] != "ok":
                alerts.append(
                    dict(
                        id=m["id"],
                        level="warning",
                        title="Verifique a rota",
                        message=m["id"]
                        + " · "
                        + {
                            "quota": "cota",
                            "auth": "autenticação",
                            "missing": "modelo ausente",
                        }.get(m["status"], "teste inconclusivo"),
                    )
                )
        for row in c.execute("SELECT * FROM router_events ORDER BY id DESC LIMIT 10"):
            alerts.append(
                dict(
                    id=str(row["id"]),
                    level="info",
                    title="Histórico",
                    message=row["message"],
                )
            )
        return dict(
            connected=True,
            radar_url=RADAR,
            combos=combos,
            providers=providers,
            models=models,
            suggestions=suggestions,
            top_by_provider=policy.top_by_provider(models, catalog) if catalog else [],
            alerts=alerts + warnings,
            provider_types=[dict(id=k, name=v) for k, v in TYPES.items()],
            policy=dict(
                failure_days=policy.FAILURE_DAYS,
                max_score_gap=policy.MAX_SCORE_GAP,
                checked_hours=policy.CHECKED_HOURS,
            ),
        ), changes

    def save_combo(self, c, body, identifier=None, automatic=False):
        task = body.get("task")
        models = body.get("models")
        ensure(task in policy.TASKS and type(body.get("auto")) is bool)
        ensure(
            isinstance(models, list)
            and 0 < len(models) <= 100
            and all(
                isinstance(m, str) and re.fullmatch(r"[\w@.:/+~-]{1,220}", m)
                for m in models
            )
            and len(set(models)) == len(models)
        )
        payload = dict(
            name=field(body, "name", r"[A-Za-z0-9_.-]{1,120}"), models=models
        )
        if identifier:
            path = "combos/" + identifier
            current = self.client.call(path)
            ensure(
                revision(current) == body.get("revision"),
                "Combo alterado. Recarregue antes de salvar.",
                409,
            )
            saved = self.client.call(path, "PUT", payload)
        else:
            saved = self.client.call("combos", "POST", payload)
        ensure(
            saved.get("models") == models and saved.get("name") == payload["name"],
            "Confira o combo no 9Router.",
            502,
        )
        c.execute(
            "REPLACE INTO router_policy VALUES(?,?,?,?)",
            (saved["id"], revision(saved), task, int(body["auto"])),
        )
        if automatic:
            event(
                c,
                f"{saved['name']} · {automatic['replace']} → {automatic['model']} após duas falhas confirmadas.",
            )
        c.commit()

    def provider(self, c, identifier, operation, body):
        accounts = self.client.call("providers")["connections"]
        account = next((a for a in accounts if a["id"] == identifier), None)
        ensure(
            account and account.get("authType") == "apikey", "Conta incompatível.", 409
        )
        if operation == "checks":
            enabled = body.get("enabled")
            ensure(type(enabled) is bool)
            if enabled:
                providers, _ = inventory(accounts, [], {}, {}, {}, time.time())
                ensure(
                    any(a["id"] == identifier and a["can_check"] for a in providers),
                    "Exige uma única conta ativa e plano compatível.",
                    409,
                )
                c.execute(
                    "REPLACE INTO router_checks VALUES(?,?)",
                    (identifier, account.get("updatedAt", "")),
                )
                c.commit()
                return
        else:
            token = field(body, "token", r"\S{1,8192}")
        c.execute("DELETE FROM router_checks WHERE account=?", (identifier,))
        c.execute("DELETE FROM router_probes WHERE account=?", (identifier,))
        c.commit()
        if operation == "token":
            self.client.call("providers/" + identifier, "PUT", dict(apiKey=token))

    def add(self, kind, body):
        p = field(body, "provider", r"[\w.-]+")
        name = field(body, "name")
        if kind == "providers":
            ensure(p in TYPES)
            payload = dict(
                provider=p, name=name, apiKey=field(body, "token", r"\S{1,8192}")
            )
            if p == "cloudflare-ai":
                payload["providerSpecificData"] = dict(
                    accountId=field(body, "account_id", r"[a-fA-F0-9]{32}")
                )
            self.client.call("providers", "POST", payload)
        else:
            ensure(
                any(
                    a["provider"] == p
                    for a in self.client.call("providers")["connections"]
                )
            )
            alias = next(
                (
                    m["routedModel"].split("/", 1)[0]
                    for m in self.client.call("models")["models"]
                    if m["provider"] == p
                ),
                p,
            )
            raw = field(body, "model", r"[\w@.:/+~-]{1,200}")
            ensure(not any(x in ("", ".", "..") for x in raw.split("/")))
            result = self.client.call(
                "models/custom",
                "POST",
                dict(providerAlias=alias, id=raw, name=name, type="llm"),
            )
            ensure(
                result.get("success") and result.get("added") is not False,
                "Modelo já existe ou foi recusado.",
                409,
            )

    def probe(self, c, m):
        ensure(
            m and m["eligible"],
            "Exige oferta gratuita atual e conta com testes habilitados (teto zero).",
            409,
        )
        provider = m.get("provider")
        ensure(provider in TYPES, "Provedor incompatível.", 409)
        accounts = [
            a["id"]
            for a in self.client.call("providers")["connections"]
            if a.get("provider") == provider and isinstance(a.get("id"), str)
        ]
        ensure(m.get("account") in accounts, "Conta incompatível.", 409)
        now = int(time.time())
        key = (m["account"], m["id"], now // DAY)
        placeholders = ",".join("?" for _ in accounts)
        c.execute("BEGIN IMMEDIATE")
        try:
            today = c.execute(
                f"SELECT model,status FROM router_probes WHERE account IN ({placeholders}) AND day=?",
                (*accounts, key[2]),
            ).fetchall()
            ensure(
                len(today) < MAX_PROBES_PER_PROVIDER
                and all(
                    r["model"] != key[1]
                    and r["status"] not in ("quota", "auth", "pending")
                    for r in today
                ),
                "Limite diário ou conta pausada. Confira os testes.",
                409,
            )
            c.execute(
                "INSERT INTO router_probes VALUES(?,?,?,?,'pending')", (*key, now)
            )
            c.commit()
        except Exception:
            c.rollback()
            raise
        status = "unknown"
        try:
            result = self.client.call(
                "models/test", "POST", dict(model=m["id"], kind="llm")
            )
            status = classify(result)
        finally:
            c.execute(
                "UPDATE router_probes SET status=? WHERE account=? AND model=? AND day=?",
                (status, *key),
            )
            c.commit()
        ok = status == "ok"
        return dict(
            ok=ok,
            checked=ok,
            latency_ms=result.get("latencyMs"),
            detail={
                "ok": "Resposta recebida",
                "quota": "Cota atingida",
                "auth": "Revise o token",
                "missing": "Modelo indisponível",
                "unknown": "Teste inconclusivo",
            }[status],
        )

    def tick(self, c):
        catalog = catalog_snapshot()
        if not catalog:
            return
        view, _ = self.snapshot(c, catalog)
        in_use = {m for combo in view["combos"] for m in combo["models"]}
        prior = dict(
            c.execute("SELECT model,MAX(at) FROM router_probes GROUP BY model")
        )
        eligible = [m for m in view["models"] if m["eligible"]]
        for m in sorted(
            eligible,
            key=lambda m: (
                m["status"] != "missing",
                m["id"] not in in_use,
                prior.get(m["id"], 0),
            ),
        ):
            if self.stop.is_set() or config.readonly():
                return
            try:
                self.probe(c, m)
            except HTTPException as error:
                if error.status_code != 409:
                    raise
        view, changes = self.snapshot(c, catalog)
        for change in changes:
            if self.stop.is_set() or config.readonly():
                return
            combo = next(x for x in view["combos"] if x["id"] == change["combo_id"])
            if combo["auto"]:
                body = {
                    **combo,
                    "models": [
                        change["model"] if x == change["replace"] else x
                        for x in combo["models"]
                    ],
                }
                self.save_combo(c, body, combo["id"], change)

    def monitor(self):
        while not self.stop.wait(300):
            if not self.client.cookie or config.readonly():
                continue
            try:
                with self.lock, closing(db.connect()) as c:
                    if self.client.cookie:
                        self.tick(c)
                self.error = ""
            except Exception:
                self.error = (
                    "Falha ao consultar ou atualizar o 9Router. Revise a conexão."
                )


manager = Management(
    RouterClient(os.getenv("COCKPIT_9ROUTER_URL", "http://127.0.0.1:20128"))
)
