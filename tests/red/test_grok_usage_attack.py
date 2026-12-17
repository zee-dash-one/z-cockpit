"""Retrato do Grok: formato estrito. Linha trocada não entra na tabela de quotas."""

import json

import pytest

from server.collectors import quotas
from tests.blue.test_grok_usage_blue import plan_doc


def test_not_json_is_badformat():
    with pytest.raises(quotas.BadFormat):
        quotas.parse_grok_usage("<html>52%</html>")


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(extra="token"),
    lambda d: d.update(v=2),
    lambda d: d["rows"][0].update(provider="grok:tokens"),
    lambda d: d["rows"][0].update(lim=999999999),
    lambda d: d["rows"][0].update(used=9999),
    lambda d: d["rows"][0].update(used=True),
    lambda d: d["windows"][1].update(used_pct=100.4),
    lambda d: d.update(kind="plan", rows=[], windows=[]),
    lambda d: d.update(kind="team", plan="Pro"),
])
def test_bad_portrait_is_badformat(mutate):
    doc = plan_doc()
    mutate(doc)
    with pytest.raises(quotas.BadFormat):
        quotas.parse_grok_usage(json.dumps(doc))
