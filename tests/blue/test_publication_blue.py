"""Azuis da tarefa 05: o bloco `/cockpit/` publicado pelo nginx.

O front conectado à API vive em `/cockpit/app/`; a raiz `/cockpit/` precisa levar até ele,
e o bloco aceita só os métodos que a UI usa e um corpo pequeno, exceto no editor do conhecimento.
O arquivo conferido é o mesmo que vai para `/opt/zlab/nginx/nginx.conf`.
"""

from __future__ import annotations

import re
from pathlib import Path

CONF = Path(__file__).resolve().parents[2] / "deploy" / "nginx" / "cockpit-locations.conf"


def conf_text():
    return CONF.read_text(encoding="utf-8")


def location(text, pattern):
    """Trecho de um location, até a chave de fechamento na mesma indentação."""
    start = text.index(pattern)
    end = text.index("\n        }", start)
    return text[start:end]


def test_cockpit_root_points_to_the_app():
    text = conf_text()
    assert "location = /cockpit { return 301 /cockpit/app/; }" in text
    assert "location = /cockpit/ { return 301 /cockpit/app/; }" in text


def test_static_cockpit_keeps_only_the_methods_the_ui_uses():
    static = location(conf_text(), "location ^~ /cockpit/ {")
    assert "client_max_body_size 16k;" in static
    methods = re.search(r"limit_except ([^;{]+) \{", static)
    assert methods, "limit_except ausente no bloco estático"
    allowed = methods.group(1).split()
    assert allowed == ["GET", "POST", "PUT", "PATCH", "DELETE"]
    # Nada de TRACE/CONNECT/OPTIONS implícito: o que não está na lista é negado.
    assert "deny all;" in static[methods.end():]
    for net in ("127.0.0.1", "192.168.2.0/24", "100.64.0.0/10"):
        assert f"allow {net};" in static


def test_api_has_the_same_small_body_and_open_methods_the_ui_uses():
    api = location(conf_text(), "location ^~ /cockpit/api/ {")
    assert "client_max_body_size 16k;" in api
    methods = re.search(r"limit_except ([^;{]+) \{", api)
    assert methods, "limit_except ausente no bloco da API"
    assert set(methods.group(1).split()) == {"GET", "POST", "PUT", "PATCH", "DELETE"}


def test_knowledge_editor_keeps_its_64k():
    knowledge = location(conf_text(), "location ^~ /cockpit/api/knowledge {")
    assert "client_max_body_size 64k;" in knowledge
