"""FastAPI web server — SSE deliberation stream, provider config API, static page.

Implements contracts/web-ui.md (001) plus feature 002 deltas
(contracts/providers-api.md, contracts/web-ui-v2.md):

* serves the landing page at ``/`` and the console at ``/console`` with their
  same-origin assets (no CDN, no external requests, no build step — research R7);
* ``GET /api/providers`` and ``POST /api/providers/active`` manage the one
  server-wide active provider config (credentials in memory only, never logged);
* ``GET /api/deliberate/stream`` binds the active provider once at stream start,
  emits ``run_config`` as the first event, and — when unconfigured — emits a
  single terminal ``error`` event (HTTP still 200) and closes.

All query params are validated and clamped to config bounds server-side; the
page's values are never trusted (Principle IV). Request bodies are never logged.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from council import providers
from council import sample as sample_debate
from council.app import CouncilApp
from council.config import DEFAULT_PANEL, MAX_PANEL, MAX_ROUNDS, MIN_PANEL
from council.guardrails.input_guard import clamp
from council.orchestration import deliberation

_log = logging.getLogger("council.web")

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_LANDING = _STATIC_DIR / "index.html"
_CONSOLE = _STATIC_DIR / "console.html"

# SSE terminal kinds — exactly one per stream, then the stream closes.
_TERMINAL = {"verdict", "refusal", "clarify"}

_ASSETS = {
    name: (_STATIC_DIR / name, media)
    for name, media in {
        "base.css": "text/css",
        "landing.css": "text/css",
        "console.css": "text/css",
        "console.js": "application/javascript",
        "settings.js": "application/javascript",
        "favicon.svg": "image/svg+xml",
    }.items()
}

# Same-origin only: the browser itself blocks injected scripts, foreign requests,
# and framing. Inline style attributes carry the per-panelist colors.
_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class ProviderActiveRequest(BaseModel):
    """Untrusted body for POST /api/providers/active (validated in providers.py)."""

    provider: str
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None


def _providers_payload() -> dict:
    """The GET /api/providers body (contracts/providers-api.md). No key material."""
    sources = providers.configured_providers()
    active = providers.resolve_effective()
    provs = []
    for pid, spec in providers.PROVIDERS.items():
        provs.append({
            "id": spec.id,
            "display_name": spec.display_name,
            "default_model": spec.default_model,
            "curated_models": list(spec.curated_models),
            "allows_custom_base_url": spec.allows_custom_base_url,
            "requires_key": spec.requires_key,
            "configured": sources[pid] is not None,
            "key_source": sources[pid],
        })
    active_out = None
    if active is not None:
        active_out = {"provider": active.provider_id, "model": active.model, "source": active.source}
    configured_any = active is not None or any(s is not None for s in sources.values())
    return {"providers": provs, "active": active_out, "configured_any": configured_any}


def create_app(
    *, app: CouncilApp | None = None, allowed_hosts: list[str] | None = None
) -> FastAPI:
    """Build the FastAPI app. ``app`` (CouncilApp) is injectable for tests.

    ``allowed_hosts`` restricts the Host header. The local launcher sets it so a
    DNS-rebinding page cannot reach the API; containers sit behind their own
    hostname and leave it unset.
    """
    council_app = app or CouncilApp()
    fastapi = FastAPI(title="The Council", docs_url=None, redoc_url=None, openapi_url=None)
    if allowed_hosts:
        fastapi.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)

    @fastapi.middleware("http")
    async def browser_boundary(request: Request, call_next):
        # Without this, any site the user visits could start runs on their key.
        # Browsers set Sec-Fetch-Site and pages cannot forge it; other clients omit it.
        site = request.headers.get("sec-fetch-site", "same-origin")
        if request.url.path.startswith("/api/") and site not in ("same-origin", "none"):
            response = JSONResponse(status_code=403, content={"detail": "Cross-site request refused."})
        else:
            response = await call_next(request)
        response.headers.update(_SECURITY_HEADERS)
        return response

    @fastapi.get("/", response_class=HTMLResponse)
    async def landing() -> HTMLResponse:
        return HTMLResponse(_LANDING.read_text(encoding="utf-8"))

    @fastapi.get("/console", response_class=HTMLResponse)
    async def console() -> HTMLResponse:
        return HTMLResponse(_CONSOLE.read_text(encoding="utf-8"))

    @fastapi.get("/static/{name}")
    async def static_asset(name: str) -> Response:
        # Allowlist lookup: the request value never becomes part of a path.
        asset = _ASSETS.get(name)
        if asset is None:
            return Response(status_code=404)
        target, media = asset
        return Response(target.read_text(encoding="utf-8"), media_type=media)

    @fastapi.get("/api/providers")
    async def list_providers() -> dict:
        return _providers_payload()

    @fastapi.post("/api/providers/active")
    async def set_active_provider(req: ProviderActiveRequest):
        # Changing only the model keeps the key already entered, but a stored key
        # is never carried over to a different provider or base URL.
        prev = providers.get_active()
        api_key, base_url = req.api_key, req.base_url
        if prev is not None and prev.provider_id == req.provider:
            base_url = (base_url or "").strip() or prev.base_url
            if base_url == prev.base_url:
                api_key = (api_key or "").strip() or prev.api_key

        # 1. Structural validation — fails fast with 400, no network.
        try:
            cfg = providers.build_config(req.provider, req.model, api_key, base_url)
        except providers.ProviderError as err:
            return JSONResponse(status_code=400, content={"error": err.to_dict()})

        # 2. Probe only when a new key/base-URL/provider warrants it.
        need_probe = (
            req.api_key is not None
            or prev is None
            or prev.provider_id != cfg.provider_id
            or prev.base_url != cfg.base_url
        )
        if need_probe:
            try:
                await providers.validate_and_probe(providers.binding_from_config(cfg))
            except providers.ProviderError as err:
                return JSONResponse(status_code=400, content={"error": err.to_dict()})

        # 3. Store (memory only) and report.
        providers.set_active(cfg)
        return {"ok": True, "active": {"provider": cfg.provider_id, "model": cfg.model, "source": cfg.source}}

    @fastapi.delete("/api/providers/active")
    async def forget_active_provider() -> dict:
        """Drop the key entered in Settings; the environment default applies again."""
        providers.reset_active()
        return _providers_payload()

    @fastapi.get("/api/deliberate/stream")
    async def deliberate_stream(
        question: str = Query("", description="The question to deliberate"),
        rounds: int = Query(2, ge=1, le=MAX_ROUNDS),
        panel: int = Query(DEFAULT_PANEL, ge=MIN_PANEL, le=MAX_PANEL),
        session_id: str | None = Query(None),
        sample: bool = Query(False, description="Run the built-in sample; needs no model"),
    ):
        # Clamp server-side (never trust the page) — FR-009.
        rounds = clamp(rounds, 1, MAX_ROUNDS)
        panel = clamp(panel, MIN_PANEL, MAX_PANEL)

        if sample:
            # Fixed inputs and a throwaway session, so scripted text never becomes
            # context for a real follow-up. The connected model is not involved.
            question, rounds, panel = sample_debate.QUESTION, sample_debate.ROUNDS, len(sample_debate.PANEL)
            session = await council_app.create_session()
            binding = providers.RunBinding("sample", "Sample", None, None, None)
        else:
            session = await council_app.get_or_create_session(session_id=session_id)
            # Bind the active provider ONCE at stream start (research R4, FR-016).
            binding = providers.bind_run()

        async def event_stream():
            if binding is None:
                detail = ("No AI provider is configured. Open Settings to choose a "
                          "provider and add a key, then ask again.")
                err = json.dumps({"detail": detail, "code": "unconfigured"})
                yield f"event: error\ndata: {err}\n\n"
                return

            # run_config is the FIRST event on every configured stream (Delta 3).
            cfg = json.dumps({"provider": binding.provider_id, "model": binding.model,
                              "panel": panel, "rounds": rounds})
            yield f"event: run_config\ndata: {cfg}\n\n"

            models = sample_debate.models() if sample else deliberation.resolve_models(binding)
            terminal = None
            try:
                async for ev in deliberation.run_deliberation(
                    council_app, session, question, rounds, panel, models=models
                ):
                    payload = json.dumps(ev.data) if ev.data else "{}"
                    yield f"event: {ev.kind}\ndata: {payload}\n\n"
                    if ev.kind in _TERMINAL:
                        terminal = ev.kind
                        break
            except Exception as exc:  # never crash/hang the stream (FR-018 spirit)
                # Exception text can carry provider responses; keep it out of the page.
                _log.error("deliberation failed: %s", type(exc).__name__)
                _log.debug("deliberation failure detail", exc_info=exc)
                err = json.dumps({"detail": "The deliberation stopped on an unexpected server error."})
                yield f"event: error\ndata: {err}\n\n"
                return
            finally:
                if not sample and providers.bind_run() != binding:  # key changed or forgotten mid-run
                    providers.drop_cached_clients()
            if terminal is None:
                # safety net: always emit a terminal event so the page can finish
                yield f"event: error\ndata: {json.dumps({'detail': 'stream ended without a terminal event'})}\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @fastapi.get("/healthz")
    async def healthz() -> dict:
        return {"ok": True}

    return fastapi
