from types import SimpleNamespace as NS

import pytest

pytest.importorskip("anthropic")

from evalsuite.providers.anthropic_provider import FALLBACK_BETA, AnthropicProvider  # noqa: E402
from evalsuite.runner import run_eval  # noqa: E402
from tests.helpers import make_case  # noqa: E402


class FakeMessages:
    def __init__(self, resp):
        self.resp = resp
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.resp


def fake_client(text='{"label":"safe","action":"none","reasoning":"ok"}', stop="end_turn",
                cache_read=0):
    usage = NS(input_tokens=1000, output_tokens=100, cache_creation_input_tokens=0,
               cache_read_input_tokens=cache_read)
    resp = NS(content=[NS(type="thinking", thinking=""), NS(type="text", text=text)],
              usage=usage, stop_reason=stop, model="claude-opus-5-5")
    return NS(messages=FakeMessages(resp), beta=NS(messages=FakeMessages(resp)))


def test_uses_beta_fallbacks_and_caches_system_prompt():
    client = fake_client()
    p = AnthropicProvider(client=client, effort="low")
    comp = p.complete("SYSTEM", "USER")
    kw = client.beta.messages.kwargs
    assert kw["betas"] == [FALLBACK_BETA] and kw["fallbacks"] == "default"
    assert kw["model"] == "claude-opus-5-5"
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert kw["output_config"] == {"effort": "low"}
    assert comp.text.startswith("{") and comp.stop_reason == "end_turn"


def test_no_fallbacks_uses_plain_messages_and_omits_effort():
    client = fake_client()
    AnthropicProvider(client=client, fallbacks=False).complete("S", "U")
    assert client.messages.kwargs is not None and client.beta.messages.kwargs is None
    assert "output_config" not in client.messages.kwargs


def test_cost_accounts_for_cache_reads():
    comp = AnthropicProvider(client=fake_client(cache_read=10_000)).complete("S", "U")
    # (1000 + 0.1*10000) * $4/M + 100 * $20/M
    assert comp.cost_usd == pytest.approx((2000 * 4 + 100 * 20) / 1e6)


def test_refusal_recorded_as_invalid_prediction():
    prov = AnthropicProvider(client=fake_client(text="", stop="refusal"))
    pred = run_eval([make_case("HP-001")], prov, system_prompt="s")[0]
    assert pred.output is None and pred.error.startswith("refusal")
