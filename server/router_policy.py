"""Decide whether persistent 9Router failures have a verified replacement."""

from urllib.parse import urlsplit

from server.router_admin import RADAR, SOURCES

FAILURE_DAYS = 2
MAX_SCORE_GAP = 10
CHECKED_HOURS = 24

TASKS = {
    "coding": "programação",
    "reasoning": "raciocínio",
    "text": "texto",
    "roleplay": "roleplay",
}
BOOLEAN_CAPS = ("vision", "search", "reasoning")
LIMIT_CAPS = ("contextWindow", "maxOutput")


def _scores(catalog, task):
    """A model family keeps its original rank across provider offers."""
    benchmark = catalog.get("benchmark") or {}
    scored = {}
    for slug, result in (benchmark.get("scores") or {}).items():
        score = result.get(task) if isinstance(result, dict) else None
        if type(score) in (int, float) and 0 <= score <= 100:
            scored[slug] = score
    ordered = sorted(scored, key=lambda slug: (-scored[slug], slug))
    ranks = {slug: rank for rank, slug in enumerate(ordered, start=1)}
    return scored, ranks


def _offers(catalog):
    sources = catalog.get("sources") or {}
    matches = (catalog.get("benchmark") or {}).get("matches")
    offers = {}
    for offer in catalog.get("offers") or ():
        label, model, slug = (offer.get(key) for key in ("provider", "model", "slug"))
        source = sources.get(label) or {}
        if (offer.get("task") == "Texto" and not offer.get("missing")
                and not source.get("stale") and not source.get("expired")
                and isinstance(model, str) and isinstance(slug, str)
                and (matches is None or matches.get(slug, {}).get(label) == model)):
            offers[label, model] = offer
    return offers


def _offer(model, offers):
    raw = model["id"].partition("/")[2]
    offer = offers.get((SOURCES.get(model.get("provider")), raw))
    if offer and model.get("slug") in (None, offer["slug"]):
        return offer
    return {}


def _url(offer):
    value = offer.get("url")
    return value if isinstance(value, str) and value.startswith(RADAR) and urlsplit(value).path.startswith("/modelos/") else None


def _keeps_capabilities(old, new):
    old_caps = old.get("caps") or {}
    new_caps = new.get("caps") or {}
    if not isinstance(old_caps, dict) or not isinstance(new_caps, dict):
        return False
    for key in BOOLEAN_CAPS:
        before, after = old_caps.get(key), new_caps.get(key)
        if type(before) is not bool or type(after) is not bool or (before and not after):
            return False
    for key in LIMIT_CAPS:
        before, after = old_caps.get(key), new_caps.get(key)
        if type(before) is not int or type(after) is not int or not 0 < before <= after:
            return False
    return True


def _similar(old, new, scores, offers):
    old_score = scores.get(_offer(old, offers).get("slug"))
    new_score = scores.get(_offer(new, offers).get("slug"))
    return (old_score is not None and new_score is not None
            and abs(old_score - new_score) <= MAX_SCORE_GAP and _keeps_capabilities(old, new))


def _replacement(failed, candidates, scores, offers):
    for old in failed:
        if old.get("eligible") is not True or old.get("active") is not True or old.get("checked") is True:
            continue
        for candidate, _ in candidates:
            if (candidate.get("eligible") is True and candidate.get("checked") is True
                    and candidate.get("failed") is not True and _similar(old, candidate, scores, offers)):
                return old["id"], candidate["id"]
    return None


def evaluate(combos, models, catalog):
    """Return manual suggestions, at most one automatic change per combo, and alerts."""
    suggestions, changes, alerts = [], [], []
    by_id = {model["id"]: model for model in models}
    offers = _offers(catalog or {})
    active = [(model, _offer(model, offers)) for model in models if model.get("active") is True]
    if not catalog:
        alerts.append({"id": "radar-unavailable", "level": "warn", "title": "Huggin Radar indisponível",
                       "message": "Não há catálogo recente para avaliar substituições."})
    for combo in combos:
        combo_id, task = combo["id"], combo.get("task")
        ids = combo.get("models") or []
        failed = [by_id[mid] for mid in ids if mid in by_id and by_id[mid].get("failed") is True]
        scores, ranks = _scores(catalog or {}, task) if task in TASKS else ({}, {})
        candidates = sorted(((m, o) for m, o in active if m["id"] not in ids and o.get("slug") in ranks),
                            key=lambda pair: (ranks[pair[1]["slug"]], pair[0]["id"]))
        replacement = _replacement(failed, candidates, scores, offers) if combo.get("auto") is True else None
        if replacement:
            old, new = replacement
            changes.append({"combo_id": combo_id, "replace": old, "model": new})
        if failed:
            name = combo.get("name") or combo_id
            message = f"{name} tem {len(failed)} modelo(s) com falha persistente."
            if replacement:
                message += " Há um substituto semelhante com teste recente aprovado."
            elif combo.get("auto") is True:
                message += " Nenhum substituto atende aos critérios de troca automática."
            alerts.append({"id": f"persistent-{combo_id}", "level": "warn", "title": "Falha persistente", "message": message})
        for candidate, offer in candidates:
            slug = offer["slug"]
            score = f"{scores[slug]:g}".replace(".", ",")
            row = {"combo_id": combo_id, "task": task, "provider": candidate.get("provider"),
                   "model": candidate["id"], "rank": ranks[slug], "score": scores[slug],
                   "reason": f"{score} pontos em {TASKS[task]} no LiveBench."}
            comparable = next((old["id"] for old in failed if _similar(old, candidate, scores, offers)), None)
            if comparable:
                row["replace"] = comparable
            source = _url(offer)
            if source:
                row["source_url"] = source
            suggestions.append(row)
    return suggestions, changes, alerts


def top_by_provider(models, catalog, limit=3):
    """Return up to `limit` highest-ranked active models per (task, provider) in rank order."""
    if not catalog:
        return []
    offers = _offers(catalog)
    active = [(model, _offer(model, offers)) for model in models if model.get("active") is True]
    rows = []
    for task, task_label in TASKS.items():
        scores, ranks = _scores(catalog, task)
        if not ranks:
            continue
        by_provider = {}
        for model, offer in active:
            slug = offer.get("slug")
            if slug not in ranks:
                continue
            prov = model.get("provider") or model["id"].partition("/")[0]
            by_provider.setdefault(prov, []).append((ranks[slug], model["id"], scores[slug], model, offer))
        for prov in sorted(by_provider):
            ordered = sorted(by_provider[prov], key=lambda item: (item[0], item[1]))[:limit]
            for pos, (global_rank, model_id, score, model, offer) in enumerate(ordered, start=1):
                entry = {
                    "task": task,
                    "task_label": task_label,
                    "provider": prov,
                    "provider_rank": pos,
                    "rank": global_rank,
                    "score": score,
                    "model": model_id,
                    "name": model.get("name") or model_id,
                    "checked": bool(model.get("checked")),
                    "status": model.get("status"),
                }
                source = _url(offer)
                if source:
                    entry["source_url"] = source
                rows.append(entry)
    return rows
