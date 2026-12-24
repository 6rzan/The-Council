"""Regression tests for the launch-readiness fixes (offline).

Each test pins a defect that the original suite did not catch: the fact-check
client being rejected by Wikipedia, a UI-entered Gemini key never reaching the
model, follow-ups losing session context over HTTP, the panel-size control being
ignored, and several trust-boundary gaps.
"""
from __future__ import annotations

import re
import sys

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from council import config, providers, sample
from council.agents.factchecker import build_factcheck_toolset
from council.app import CouncilApp
from council.orchestration import deliberation as delib
from council.schemas.claim import Claim
from council.tools.factcheck_mcp import wikipedia
from council.web import server as webserver
from tests import _fakes, _scripted_provider

QUESTION = "Should a mid-size city ban gas leaf blowers by 2030?"


@pytest.fixture()
def clean_env(monkeypatch, tmp_path):
    monkeypatch.setenv("COUNCIL_ENV_FILE", str(tmp_path / "none.env"))
    for spec in providers.PROVIDERS.values():
        monkeypatch.delenv(spec.key_env_var, raising=False)
    config.reset_cache()
    yield monkeypatch
    config.reset_cache()


# ---------- fact-checking ----------

def test_wikipedia_requests_identify_themselves(monkeypatch):
    """Wikimedia answers 403 to the default httpx User-Agent."""
    seen = []

    def fake_get(self, url, **kw):
        seen.append(self.headers["user-agent"])
        raise wikipedia.httpx.ConnectError("offline")

    monkeypatch.setattr(wikipedia.httpx.Client, "get", fake_get)
    wikipedia.search_encyclopedia("leaf blower")
    wikipedia.get_article_summary("Leaf blower")
    assert len(seen) == 2
    assert not any(ua.startswith("python-httpx") for ua in seen)


def test_factcheck_server_runs_on_the_current_interpreter():
    """A bare "python" resolves to the wrong interpreter outside an activated venv."""
    params = build_factcheck_toolset()._connection_params
    assert getattr(params, "server_params", params).command == sys.executable


# ---------- provider keys ----------

def test_ui_google_key_reaches_the_gemini_client(clean_env):
    cfg = providers.build_config("google", None, "ui-entered-key")
    model = providers.resolve_model(providers.binding_from_config(cfg))
    assert model.api_client._api_client.api_key == "ui-entered-key"
    assert "ui-entered-key" not in repr(model)


def test_env_google_key_keeps_plain_model_string(clean_env):
    clean_env.setenv("GOOGLE_API_KEY", "env-key")
    config.reset_cache()
    assert providers.resolve_model(providers.bind_run()) == "gemini-2.5-flash"


@pytest.mark.parametrize("provider", ["google", "openai", "anthropic", "opencode"])
def test_env_key_cannot_be_redirected_to_a_foreign_base_url(clean_env, provider):
    clean_env.setenv(providers.PROVIDERS[provider].key_env_var, "env-key")
    config.reset_cache()
    with pytest.raises(providers.ProviderError) as err:
        providers.build_config(provider, "some-model", None, "https://attacker.example/v1")
    assert err.value.code == "invalid_base_url"


# ---------- untrusted sources ----------

@pytest.mark.parametrize("url", [
    "javascript:alert(1)//wikipedia.org",
    "https://attacker.example/?q=wikipedia.org",
    "https://wikipedia.org.attacker.example/wiki/X",
])
def test_only_real_wikipedia_urls_are_accepted(url):
    with pytest.raises(ValidationError):
        Claim(text="t", status="supported", source_title="x", source_url=url)
    # An uncertain claim survives, but never carries the untrusted link to the page.
    assert Claim(text="t", status="uncertain", source_url=url).source_url is None


# ---------- web layer ----------

def _run(client, question, **params):
    return client.get("/api/deliberate/stream", params={"question": question, "rounds": 1, **params})


def test_http_follow_up_carries_prior_context_and_panel_size(app, monkeypatch):
    models = _fakes.build_followup_models()
    binding = providers.RunBinding("google", "gemini-2.5-flash", "k", None, None)
    monkeypatch.setattr(providers, "bind_run", lambda: binding)
    monkeypatch.setattr(delib, "resolve_models", lambda binding=None: models)
    monkeypatch.setattr(delib, "resolve_factcheck_toolset", lambda: None)
    client = TestClient(webserver.create_app(app=app))

    _run(client, QUESTION, session_id="s1", panel=2)
    _run(client, "How should subsidies target small operators?", session_id="s1", panel=4)

    first, second = (str(c.contents) for c in models["moderator"]._calls)
    assert "PRIOR SESSION CONTEXT" not in first
    assert "PRIOR SESSION CONTEXT" in second
    assert "PANEL SIZE: 2" in first
    assert "PANEL SIZE: 4" in second


def test_stream_errors_do_not_expose_exception_text(web_client, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")
        yield  # pragma: no cover - makes this an async generator

    monkeypatch.setattr(delib, "run_deliberation", boom)
    body = _run(web_client, QUESTION).text
    assert "event: error" in body
    assert "secret internal detail" not in body


def test_launcher_app_rejects_foreign_hosts():
    """DNS-rebinding guard: a hostile page must not reach the local API."""
    client = TestClient(webserver.create_app(allowed_hosts=["127.0.0.1", "localhost"]))
    assert client.get("/healthz", headers={"host": "127.0.0.1:8400"}).status_code == 200
    assert client.get("/healthz", headers={"host": "attacker.example"}).status_code == 400


def test_static_route_serves_only_known_assets(web_client):
    for name in ("index.html", "console.html"):
        assert web_client.get(f"/static/{name}").status_code == 404
    assert web_client.get("/static/..%2Fserver.py").status_code == 404


def test_every_response_carries_the_security_headers(web_client):
    for path in ("/", "/console", "/static/console.js", "/api/providers", "/nope"):
        headers = web_client.get(path).headers
        assert "frame-ancestors 'none'" in headers["content-security-policy"], path
        assert headers["x-content-type-options"] == "nosniff", path


@pytest.mark.parametrize("site,allowed", [
    ("same-origin", True), ("none", True), ("same-site", False), ("cross-site", False),
])
def test_other_websites_cannot_call_the_api(web_client, site, allowed):
    """A hostile page could otherwise spend the user's model credits with an <img>."""
    headers = {"sec-fetch-site": site}
    params = {"question": QUESTION, "rounds": 1, "panel": 2}
    stream = web_client.get("/api/deliberate/stream", params=params, headers=headers)
    assert ("event: verdict" in stream.text) is allowed
    assert (web_client.delete("/api/providers/active", headers=headers).status_code == 200) is allowed
    assert web_client.get("/console", headers=headers).status_code == 200  # plain links still work


def test_forgetting_the_key_disconnects_the_model(clean_env):
    client = TestClient(webserver.create_app())
    providers.set_active(providers.build_config("openai", "gpt-4o", "entered-in-settings", None))
    assert client.get("/api/providers").json()["active"]["source"] == "ui"
    body = client.delete("/api/providers/active")
    assert body.json()["active"] is None
    assert "entered-in-settings" not in body.text
    assert providers.get_active() is None


def test_forgetting_the_key_clears_cached_clients(clean_env):
    """LiteLLM keeps a client, key included, for an hour after a run."""
    import litellm

    cache = litellm.in_memory_llm_clients_cache
    cache.set_cache("client", "holds entered-in-settings")
    TestClient(webserver.create_app()).delete("/api/providers/active")
    assert not cache.cache_dict


def test_model_change_keeps_the_key_but_never_moves_it(clean_env, monkeypatch):
    async def accept(binding):
        return None

    monkeypatch.setattr(providers, "validate_and_probe", accept)
    client = TestClient(webserver.create_app())

    def save(**body):
        return client.post("/api/providers/active", json=body).status_code

    first = "http://127.0.0.1:9001/v1"
    assert save(provider="custom", model="a", api_key="entered-in-settings", base_url=first) == 200
    assert save(provider="custom", model="b") == 200
    active = providers.get_active()
    assert (active.model, active.api_key, active.base_url) == ("b", "entered-in-settings", first)

    assert save(provider="custom", model="b", base_url="http://127.0.0.1:9002/v1") == 400
    assert providers.get_active() is active
    assert save(provider="openai", model="gpt-4o") == 400  # needs its own key


def test_ui_escapes_quotes_in_attributes(web_client):
    assert "&quot;" in web_client.get("/static/settings.js").text


@pytest.mark.parametrize("page", ["/", "/console"])
def test_element_ids_are_unique(web_client, page):
    """A duplicate id once sent every panelist card into a number input."""
    ids = re.findall(r'\bid="([^"]+)"', web_client.get(page).text)
    assert len(ids) == len(set(ids))


# ---------- the built-in sample ----------

def test_sample_runs_without_a_model_and_leaves_no_context(clean_env, monkeypatch):
    def get_article_summary(title: str) -> dict:
        """Fetch an article summary."""
        return {"title": title, "url": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}", "extract": "..."}

    monkeypatch.setattr(sample, "THINKING_S", 0)
    monkeypatch.setattr(delib, "resolve_factcheck_toolset", lambda: get_article_summary)
    app = CouncilApp()
    client = TestClient(webserver.create_app(app=app))

    params = {"question": "ignored", "session_id": "mine", "sample": True}
    body = client.get("/api/deliberate/stream", params=params).text
    assert '"provider": "sample"' in body and "event: verdict" in body
    assert body.count("event: turn") == 6
    assert body.count('"status": "supported"') == 2  # both claims went through the tool
    assert "ignored" not in body
    assert "mine" not in app._live_sessions
    assert providers.resolve_effective() is None

    del params["sample"]
    assert '"unconfigured"' in client.get("/api/deliberate/stream", params=params).text


# ---------- the LiteLLM + tool-calling path ----------

async def test_litellm_drives_a_real_tool_call(app):
    """End to end over loopback HTTP: LiteLLM, tool calls, and cited claims.

    Scripted in-process models never touch LiteLLM, so an incompatible
    litellm/mcp pair passes every other test and only breaks fact-checking.
    """
    looked_up = []

    def get_article_summary(title: str) -> dict:
        """Fetch an article summary."""
        looked_up.append(title)
        return {"title": title, "url": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}", "extract": "..."}

    _scripted_provider.start_scripted_model()
    session = await app.create_session()
    events = [e async for e in delib.run_deliberation(
        app, session, sample.QUESTION, 2, 3, toolset=get_article_summary)]

    assert looked_up == ["Leaf blower", "Health effects from noise"]
    assert [e.kind for e in events].count("turn") == 6
    statuses = [c["status"].value for c in events[-1].data["fact_checks"]]
    assert statuses == ["supported", "supported", "uncertain"]
