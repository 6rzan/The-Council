"""SSE / static-asset contract tests (feature 002, T014, contracts/web-ui-v2.md).

Offline (FastAPI test client). Every configured stream's first event is run_config;
an unconfigured stream emits exactly one terminal error and closes; the pages and
their assets serve 200 and load only from the same origin (no CDN);
and the existing 001 SSE vocabulary is still emitted (FR-014).
"""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from council import config, providers
from council.web import server as webserver
from tests.e2e.test_deliberation import _parse_sse


@pytest.fixture()
def clean_client(monkeypatch, tmp_path) -> TestClient:
    """A client with NO provider configured (get-started / unconfigured path)."""
    monkeypatch.setenv("COUNCIL_ENV_FILE", str(tmp_path / "none.env"))
    for var in ("GOOGLE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                "OPENCODE_API_KEY", "COUNCIL_API_KEY", "COUNCIL_PROVIDER",
                "COUNCIL_MODEL", "COUNCIL_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    config.reset_cache()
    providers.reset_active()
    return TestClient(webserver.create_app())


@pytest.mark.parametrize("page", ["/", "/console"])
def test_pages_load_only_same_origin_assets(web_client, page):
    """Outbound links are fine; anything the browser fetches by itself is not."""
    response = web_client.get(page)
    assert response.status_code == 200
    loaded = re.findall(r'<link\b[^>]*\bhref="([^"]+)"', response.text)
    loaded += re.findall(r'\bsrc="([^"]+)"', response.text)
    assert loaded
    for url in loaded:
        assert url.startswith("/static/"), url
        assert web_client.get(url).status_code == 200, url
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_first_event_is_run_config_and_001_vocabulary_intact(web_client):
    with web_client.stream(
        "GET", "/api/deliberate/stream",
        params={"question": "Should a mid-size city ban gas leaf blowers by 2030?",
                "rounds": 2, "panel": 3},
    ) as r:
        events = list(_parse_sse(r.iter_lines()))

    assert events[0][0] == "run_config"
    assert {"provider", "model", "panel", "rounds"} <= set(events[0][1])
    kinds = [k for k, _ in events]
    for expected in ("recruit", "turn", "tool_call", "synthesize", "verdict"):
        assert expected in kinds  # FR-014: 001 vocabulary unchanged


def test_unconfigured_stream_single_terminal_error(clean_client):
    with clean_client.stream(
        "GET", "/api/deliberate/stream", params={"question": "anything at all"},
    ) as r:
        assert r.status_code == 200
        events = list(_parse_sse(r.iter_lines()))

    assert len(events) == 1
    assert events[0][0] == "error"
    assert events[0][1].get("code") == "unconfigured"
