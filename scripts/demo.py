"""Try The Council without an API key: ``python scripts/demo.py [--port N]``.

Only the language model is scripted. Everything else is the real application:
the web UI, ADK orchestration, LiteLLM transport, guardrails, and the MCP
fact-check server, which looks the claims up on Wikipedia live (offline, they
degrade to "uncertain"). The debate text is canned, so every question gets the
same leaf-blower debate, and the page's header chip reads "scripted-demo".
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from council import providers
from council.__main__ import main

QUESTION = "Should a mid-size city ban gas leaf blowers by 2030?"
MODEL = "scripted-demo"
THINKING_S = 0.9  # pacing, so the stream is watchable

PANEL = [
    {"name": "Dr. Lena Ortiz", "expertise": "environmental health scientist",
     "stance": "supports a phased ban", "is_challenger": False,
     "recruitment_reason": "Weighs the noise and exhaust exposure of crews and residents."},
    {"name": "Marcus Bell", "expertise": "landscaping business owner",
     "stance": "opposes a fixed deadline", "is_challenger": True,
     "recruitment_reason": "Speaks for the small operators who would pay for the switch."},
    {"name": "Priya Raman", "expertise": "municipal policy analyst",
     "stance": "wants an enforceable middle path", "is_challenger": False,
     "recruitment_reason": "Knows what a mid-size city can actually fund and enforce."},
]
TURNS = {
    "Dr. Lena Ortiz": [
        "Crews wear these machines for hours a day. Elevated workplace noise can cause hearing "
        "impairment, and the exhaust is released right at the operator's back.",
        "Marcus is right that cost matters, but his own crews carry the exposure. A phase-in "
        "protects them without asking anyone to replace equipment overnight.",
    ],
    "Marcus Bell": [
        "Lena describes the harm but not the bill. A battery backpack unit plus spare packs is a "
        "real capital cost for a three-person company, and a hard deadline lands on them first.",
        "I could live with Priya's trade-in idea if the money arrives before the deadline does. "
        "Without it, this is a tax on the smallest firms.",
    ],
    "Priya Raman": [
        "Marcus's cost point is a design constraint, not a veto. Start with city crews, then "
        "commercial operators, and fund trade-ins before any fines begin.",
        "Both sides accept a phase-in. What decides success is the order: subsidy first, public "
        "fleet second, enforcement last.",
    ],
}
# claim text -> the Wikipedia article whose summary backs it
CLAIMS = {
    "Gasoline leaf blowers have traditionally used two-stroke engines.": "Leaf blower",
    "Elevated workplace noise can cause hearing impairment.": "Health effects from noise",
    "Most small landscaping firms could absorb the switch without support.": None,
}


def _verdict(claims: list[dict]) -> dict:
    return {
        "question": QUESTION,
        "roster": {"panelists": PANEL, "source": "recruited"},
        "positions": [
            {"label": "Ban by 2030", "strongest_argument":
                "Noise and exhaust fall hardest on the workers who use the machines all day."},
            {"label": "No fixed deadline", "strongest_argument":
                "Replacement costs land on the smallest operators first."},
        ],
        "fact_checks": claims,
        "recommendation": "Adopt a phased ban: convert the city's own fleet first, open a funded "
                          "trade-in program for small operators, and begin enforcement only once "
                          "that funding is in place.",
        "confidence": "medium",
        "dissents": [{"panelist_name": "Marcus Bell", "objection":
                      "A deadline without guaranteed trade-in money is a tax on small firms."}],
    }


def _text(message: dict) -> str:
    content = message.get("content") or ""
    if isinstance(content, list):
        return " ".join(part.get("text", "") for part in content)
    return content


def _reply(messages: list[dict]) -> dict:
    """Pick the canned assistant message for whichever agent is calling."""
    system = " ".join(_text(m) for m in messages if m["role"] in ("system", "developer"))
    last = _text(messages[-1])
    if "recruitment step" in system:
        size = re.search(r"PANEL SIZE: (\d)", last)
        # Two seats keep the advocate and the challenger; the script has three personas.
        panel = PANEL[: int(size.group(1))] if size else PANEL
        return {"content": json.dumps({"panelists": panel, "source": "recruited"})}
    if "Fact-Checker" in system:
        results = [_text(m) for m in messages if m["role"] == "tool"]
        titles = [title for title in CLAIMS.values() if title]
        if not results:
            return {"content": None, "tool_calls": [
                {"id": f"call_{i}", "type": "function", "function": {
                    "name": "get_article_summary", "arguments": json.dumps({"title": title})}}
                for i, title in enumerate(titles)]}
        return {"content": "\n".join(results)}
    if "structure fact-check evidence" in system:
        claims = []
        for text, title in CLAIMS.items():
            url = f"https://en.wikipedia.org/wiki/{(title or '').replace(' ', '_')}"
            found = bool(title) and url in last  # only what the live lookup returned
            claims.append({"text": text, "status": "supported" if found else "uncertain",
                           "source_title": title if found else None,
                           "source_url": url if found else None, "evidence": None})
        return {"content": json.dumps(claims)}
    if "Synthesizer" in system:
        payload = json.loads(last)
        verdict = _verdict(payload["claims"])
        verdict["roster"] = payload["roster"]
        return {"content": json.dumps(verdict)}
    for name, (opening, rebuttal) in TURNS.items():
        if f"You are **{name}**" in system:
            second = "YOUR TURN (Round 2)" in last
            return {"content": json.dumps({
                "content": rebuttal if second else opening,
                "references_prior": second or name != PANEL[0]["name"]})}
    return {"content": "ok"}


class _ScriptedModel(BaseHTTPRequestHandler):
    """The one OpenAI-compatible endpoint the demo needs."""

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        time.sleep(THINKING_S)
        message = {"role": "assistant", **_reply(body["messages"])}
        reason = "tool_calls" if message.get("tool_calls") else "stop"
        data = json.dumps({
            "id": "demo", "object": "chat.completion", "created": 0, "model": MODEL,
            "choices": [{"index": 0, "message": message, "finish_reason": reason}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except ConnectionError:
            pass  # the run was stopped, so nobody is waiting for this reply

    def log_message(self, *args) -> None:
        pass


def start_scripted_model() -> None:
    """Serve the scripted model on a free local port and make it the active provider."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ScriptedModel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    providers.set_active(providers.build_config(
        "custom", MODEL, "demo", f"http://127.0.0.1:{server.server_port}/v1"))


if __name__ == "__main__":
    start_scripted_model()
    print(f"Demo mode: scripted model, live Wikipedia fact-checks. Try: {QUESTION}")
    raise SystemExit(main(sys.argv[1:]))
