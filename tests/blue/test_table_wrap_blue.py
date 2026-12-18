"""Azuis da tarefa 19: texto longo quebra dentro das tabelas, no desktop e no celular.

Renderiza `.z-table` e `.app-md__table` num navegador, com o `zui.css` que a publicação usa
e o `web/app/app.css` do repositório. Sem Playwright ou sem o dist do zui, o teste é pulado.
A `.app-tasks-table` fica de fora: ela rola de lado no celular por decisão.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

APP_CSS = Path(__file__).resolve().parents[2] / "web" / "app" / "app.css"
ZUI_CSS = Path(os.environ.get("ZUI_DIST", "/data/git/z-one/zui/dist")) / "zui.css"

LONG = "/opt/data/z-cockpit/www/app/" + "segmentomuitolongosemespacos" * 6
WORDS = "texto longo com varias palavras " * 12

BODY = f"""
<div class="z-table__scroll" id="z"><table class="z-table">
<thead><tr><th>{LONG}</th><th>{WORDS}</th><th class="z-table__num">Total</th></tr></thead>
<tbody>
<tr><td>{WORDS}<span class="app-sub">{LONG}</span></td><td><code>{LONG}</code></td><td class="z-table__num">1.234.567</td></tr>
<tr><td><span class="z-chip">em andamento</span></td><td>ok</td><td class="z-table__num">2</td></tr>
<tr><td><button class="z-btn">Aprovar agora</button></td><td>ok</td><td class="z-table__num">3</td></tr>
</tbody></table></div>
<div class="app-md"><div class="app-md__scroll" id="m"><table class="app-md__table">
<thead><tr><th>{LONG}</th><th>Valor</th></tr></thead>
<tbody><tr><td><code>{LONG}</code></td><td>{WORDS}</td></tr></tbody></table></div></div>
"""

MEASURE = """() => ({
  z: [document.getElementById('z').scrollWidth, document.getElementById('z').clientWidth],
  md: [document.getElementById('m').scrollWidth, document.getElementById('m').clientWidth],
  nowrap: ['.z-table td.z-table__num', '.z-chip', '.z-btn']
    .map(s => getComputedStyle(document.querySelector(s)).whiteSpace),
})"""


@pytest.fixture(scope="module")
def browser():
    if not ZUI_CSS.is_file():
        pytest.skip(f"sem o dist do zui: {ZUI_CSS}")
    with sync_api.sync_playwright() as p:
        chromium = p.chromium.launch()
        yield chromium
        chromium.close()


@pytest.mark.parametrize("width", [1280, 375], ids=["desktop", "mobile"])
def test_long_text_wraps_inside_tables(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.set_content(
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<style>{ZUI_CSS.read_text(encoding='utf-8')}</style>"
        f"<style>{APP_CSS.read_text(encoding='utf-8')}</style>"
        f'<body style="margin:0;padding:8px">{BODY}'
    )
    got = page.evaluate(MEASURE)
    page.close()

    for table in ("z", "md"):
        scroll, client = got[table]
        assert scroll <= client, f"tabela {table} estoura em {width}px: {scroll} > {client}"
    assert got["nowrap"] == ["nowrap"] * 3
