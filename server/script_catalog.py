"""Read-only inventory of configured targets and documented script calls."""
from pathlib import Path
import json
import re
import subprocess

from server import jobs_core, routines
from zk.core import norm_text

KNOWLEDGE_ID = "cockpit.agendamento.catalogo"
FOLDER = "automacao/pipeline-noticias/esteira"
SCRIPTS = {
    "rotina_semanal.sh": ("Coleta semanal", (), ("rodar_coleta.sh", "podar_brutas.py"), ("Poda após sucesso da coleta",)),
    "rodar_coleta.sh": ("Coleta principal", ("Execução manual",), ("coletor.py", "carregar_portal.py", "triagem_malice.py"), ("Retorna à rotina semanal",)),
    "coletor.py": ("Leitura e filtros dos feeds", (), ("RSS/Atom", "pautas.py", "aderencia.py", "portao.py"), ("carregar_portal.py (CSV consumido pelo orquestrador)",)),
    "carregar_portal.py": ("Importação no painel", (), ("API do Preparo Urbano", "portao.py"), ("triagem_malice.py (IDs entregues ao orquestrador)",)),
    "gancho_busca.py": ("Gancho de busca complementar", ("Botão de busca do portal",), ("busca_setores.py",), ()),
    "busca_setores.py": ("Busca complementar", ("busca_setores.sh",), ("Google Notícias", "coletor.py", "carregar_d1.py"), ("Atualiza o pedido de busca",)),
    "carregar_d1.py": ("Importação no D1", ("Execução manual",), ("Wrangler D1", "portao.py", "triagem_malice.py"), ("Triagem no espelho quando habilitada",)),
    "triagem_malice.py": ("Pré-triagem editorial", ("Execução manual",), ("MALICE via Hermes (LLM)", "estudo_triagem.py", "hermes_triagem.py"), ("Grava notas e motivos no espelho",)),
    "podar_brutas.py": ("Poda e restauração de notícias brutas", ("Execução manual",), ("SQLite do espelho", "Backup local"), ()),
}

# Operational targets take their executable paths from the same allowlist as the runner.
TARGET_METADATA = {
    "coleta-noticias.sh": ("custo-zero", "Inicia a coleta semanal no espelho.", ["rotina_semanal.sh"]),
    "evolucao-esteira.sh": ("custo-zero", "Inicia o ciclo de evolução da esteira.", ["rodar.sh"]),
    "promover-reserva.sh": ("custo-zero", "Inicia a promoção do portal para produção.", ["promover_producao.sh"]),
    "huggin-radar-coleta.sh": ("huggin-radar", "Inicia a atualização do catálogo.", ["collect.sh"]),
    **{f"reset-cotas-{period}.sh": ("z-cockpit", "Aciona o reset de cotas de agentes.", ["agent-cron-reset.sh"])
       for period in ("daily", "weekly", "monthly")},
    "backup-db.sh": ("z-cockpit", "Faz o backup do banco do Cockpit.", []),
}

RELATED_SCRIPTS = {
    "rodar.sh": ("custo-zero", "Executa o ciclo de evolução da esteira.",
                 "automacao/pipeline-noticias/evolucao/rodar.sh"),
    "promover_producao.sh": ("custo-zero", "Executa a promoção do portal.",
                           "produtos/reserva-em-dia/portal/modulos/noticias/app/deploy/promover_producao.sh"),
    "collect.sh": ("huggin-radar", "Executa a coleta do catálogo.", "bin/collect.sh"),
    "agent-cron-reset.sh": (None, "Redefine as cotas dos agentes.", "/opt/data/MALICE/scripts/agent-cron-reset.sh"),
}

LANGUAGES = {".sh": "Shell", ".py": "Python"}
SCRIPT_EXTENSIONS = {".sh", ".py", ".js", ".mjs", ".ts"}
SCRIPT_DIRECTORIES = {"scripts", "bin", "deploy", "automation", "automacao"}
GENERATED_DIRECTORIES = {".venv", "node_modules", "dist", "build", "coverage", "__pycache__", ".docs"}
TRIGGER_FILES = {
    "package.json", "Makefile", "makefile", "GNUmakefile", "Justfile", "Taskfile.yml",
    "crontab", "Procfile", "Jenkinsfile", "pyproject.toml", "tox.ini", "setup.cfg",
    "render.yaml", "compose.yaml", "docker-compose.yml", "Dockerfile", "fly.toml",
    "vercel.json", "bitbucket-pipelines.yml", ".gitlab-ci.yml", "dagster.yaml", "prefect.yaml",
}
DISCOVERY_MANIFEST = Path(__file__).with_name("script-candidates.json")


def discover_candidates(projects, repos_base):
    """Return tracked script candidates without reading their contents."""
    entries = []
    for slug, label in projects:
        root = Path(repos_base) / slug
        if not (root / ".git").exists():
            continue
        try:
            tracked = subprocess.run(
                ["git", "-C", str(root), "ls-files", "-z"],
                check=True, capture_output=True, text=True, timeout=5,
            ).stdout.split("\0")
        except (OSError, subprocess.SubprocessError):
            continue
        for relative in tracked:
            if not relative:
                continue
            path = Path(relative)
            if any(part in GENERATED_DIRECTORIES for part in path.parts):
                continue
            if path.suffix not in SCRIPT_EXTENSIONS:
                continue
            if not (SCRIPT_DIRECTORIES.intersection(path.parts[:-1]) or
                    path.stem.startswith(("run", "setup", "install", "deploy", "build", "backup", "sync"))):
                continue
            full_path = f"{slug}/{path.as_posix()}"
            entry = _entry(
                path.name, full_path, slug, "Candidato versionado; revisar o propósito.",
                gaps=["Descrição e finalidade a documentar", "Gatilho a documentar",
                      "Chamadas e dependências a documentar", "Próximas etapas a documentar"],
            )
            entry["project_label"] = label
            entries.append(entry)
    return entries


def enrich_candidates(entries, repos_base):
    """Infer direct script references from tracked source and preserve unknowns as gaps."""
    grouped = {}
    for entry in entries:
        grouped.setdefault(entry["project"], []).append(entry)
    for slug, candidates in grouped.items():
        root = Path(repos_base) / slug
        try:
            tracked = subprocess.run(
                ["git", "-C", str(root), "ls-files", "-z"],
                check=True, capture_output=True, text=True, timeout=5,
            ).stdout.split("\0")
        except (OSError, subprocess.SubprocessError):
            tracked = []
        by_name = {}
        for candidate in candidates:
            by_name.setdefault(candidate["name"], []).append(candidate)

        def mentions(content, candidates_by_name):
            resolved, ambiguous = [], []
            for name, matches in candidates_by_name.items():
                if len(matches) == 1:
                    if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", content):
                        resolved.append((matches[0], name))
                    continue
                remaining = content
                for candidate in matches:
                    rel = candidate["path"].split("/", 1)[1]
                    pattern = rf"(?<![\w.-]){re.escape(rel)}(?![\w.-])"
                    if re.search(pattern, content):
                        resolved.append((candidate, rel))
                        remaining = re.sub(pattern, "", remaining)
                if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", remaining):
                    ambiguous.append(name)
            return resolved, ambiguous

        trigger_sources = []
        trigger_gaps = {}
        for relative in tracked:
            if not relative:
                continue
            path = Path(relative)
            trigger_path = (path.name in TRIGGER_FILES or path.suffix in {".service", ".timer"}
                            or ".github/workflows" in path.as_posix() or "systemd" in path.parts
                            or "cron" in path.name.lower())
            if trigger_path:
                try:
                    content = subprocess.run(
                        ["git", "-C", str(root), "show", f"HEAD:{relative}"],
                        check=True, capture_output=True, text=True, timeout=5,
                    ).stdout
                except (OSError, subprocess.SubprocessError):
                    continue
                resolved, ambiguous = mentions(content, by_name)
                for candidate, _ in resolved:
                    trigger_sources.append((candidate["path"], relative))
                for name in ambiguous:
                    trigger_gaps.setdefault(name, set()).add(relative)
        for entry in candidates:
            relative = entry["path"].split("/", 1)[1]
            try:
                source = subprocess.run(
                    ["git", "-C", str(root), "show", f"HEAD:{relative}"],
                    check=True, capture_output=True, text=True, timeout=5,
                ).stdout
            except (OSError, subprocess.SubprocessError):
                continue
            resolved, ambiguous = mentions(source, by_name)
            calls = [label for other, label in resolved if other is not entry]
            for name in ambiguous:
                entry["gaps"].append(f"Referência ambígua a {name}; confirme o caminho chamado")
            llms = [name for name in (
                "Hermes", "MALICE", "OpenCode", "OpenAI", "Anthropic", "Claude", "Gemini", "Ollama",
                "TensorFlow", "Grok", "xAI", "OpenRouter", "9Router", "Hugging Face", "Replicate",
                "Mistral", "DeepSeek", "Qwen", "Zhipu", "Cerebras", "Groq", "Together", "Fireworks",
                "Vertex AI", "Bedrock", "Azure OpenAI", "LiteLLM",
            )
                    if re.search(rf"\b{re.escape(name)}\b", source, re.IGNORECASE)]
            entry["calls"] = calls + [f"LLM/framework: {name}" for name in llms]
            entry["triggers"] = [path for candidate, path in trigger_sources if candidate == entry["path"]]
            if entry["name"] in trigger_gaps:
                files = ", ".join(sorted(trigger_gaps[entry["name"]]))
                entry["gaps"].append(f"Referência ambígua a {entry['name']} em {files}; confirme o gatilho")
            if entry["triggers"]:
                entry["gaps"] = [gap for gap in entry["gaps"] if gap != "Gatilho a documentar"]
                entry["gaps"].append("Confirmar frequência e condição do gatilho")
            if calls or llms:
                entry["gaps"] = [gap for gap in entry["gaps"] if gap != "Chamadas e dependências a documentar"]
                entry["gaps"].append("Verificar chamadas detectadas automaticamente")
    callers = {(entry["project"], entry["path"].split("/", 1)[1]): [] for entry in entries}
    names = {}
    for entry in entries:
        names.setdefault((entry["project"], entry["name"]), []).append(entry)
    for entry in entries:
        for called in entry["calls"]:
            match = names.get((entry["project"], called), [])
            relative = match[0]["path"].split("/", 1)[1] if len(match) == 1 else called
            key = (entry["project"], relative)
            if key in callers:
                callers[key].append(entry["name"])
    for entry in entries:
        entry["called_by"] = callers[(entry["project"], entry["path"].split("/", 1)[1])]
    return entries


def load_discovery_manifest(path=None):
    path = DISCOVERY_MANIFEST if path is None else path
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    entries = [entry for entry in entries if isinstance(entry, dict) and
               isinstance(entry.get("path"), str) and isinstance(entry.get("project"), str)]
    for entry in entries:
        if entry["path"] == "huggin-radar/bin/check-daily.sh":
            entry["description"] = "Executa as sondas diárias autorizadas do Huggin Radar e grava o estado local."
            entry["calls"] = ["python -m pipeline.checks_daily"]
            entry["after"] = ["No radar-daily.sh, pipeline.publish e pipeline.health seguem após as sondas."]
            entry["gaps"] = [gap for gap in entry.get("gaps", []) if gap not in (
                "Descrição e finalidade a documentar", "Chamadas e dependências a documentar",
                "Próximas etapas a documentar")]
    return entries


def _entry(name, path, project, description, *, calls=(), callers=(), after=(), editable=False, gaps=()):
    return {
        "name": name, "path": path, "project": project,
        "project_label": "Preparo Urbano" if project == "custo-zero" else project,
        "language": LANGUAGES.get(Path(path).suffix),
        "description": description, "called_by": list(callers), "calls": list(calls), "targets": [],
        "after": list(after), "editable": editable, "gaps": list(gaps),
    }


def _target(action):
    params = action["params"]
    target = params.get("script") if isinstance(params, dict) else None
    return target if isinstance(target, str) else None


class ScriptCatalog:
    def __init__(self, targets):
        self.scripts = {
            f"{FOLDER}/{name}": _entry(name, f"{FOLDER}/{name}", "custo-zero", description,
                                      calls=calls, callers=callers, after=after, editable=True)
            for name, (description, callers, calls, after) in SCRIPTS.items()
        }
        for name, (project, description, path) in RELATED_SCRIPTS.items():
            gaps = ["Chamadas internas a documentar"]
            if not project:
                gaps.append("Projeto a documentar")
            self.scripts[path] = _entry(name, path, project, description, gaps=gaps)
        self.related = {s["name"]: s for s in self.scripts.values()}
        for kind in ("script", "deploy", "backup"):
            for target, path in targets.get(kind, {}).items():
                name = Path(path).name
                project, description, calls = TARGET_METADATA.get(name, (None, None, []))
                gaps = [] if description else ["Projeto, descrição e chamadas a documentar"]
                entry = self.scripts.setdefault(path, _entry(name, path, project, description, calls=calls, gaps=gaps))
                entry["targets"].append(target)

        self.targets = {name: self.scripts[path] for name, path in targets.get("script", {}).items()}
        for script in self.scripts.values():
            for call in script["calls"]:
                if call in self.related:
                    callers = self.related[call]["called_by"]
                    if script["name"] not in callers:
                        callers.append(script["name"])
                elif Path(call).suffix in LANGUAGES:
                    script["gaps"].append(f"{call} fora do catálogo")

    def routine_scripts(self, routine):
        if routine["action"]["kind"] != "script_zcron":
            return [], []
        target = _target(routine["action"])
        if not target or target not in self.targets:
            return [], [f"Alvo sem caminho na configuração do runner: {target or 'sem nome'}"]

        scripts, queue, seen = [], [self.targets[target]], set()
        for script in queue:
            if script["path"] in seen:
                continue
            seen.add(script["path"])
            scripts.append(script)
            queue.extend(self.related[call] for call in script["calls"] if call in self.related)
        return scripts, []


def inventory(conn, query=""):
    catalog = ScriptCatalog(jobs_core.load_targets())
    def identity(entry):
        project, path = entry.get("project"), entry.get("path")
        if project and path and not path.startswith("/"):
            path = path.removeprefix(project + "/")
        return project, path

    curated = {identity(entry) for entry in catalog.scripts.values()}
    for entry in load_discovery_manifest():
        if identity(entry) not in curated:
            catalog.scripts.setdefault(entry["path"], entry)
    terms = norm_text(query).split()

    def matches(*values):
        haystack = norm_text(" ".join(value for value in values if value))
        return all(term in haystack for term in terms)

    routine_results, matched_paths = [], set()
    for row in conn.execute("SELECT * FROM routines WHERE deleted_at IS NULL ORDER BY name"):
        routine = routines.routine_dict(row)
        scripts, gaps = catalog.routine_scripts(routine)
        description = routine["description"]
        if not description:
            gaps.append("Resumo a documentar")
        action = routine["action"]
        target = _target(action)
        projects = sorted({s["project"] for s in scripts if s["project"]})
        for script in scripts[:1]:
            script["called_by"].append(f"Rotina {routine['name']}")
        fields = [s[key] for s in scripts for key in ("name", "path", "project", "project_label")]
        if matches(routine["name"], description, routine["owner"], target, *fields):
            routine_results.append({
                "id": routine["id"], "name": routine["name"], "description": description,
                "action": action["kind"], "target": target, "projects": projects,
                "scripts": [s["path"] for s in scripts], "gaps": gaps,
            })
            matched_paths.update(s["path"] for s in scripts)

    def searchable(script):
        values = [script.get("name"), script.get("path"), script.get("project"),
                  script.get("project_label"), script.get("description")]
        for key in ("targets", "calls", "called_by", "triggers", "after"):
            values.extend(script.get(key) or ())
        return values

    script_results = [
        s for s in catalog.scripts.values()
        if s["path"] in matched_paths or matches(*searchable(s))
    ]
    return {"routines": routine_results, "scripts": script_results}
