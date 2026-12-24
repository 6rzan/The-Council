"""A local OpenAI-compatible endpoint that replays the sample debate.

It exercises the LiteLLM transport, which the in-process sample never touches.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from council import providers, sample

MODEL = "scripted-model"
THINKING_S = 0.0


class _ScriptedModel(BaseHTTPRequestHandler):
    """Chat completions only."""

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        time.sleep(THINKING_S)
        message = {"role": "assistant", **sample.reply(body["messages"])}
        reason = "tool_calls" if message.get("tool_calls") else "stop"
        data = json.dumps({
            "id": "test", "object": "chat.completion", "created": 0, "model": MODEL,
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
        "custom", MODEL, "test", f"http://127.0.0.1:{server.server_port}/v1"))
