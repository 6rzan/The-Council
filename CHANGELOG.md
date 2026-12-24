# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- A built-in sample debate that runs without an API key or a connected model.
- Support for OpenAI, Anthropic, OpenCode Zen, and custom OpenAI-compatible providers.
- A home page at `/`. The console moved to `/console`.
- A redesigned console: run history, a stop button, panelist focus, example questions,
  Markdown export, and a layout for small screens.
- Settings for the model, run defaults, theme, text size, privacy, and shortcuts.
- `DELETE /api/providers/active`, which forgets the key entered in Settings.
- CI for tests, linting, secret scanning, and dependency audits.
- Architecture, contributing, and security documentation.

### Fixed
- Fact-checking. Wikipedia rejected every request because the app did not identify itself.
- Gemini keys entered in Settings, which were accepted but never used.
- Panelist cards, which were never shown because of a duplicate element ID.
- Follow-up questions, which did not receive the earlier verdict.
- The panel-size setting, which was ignored.
- Changing only the model, which required pasting the key again.
- The fact-check server starting on the wrong Python when the virtual environment was not active.
- A logging error on Windows consoles that cannot print `→`.

### Security
- A stored OpenCode key can no longer be sent to another base URL.
- Source links must point to Wikipedia, and quotes are escaped in the page.
- The local server rejects foreign host names, which blocks DNS rebinding.
- Other websites can no longer start runs through the user's browser.
- Every response sets a Content Security Policy that allows only same-origin assets.
- Forgetting a key also clears the copy LiteLLM cached for up to an hour.
- Error details from providers are no longer shown in the page.
- The container runs as a non-root user.
- Updated `mcp` to 1.30.0 and `litellm` to 1.103.1 to clear known advisories.

## [1.1] - 2026-07-03

### Added
- Automatic co-author credit for the team.

## [1.0] - 2026-07-03

### Added
- The first version: panel recruiting, debate, Wikipedia fact-checks, guardrails, and
  the Verdict Brief.
