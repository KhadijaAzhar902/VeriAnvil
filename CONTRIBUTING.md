# Contributing to VeriAnvil

Thanks for your interest. VeriAnvil is an early-stage research prototype for checking whether AI benchmark tasks and their verifiers are sound. Contributions that make claims more honest, evidence more reproducible, or checks more accurate are the most useful.

## Ground rules
- **Evidence over claims.** A new finding needs a reproducible case. Say whether it is a *known-defect reproduction* or a *new discovery*, and what the baseline (for example Harbor oracle plus nop) would have caught.
- **No third-party benchmark data or confidential material.** Use original synthetic tasks. Quote third-party code only in short excerpts with attribution, and only where its licence allows.
- **Safety first.** Never run untrusted task code on your own machine outside the sandbox paths described in [docs/EXECUTION.md](docs/EXECUTION.md) and [docs/product/EXECUTION_SECURITY.md](docs/product/EXECUTION_SECURITY.md). Do not weaken network, resource or allow-list limits to make a test pass.
- **No paid calls by default.** Tests use the deterministic mock provider. Billable providers stay disabled unless explicitly configured.

## Getting set up
See the README quick start. Backend: Python 3.12, `pip install -r requirements.txt -r requirements-dev.txt`, `pytest`. Frontend: Node 22, `npm ci`, then `npx tsc --noEmit`, `npm run lint`, `npm run build`.

## Before you open a pull request
1. Run the backend tests and the frontend checks above; say which you skipped and why (for example live-stack end-to-end tests need the compose stack).
2. Keep changes focused. Add or update tests and the relevant doc.
3. Do not commit `.env`, keys, tokens, machine-specific paths or addresses, or large binaries.
4. Write commit messages in plain language: a short subject, then a sentence or two on why.
5. Legacy names (`evalforge`) are kept on purpose in a few identifiers; see [docs/LEGACY_NAMES.md](docs/LEGACY_NAMES.md) before renaming.

## Reporting problems
Bugs and ideas: open an issue with steps to reproduce. Security issues: follow [SECURITY.md](SECURITY.md), not a public issue.

## Conduct
Be respectful and assume good faith. Criticism of ideas and evidence is welcome; personal attacks are not.

## Licence
By contributing you agree your contribution is released under the project licence (see README, "Licence").
