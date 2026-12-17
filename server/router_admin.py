"""Loopback-only adapter and credential-free projections for the 9Router dashboard."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException as TransportError
from http.cookies import SimpleCookie
import json
import re
from time import time
from urllib.parse import urlsplit

from fastapi import HTTPException

RADAR = "https://huggin-radar.pages.dev/"
SOURCES = {
    "openrouter": "OpenRouter",
    "groq": "Groq",
    "gemini": "Gemini",
    "cloudflare-ai": "Cloudflare",
    "glm": "Z.ai",
}
TYPES = {
    **SOURCES,
    "nvidia": "NVIDIA",
    "mistral": "Mistral",
    "deepseek": "DeepSeek",
    "cohere": "Cohere",
    "huggingface": "Hugging Face",
}
DAY = 86400


class RouterClient:
    def __init__(self, url):
        base = urlsplit(url)
        if (
            base.scheme != "http"
            or base.hostname not in ("127.0.0.1", "::1")
            or base.username
            or base.path.strip("/")
        ):
            raise ValueError("9Router exige loopback.")
        self.host, self.port = base.hostname, base.port
        self.cookie = ""

    def call(self, path, method="GET", body=None):
        login = path == "auth/login"
        if not login and not self.cookie:
            raise HTTPException(409, "Conecte o 9Router.")
        client = HTTPConnection(
            self.host, self.port, timeout=40 if path == "models/test" else 8
        )
        try:
            headers = {"Content-Type": "application/json"}
            if not login:
                headers["Cookie"] = self.cookie
            client.request(
                method,
                "/api/" + path,
                json.dumps(body) if body is not None else None,
                headers,
            )
            res = client.getresponse()
            if res.status in (401, 403):
                self.cookie = ""
                raise HTTPException(409, "Acesso recusado. Reconecte o 9Router.")
            if not 200 <= res.status < 300:
                raise HTTPException(
                    502, f"9Router recusou a operação (HTTP {res.status})."
                )
            data = json.loads(res.read(8_000_000))
            if not isinstance(data, dict):
                raise ValueError()
            if login:
                cookies = SimpleCookie()
                for k, v in res.getheaders():
                    if k.lower() == "set-cookie":
                        cookies.load(v)
                if (
                    not cookies
                    or not data.get("success")
                    or data.get("mustChangePassword")
                ):
                    raise HTTPException(409, "Conclua o acesso no painel do 9Router.")
                self.cookie = "; ".join(
                    f"{k}={v.coded_value}" for k, v in cookies.items()
                )
            return data
        except (OSError, TransportError, ValueError):
            raise HTTPException(502, "Sem resposta válida do 9Router.") from None
        finally:
            client.close()


def catalog_snapshot():
    client = HTTPSConnection(urlsplit(RADAR).hostname, timeout=6)
    try:
        client.request("GET", "/api/v1/catalogo.json")
        res = client.getresponse()
        if res.status != 200:
            return {}
        data = json.loads(res.read(6_000_000))
        if not 0 <= time() - datetime.fromisoformat(data["at"]).timestamp() <= 2 * DAY:
            return {}
        if not isinstance(data["benchmark"]["scores"], dict):
            return {}
        data["offers"] = [
            o
            for o in data["offers"]
            if not o.get("missing")
            and o.get("task") == "Texto"
            and fresh(data["sources"][o["provider"]])
        ]
        return data
    except (OSError, TransportError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    finally:
        client.close()


def fresh(source):
    return (
        not source.get("stale")
        and not source.get("expired")
        and 0 <= time() - datetime.fromisoformat(source["at"]).timestamp() <= 2 * DAY
    )


def revision(item):
    return sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()


def classify(result):
    if result.get("ok") is True:
        return "ok"
    code = result.get("status")
    if code in (402, 429):
        return "quota"
    if code in (401, 403):
        return "auth"
    if code in (400, 404, 410) and re.search(
        r"model[_ ]not[_ ]found|model (?:is )?(?:retired|decommissioned|no longer available)",
        str(result.get("error", "")),
        re.I,
    ):
        return "missing"
    return "unknown"


def failure(history, now):
    if len(history) < 2:
        return False
    (a, x), (b, y) = history[:2]
    return x == y == "missing" and 0 <= now - a < DAY and a // DAY - b // DAY == 1


def inventory(accounts, raw_models, catalog, approved, history, now):
    counts = Counter(a["provider"] for a in accounts if a.get("isActive", True))
    providers = []
    for a in accounts:
        p = a["provider"]
        enabled = bool(a.get("isActive", True))
        can = (
            enabled
            and counts[p] == 1
            and p in SOURCES
            and a.get("authType") == "apikey"
        )
        providers.append(
            dict(
                id=a["id"],
                name=a.get("name") or p,
                provider=p,
                enabled=enabled,
                has_token=a.get("authType") == "apikey",
                can_check=can,
                checks=can and approved.get(a["id"]) == a.get("updatedAt", ""),
            )
        )
    offers = {
        (o["provider"], o["model"]): o
        for o in catalog.get("offers", [])
        if not o.get("missing") and o.get("task") == "Texto"
    }
    aliases = {
        m["routedModel"].split("/", 1)[0]: m["provider"]
        for m in raw_models
        if m["provider"] in TYPES
    }
    expanded = list(raw_models)
    known = {m["routedModel"] for m in raw_models}
    # 9Router lists only static/custom routes here. Dynamic free IDs can be
    # addressed directly by the provider prefix, but have no proven limits.
    for provider, label in SOURCES.items():
        if not counts[provider]:
            continue
        alias = next((a for a, p in aliases.items() if p == provider), None)
        if not alias:
            continue
        for (source, raw), offer in offers.items():
            if (
                source != label
                or not re.fullmatch(r"[a-zA-Z0-9_.:@/+~-]+", raw)
                or any(part in ("", ".", "..") for part in raw.split("/"))
            ):
                continue
            mid = alias + "/" + raw
            if mid in known:
                continue
            if provider == "openrouter" and not re.fullmatch(
                r"[\w.-]+/[\w.-]+:free", raw
            ):
                continue
            if provider == "glm" and not re.fullmatch(r"glm-[a-z0-9.-]+flash", raw):
                continue
            expanded.append(dict(routedModel=mid, provider=provider, dynamic=True))
    models = {}
    for m in expanded:
        mid = m["routedModel"]
        prefix, _, raw = mid.partition("/")
        p = aliases.get(m["provider"], m["provider"])
        account = next(
            (a for a in providers if a["provider"] == p and a["checks"]), None
        )
        offer = offers.get((SOURCES.get(p), raw))
        valid = bool(
            offer
            and account
            and (p != "openrouter" or re.fullmatch(r"[\w.-]+/[\w.-]+:free", raw))
        )
        observations = history.get((account["id"], mid), []) if valid else []
        last, status = observations[0] if observations else (None, None)
        models[mid] = dict(
            id=mid,
            name=m.get("name") or raw,
            provider=p,
            active=counts[p] > 0,
            dynamic=bool(m.get("dynamic")),
            eligible=valid,
            account=account["id"] if account else None,
            slug=offer["slug"] if offer else None,
            caps=m.get("caps") or {},
            checked=status == "ok" and 0 <= now - last < DAY,
            failed=failure(observations, now),
            last_test=datetime.fromtimestamp(last, timezone.utc).isoformat()
            if last
            else None,
            status=status,
        )
    return providers, sorted(
        (m for m in models.values() if m["active"]),
        key=lambda m: (not m["eligible"], not m["slug"], m["id"]),
    )


def radar_alerts(path=None):
    """Only project allowlisted states from the local collector."""
    from pathlib import Path

    path = path or Path("/opt/data/huggin-radar/health.json")
    try:
        with path.open("rb") as stream:
            report = json.loads(stream.read(4096))
        if (
            not 0
            <= time() - datetime.fromisoformat(report["at"]).timestamp()
            <= 36 * 3600
        ):
            raise ValueError()
        labels = {
            "attention": "Último teste ou configuração exige revisão.",
            "quota": "Cota atingida.",
            "stale": "Fonte desatualizada.",
            "untested": "Sem teste confirmado.",
        }
        states = report["providers"]
        return [
            dict(id="radar-" + p, level="warn", title="Radar · " + p, message=labels[v])
            for p, v in states.items()
            if p in SOURCES.values() and v in labels
        ]
    except FileNotFoundError:
        return []
    except (OSError, KeyError, AttributeError, ValueError, TypeError):
        return [
            dict(
                id="stale",
                level="warn",
                title="Huggin Radar",
                message="Resumo local ausente, inválido ou atrasado.",
            )
        ]
