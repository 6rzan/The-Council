# Contributing

Thanks for helping. Bug reports, documentation fixes, and code are all welcome. For a
larger change, please open an issue first so we can agree on the approach.

## Set up

```bash
git clone https://github.com/6rzan/The-Council.git
cd The-Council
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
git config core.hooksPath .githooks
```

The hooks scan staged files for secrets and credit the core team on each commit.

## Before you open a pull request

```bash
pytest
ruff check .
```

- Tests run offline. Add one for every behavior you change.
- To see a change in the browser without an API key, run `council` and choose
  **Run the sample**.
- Keep source files under 500 lines.
- Leave `specs/` as it is. It records how the project was designed.
- Never commit a key. If you do, revoke it at the provider first, then tell us.

Contributions are accepted under the project's [MIT License](LICENSE). Report security
problems through [SECURITY.md](SECURITY.md), not a public issue.
