# Security policy

## Supported versions

Fixes are made on the `main` branch. Older tags do not receive updates.

## Report a vulnerability

Please do not open a public issue. Use
[**Report a vulnerability**](https://github.com/6rzan/The-Council/security/advisories/new)
on the Security tab. If that form is unavailable, open an issue asking for a private
contact, without any details of the problem.

Include what an attacker could do, the steps to reproduce it, and the commit you tested.
Never include a real API key.

## Deployment assumption

The Council is a single-user app for your own machine. It has no accounts, and one
provider configuration is shared by everyone who can reach the server. Anyone with
access could:

- spend your model quota,
- replace the active provider or key for everyone, or
- make the server send requests to an address they choose, through the `custom` provider.

If you deploy it, keep it behind authentication. [docs/deploy.md](docs/deploy.md) does
this by default.

## Protections in place

- The local launcher binds to `127.0.0.1` and rejects foreign `Host` headers.
- API requests that a browser marks as coming from another site are refused.
- A Content Security Policy limits pages to same-origin assets and forbids framing.
- Keys are held in memory, excluded from serialized output, and never returned by the API.
- Forgetting a key in Settings removes it from memory, including cached clients. A run
  already in progress keeps its copy until it ends. Keys set in the environment stay there.
- A key set in the environment cannot be redirected to another base URL, except the one
  for `custom`, whose purpose is a user-chosen endpoint.
- Model output is escaped before display. Source links must point to `wikipedia.org`.
- The MCP child process is not passed any API keys.
- CI runs the tests, a secret scan of the full history, and a dependency audit.

## Known advisories

`google-adk` 2.3.0 requires `opentelemetry-api` 1.42.1 or older, which is affected by
CVE-2026-114603 and CVE-2026-126360. Both concern parsing inbound trace headers, which
this app does not do. CI ignores these two by ID. Remove the exceptions when ADK is upgraded.
