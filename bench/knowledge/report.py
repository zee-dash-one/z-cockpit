#!/usr/bin/env python3
"""report.py <out-dir>: metrics.json + tables. SCORES are graded by hand against the rubric in tasks.json."""
import glob, json, sys
SCORES = {"codex": [2, 3, 5, 6, 5.5], "opencode": [2, 3, 5, 6, 5.5], "malice": [2, 3, 3, 6, 5]}
MAX = [2, 3, 5, 6, 6]
NAME = {"codex": "Codex", "opencode": "OpenCode Hy4", "malice": "MALICE"}
rows = [json.load(open(f)) for f in sorted(glob.glob(sys.argv[1] + "/*-N?.json"))]
for r in rows:
    r["score"], r["max"] = SCORES[r["agent"]][r["level"] - 1], MAX[r["level"] - 1]
json.dump(rows, open("metrics-2026-12-07.json", "w"), indent=1)
g = {(r["agent"], r["level"]): r for r in rows}
tk = lambda chars: chars / 4 / 1000
def table(title, fmt):
    print(f"\n{title}\n{'nível':<26}" + "".join(f"{NAME[a]:>15}" for a in SCORES))
    for i, n in enumerate(["1 fato direto", "2 fato com contexto", "3 síntese de regras", "4 diagnóstico", "5 proposta"], 1):
        print(f"{n:<26}" + "".join(f"{fmt(g[a, i]):>15}" for a in SCORES))
table("ACERTO (pontos do gabarito)", lambda r: f"{r['score']:g}/{r['max']}")
table("TEXTO DO REPOSITÓRIO CARREGADO (mil tokens, estimado)", lambda r: f"{tk(r['repo_chars']):.1f}")
table("ENTRADA TOTAL COBRADA (mil tokens, todas as chamadas)", lambda r: f"{r['input']/1000:.0f}")
table("CHAMADAS DE FERRAMENTA / SEGUNDOS", lambda r: f"{r['calls']} / {r['seconds']:.0f}")
table("USOU zk / USOU busca bruta", lambda r: f"{'sim' if r['used_zk'] else 'não'} / {'sim' if r['used_grep_r'] else 'não'}")
print("\nTOTAL POR AGENTE")
for a in SCORES:
    rs = [r for r in rows if r["agent"] == a]
    s, m = sum(r["score"] for r in rs), sum(r["max"] for r in rs)
    chars, inp = sum(r["repo_chars"] for r in rs), sum(r["input"] for r in rs)
    print(f"{NAME[a]:<14} acerto {s:g}/{m} ({100*s/m:.0f}%) | repo {tk(chars):.0f} mil tk | por ponto {tk(chars)/s:.1f} mil | entrada {inp/1e6:.1f} milhão | cache {100*sum(r['cached'] for r in rs)/inp:.0f}%")
print("\nCUSTO MÉDIO POR NÍVEL (mil tokens do repositório)")
for i in range(1, 6):
    v = tk(sum(g[a, i]["repo_chars"] for a in SCORES) / 3)
    z = tk(sum(g[a, i]["repo_chars"] for a in ("codex", "opencode")) / 2)
    print(f"nível {i}: média {v:5.1f}  {'#' * round(v):<45} só quem usou zk: {z:.1f}")
