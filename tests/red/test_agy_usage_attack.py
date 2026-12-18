"""Retrato do AGY: formato estrito. Linha trocada ou corrompida não entra na tabela de quotas."""

import json

import pytest

from server.collectors import quotas
from tests.blue.test_agy_usage_blue import agy_doc


def test_not_json_is_badformat():
    with pytest.raises(quotas.BadFormat):
        quotas.parse_agy_usage("<html>42%</html>")


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(extra="token"),
    lambda d: d.update(v=2),
    lambda d: d.update(v=True),
    lambda d: d.update(generated_at="2026-12-17 20:00:00"),
    lambda d: d.update(buckets=[], rows=[]),
    lambda d: d["rows"].pop(),
    lambda d: d["rows"][0].update(provider="agy:tokens"),
    lambda d: d["rows"][0].update(provider="codex:3p"),
    lambda d: d["rows"][0].update(lim=999999999),
    lambda d: d["rows"][0].update(used=9999),
    lambda d: d["rows"][0].update(used=True),
    lambda d: d["buckets"][0].update(used_pct=100.4),
    lambda d: d["buckets"][0].update(remaining_pct=-1.0),
    lambda d: d["buckets"][0].update(window="1m"),
    lambda d: d["buckets"][0].update(resets_at="amanha"),
    lambda d: d["buckets"][0].update(id="wrong-5h"),
    lambda d: d["buckets"].reverse() or d["rows"].reverse(),
])
def test_bad_portrait_is_badformat(mutate):
    doc = agy_doc()
    mutate(doc)
    with pytest.raises(quotas.BadFormat):
        quotas.parse_agy_usage(json.dumps(doc))
