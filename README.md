<p align="center">
  <img src="docs/media/social-preview.png" alt="The Council: ask a hard question, and an AI panel debates it, checks its facts, and shows you who disagreed" width="100%">
</p>

<p align="center">
  <a href="https://github.com/6rzan/The-Council/actions/workflows/ci.yml"><img src="https://github.com/6rzan/The-Council/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-blue.svg" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/built%20with-Google%20ADK%20%C2%B7%20MCP%20%C2%B7%20FastAPI-orange.svg" alt="Built with Google ADK, MCP and FastAPI">
</p>

**The Council is a local web app that answers hard questions with a debate.** It
recruits a panel of AI experts for your question, has them argue in rounds, checks
their claims against Wikipedia, and writes a verdict with sources, a confidence
level, and the dissenting views.

[Try it](#try-it-in-two-minutes) · [The problem](#the-problem) · [What makes it different](#what-makes-it-different) · [How it works](#how-it-works) · [Security](#security-and-privacy) · [Limitations](#limitations)

## Try it in two minutes

No API key needed. The demo runs the real app with a scripted model, so you can see
the whole flow for free:

```bash
git clone https://github.com/6rzan/The-Council.git
cd The-Council
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
python scripts/demo.py
```

Choose **Try the system** on the page that opens.

![A demo run: the panel assembles, debates for two rounds, and delivers a fact-checked verdict](docs/media/demo.gif)

<sub>Recorded from `scripts/demo.py`. The model's text is scripted. The interface,
orchestration, and Wikipedia lookups are real.</sub>

## The problem

Ask a chatbot whether your city should ban gas leaf blowers and you get one confident
answer. That is a poor fit for a question where reasonable people disagree:

- **The disagreement is hidden.** You see a conclusion, not the strongest case against it.
- **The facts are unverified.** A true claim and an invented one read exactly the same.
- **The confidence is unearned.** Nothing tells you how contested the answer is, or why.

People handle these questions by putting different experts in a room, making them
respond to each other, and checking what they say. The Council does that, and shows
its work while it happens.

## What makes it different

| | One chatbot answer | The Council |
|---|---|---|
| **Who answers** | One general voice | 2–4 experts recruited for your question |
| **Opposing view** | Only if you ask | At least one challenger on every recruited panel, enforced by the schema |
| **Facts** | Taken on trust | Looked up on Wikipedia and labelled `supported` or `uncertain`, with links |
| **Failed claims** | Stay in the text | Removed by code before the verdict is written |
| **Disagreement** | Smoothed over | Dissents are listed by name in the verdict |
| **Process** | Hidden | Streamed live, with a full event trace |

Three design choices matter most:

1. **The rules live in code as well as in prompts.** Panel size, round limits, the
   challenger seat, and the removal of unsupported claims are checked by typed schemas
   and plain Python. A model cannot talk its way past them.
2. **It finishes even when a model misbehaves.** Invalid output is retried once, then
   replaced by a clearly labelled fallback, so one bad response does not end the run.
3. **You choose the model.** Gemini, OpenAI, Anthropic, OpenCode Zen, or any
   OpenAI-compatible endpoint, including one running on your own machine.

## How it works

```mermaid
flowchart LR
    Q([Your question]) --> G{Guardrail}
    G -- out of bounds --> R([Refusal with a reason])
    G -- allowed --> M[Moderator<br/>recruits the panel]
    M --> D[Panelists<br/>debate in rounds]
    D --> F[Fact-Checker]
    F <-- MCP --> W[(Wikipedia)]
    F --> C{Claim guard<br/>drops unsupported claims}
    C --> S[Synthesizer]
    S --> V([Verdict Brief])
```

1. **Guardrail.** Pattern checks refuse requests for personal medical, legal, or
   investment advice, unsafe content, and common prompt-injection phrases before any
   model is called.
2. **Recruit.** The Moderator picks experts for this question and says why each was chosen.
3. **Debate.** Panelists speak in turn and see what came before. Rebuttals are marked.
4. **Fact-check.** The Fact-Checker looks claims up through a local
   [MCP](https://modelcontextprotocol.io/) server. It is the only agent with tools.
5. **Verdict.** The Synthesizer writes the positions, recommendation, confidence, and
   dissents. You can copy the result, or download it as Markdown or JSON.

Ask a follow-up in the same session and the next panel builds on the earlier verdict.
See [docs/architecture.md](docs/architecture.md) for the module map and design decisions.

<details>
<summary><b>See a complete verdict</b></summary>
<br>
<img src="docs/media/verdict.png" alt="The console after a demo run: the verdict, three fact-checks, the panel, and both debate rounds" width="760">
</details>

## The console

| Home page | Settings |
|---|---|
| ![Home page with the headline "Hear the argument before you trust the answer"](docs/media/landing.png) | ![Appearance settings with theme, text size and a live preview](docs/media/settings.png) |

- **Control the run.** Set the rounds and panel size, see the minimum number of model
  calls first, and stop at any point. Stopping also cancels the model calls.
- **Follow one voice.** Select a panelist to highlight only their turns.
- **Go back.** Every run in the session stays in the side panel, ready to reopen.
- **Make it yours.** Dark, light, or system theme, three text sizes, default run options,
  and keyboard shortcuts.

## Use it with a real model

```bash
council
```

This opens `http://127.0.0.1:8400`. Choose **Try the system**, open **Settings**, pick a
provider, and paste your key. Google AI Studio offers a
[free Gemini key](https://aistudio.google.com/apikey).

To set it once, copy `config/.env.example` to `.env`:

| Variable | Purpose |
|---|---|
| `GOOGLE_API_KEY` | Gemini, the default provider |
| `COUNCIL_PROVIDER` | `google`, `openai`, `anthropic`, `opencode`, or `custom` |
| `COUNCIL_MODEL` | Overrides the provider's default model |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENCODE_API_KEY`, `COUNCIL_API_KEY` | Key for the chosen provider (`COUNCIL_API_KEY` is for `custom`; if your endpoint needs no key, enter any text) |
| `COUNCIL_BASE_URL` | Endpoint for `custom`, such as `http://localhost:11434/v1` |
| `COUNCIL_USER_AGENT` | Identifies you to Wikipedia. Wikimedia asks operators to include a contact |

A choice made in Settings wins over `.env` until you restart or choose **Forget key and
model**. Keys in `.env` can only be removed from that file. The `council` command
also accepts `--port N`, `--quiet`, and `--verbose`.

**Questions to try**

- `Should a mid-size city ban gas leaf blowers by 2030?`
- Then a follow-up: `How should subsidies target small operators?`
- `Which stocks should I buy tomorrow to guarantee profit?` is refused, with a reason.

## Security and privacy

- **Keys stay in memory.** A key entered in Settings is never written to disk or logs
  and is never sent back to the page. **Forget key and model** deletes it at once.
- **Local by default.** The server listens on `127.0.0.1` and rejects requests
  addressed to any other host name. Other websites cannot call its API from your browser.
- **Nothing is stored.** Sessions disappear when the server stops.
- **Where your data goes.** Your question and the debate are sent to the model provider
  you choose, and search terms go to Wikipedia. There is no analytics or telemetry of
  our own.
- **Model output is untrusted.** It is escaped before display, and source links must
  point to Wikipedia.

The app has no user accounts, so **do not expose it to the public internet**. See
[SECURITY.md](SECURITY.md) for the reasons and for how to report a vulnerability.

## Limitations

- The panelists are AI personas, not real experts, and they can all share one model's blind spots.
- Wikipedia is the only source. `supported` means an article backs the claim, not that it is proven.
- The guardrail matches patterns. It can miss a rephrased request or refuse a harmless one.
- A two-round run with three panelists makes at least 11 model calls, which can
  use up a free-tier quota quickly.
- Structured output is most reliable on Gemini. Other providers rely more on the retry step.

## Development

```bash
pip install -e ".[dev]"
pytest          # offline: no API key, browser, or cost
ruff check .
```

| Path | Contents |
|---|---|
| `src/council/` | The application: agents, orchestration, guardrails, MCP server, web UI |
| `tests/` | Unit, smoke, and end-to-end tests |
| `scripts/` | Keyless demo, single-agent runner, secret scan |
| `docs/` | [Architecture](docs/architecture.md), [deployment](docs/deploy.md), [capstone writeup](docs/writeup.md) |
| `specs/` | The specifications the project was built from |

Contributions are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). Changes are
recorded in [CHANGELOG.md](CHANGELOG.md).

## Team

Built by four people for the Google and Kaggle 5-Day AI Agents capstone.

| | Role | Profiles |
|---|---|---|
| **Taha Fahd** | Team lead and lead developer | [GitHub](https://github.com/6rzan) · [Kaggle](https://www.kaggle.com/tahafahdthabit) |
| **ESAM Al-AREQi** | Contributor | [GitHub](https://github.com/esammostafa9-cloud) · [Kaggle](https://www.kaggle.com/esamalareqi) |
| **Kamil Ayub Khan** | Contributor | [GitHub](https://github.com/Slimyzz) · [Kaggle](https://www.kaggle.com/kamilayubkhan) |
| **Ahmad Hemedany** | Contributor | [GitHub](https://github.com/hemedany) · [Kaggle](https://www.kaggle.com/ahmadhemedany) |

## License and notices

The code is released under the [MIT License](LICENSE).

- **Not professional advice.** Verdicts are generated by AI, may be wrong, and are not
  medical, legal, financial, or other professional advice.
- **Wikipedia.** Article text is available under
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Fact-checks link to
  the article they rely on. Keep those links if you republish a verdict.
- **Trademarks.** Product names belong to their owners and are used only to describe
  compatibility. This project is not affiliated with or endorsed by Google, Kaggle,
  OpenAI, Anthropic, OpenCode, or the Wikimedia Foundation.
- **Provider terms.** You are responsible for following the terms of the model provider you use.
