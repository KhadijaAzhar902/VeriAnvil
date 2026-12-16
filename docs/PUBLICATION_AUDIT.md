# Publication audit (before making the repository public)

Date: 2026-12-15. Status: **approved by the maintainer on 2026-12-16** for publication; see section 8 for how each item was closed. Sections 1 to 7 describe the state at audit time.
Method: scripted scans of every commit on every ref (`git log --all -p`, 36 commits), plus review of the files tracked at HEAD, dependency metadata and the experiment evidence. The scan is pattern-based, so it is strong on tokens and keys and weaker on free-text confidential content; that was checked by reading the strategy documents' headers and grepping for sensitive terms.

## 1. Git history

| Check | Result |
|---|---|
| Commits / refs | 36 commits. `main` and `verifier-audit` are on the remote (`verifier-audit` is fully merged: 0 commits ahead). Local-only branch `backup/pre-attribution-cleanup` is **not** on the remote; do not `git push --all` |
| Tokens and keys (GitHub, AWS, OpenAI-style, Slack, Google, PEM) | None. One hit: `AKIAIOSFODNN7EXAMPLE`, AWS's published documentation example key, used deliberately in a synthetic test fixture to test secret detection |
| `.env` files | Only `.env.example` (placeholders; CI uses a labelled `ci-only-password`) |
| Author identities | `KhadijaAzhar902` GitHub noreply address (24 commits) and a local placeholder `EvalForge Dev <dev@evalforge.local>` (12 commits). No personal email or real name appears in commits. Both identities are legitimate attribution and are kept |
| Personal information in content | No personal email, laptop name or user-profile paths found in any revision |
| Machine-specific information | The home LAN address a private 192.168.x.x address (RFC 1918 range) appears in 4 evidence files in recent history; the local VM path `D:\verianvil-vm` appears in 3 docs/scripts. Low risk (not routable, no credential). **Redacted at HEAD in this change**; it remains in earlier revisions because history is not rewritten |
| Confidential or former-employer material | None found. Docs state the rule explicitly (`VALIDATION_PLAN.md`). Test fixtures state they are original and synthetic |
| Large or binary blobs | Screenshots (4 PNG, under 130 KB each) and 16 small synthetic sample ZIPs. No disk images, keys or VM artifacts are tracked. The VM folder is outside the repo |

**Residual exposure if published as is:** the LAN address and local path in old revisions, the placeholder author address, and the commercial-phase research notes (see 3). None is a credential. If you want them gone from history, that needs a history rewrite, which I have not done and would only do on your instruction.

## 2. Changes made in this milestone (reversible, no history rewrite)
- Redacted the LAN address in the committed isolation evidence (`<host-lan-ip>`).
- Untracked `.claude/settings.json` (local assistant settings) and ignored `.claude/`; the file stays on your disk.
- Added a context banner to four commercial-phase notes (`MARKET_RESEARCH`, `COMPETITIVE_ANALYSIS`, `PRODUCT_STRATEGY`, `VALIDATION_PLAN`) so they are not read as product claims.
- Added `CONTRIBUTING.md`, `SECURITY.md`, `docs/DEMO.md`; restructured the README (screenshots, Mermaid architecture, capabilities, honest findings, licence status).

## 3. Decisions for you
1. **Strategy documents.** Keep the four research notes public (with banners), or move them out of the tree. They contain competitor comparisons and pricing speculation. They stay in history either way.
2. **Machine-specific defaults.** `experiments/diff3/vm.py` defaults to `D:/verianvil-vm`; overridable with `VERIANVIL_VM`. Left as is to preserve behaviour.
3. **Stale doc.** `docs/ARCHITECTURE.md` has garbled arrow characters and says the sandbox is "not yet implemented". It predates Phase 3. Recommend a refresh before publishing; not done here to keep scope small.
4. **History cleanliness.** Accept the residual exposure above, or authorise a rewrite (not recommended: it breaks the existing commit hashes referenced in the docs and the attribution record).

## 4. Redistribution and licences

| Item | Licence | Redistributed in the repo? | Note |
|---|---|---|---|
| Backend: fastapi, SQLAlchemy, alembic, pydantic-settings, redis-py, PyYAML, pytest | MIT | No (installed by users) | |
| uvicorn, celery, kombu, httpx | BSD-3-Clause | No | |
| python-multipart, docker SDK, prometheus-client | Apache-2.0 (prometheus also BSD-2) | No | |
| psycopg 3 | **LGPL-3.0** | No | Used unmodified as a dependency; fine. If you ever ship a container image that bundles it, include the LGPL notice |
| Frontend (from `package-lock.json`, 400-odd packages) | MIT 315, ISC 13, Apache-2.0 32, BSD 9, MPL-2.0 13 (lightningcss, axe-core), LGPL-3.0 10 (optional `sharp-libvips` binaries), BlueOak 3, 0BSD 2, CC-BY-4.0 1 (caniuse-lite data), CC0 1, Python-2.0 1 | Lock file only | No strong copyleft in the shipped app. MPL-2.0 is file-level and unmodified. Attribution for caniuse-lite data is kept by the package |
| Geist fonts (`next/font/google`) | SIL OFL 1.1 | Fetched at build, self-hosted by Next.js | Allowed; no runtime request to a font CDN |
| Terminal-Bench / Harbor | Apache-2.0 | Short excerpts only: diffs and candidate ids in `experiments/diff3/results/survivors.json`, and task names in docs. The full task bundle is **not** in the repo (it is in the VM folder) | Needs a NOTICE line crediting `harbor-framework/terminal-bench`, and a "not affiliated" statement |
| Sample packages, fixtures, experiment tasks (`samples/`, `experiments/diff1`, `diff2`) | Original, written for this project | Yes | |
| Screenshots | Own UI, synthetic data | Yes | |

Not independently re-verified online in this pass: licence strings come from local package metadata and the lock file. Run a licence scanner in CI before a first release.

## 5. Licence recommendation: **Apache-2.0**

| | MIT | Apache-2.0 |
|---|---|---|
| Simplicity | Very short | Longer, standard |
| Patent grant | None | Explicit, from contributors and the author |
| Trademark | Silent | Says the licence grants no trademark rights (protects the VeriAnvil name) |
| Attribution | Keep the notice | Keep notice, state changes, honour a NOTICE file |
| Fit here | Fine | Matches Terminal-Bench and Harbor (Apache-2.0), simplifies mixing their excerpts and ecosystem contributions |
| Dependency compatibility | Yes | Yes (LGPL and MPL deps are used, not incorporated) |

Recommendation: Apache-2.0, with a short `NOTICE` crediting Terminal-Bench. I have **not** added a `LICENSE` file; that is your legal choice. On approval I will add `LICENSE`, `NOTICE`, and the SPDX line in the README. Also check that you hold the rights to everything committed (it was written for this project).

## 6. Free hosting options for the demo (zero recurring cost)
Based on my knowledge of these services' terms; **I did not re-check them live**, and free tiers change. Confirm before committing.

| Option | Fits | Cost risk | Main caveat |
|---|---|---|---|
| **GitHub Pages** (static) | Yes | None; free for public repos | Static only; soft size and bandwidth limits |
| **Cloudflare Pages** (static) | Yes | None on the free plan | Account needed; build limits |
| Netlify / Vercel free | Yes | Free tiers have usage caps; Vercel Hobby is for non-commercial use | Possible overage or terms friction |
| Hugging Face Spaces (free CPU, Docker) | Only for a live read-only backend | None; sleeps when idle | Public by design; resource-limited; more attack surface |
| Render / Fly.io / Railway / Koyeb free tiers | Live backend | Cards, expiring databases or sleeping services | Not reliably zero-cost; Celery and Postgres do not fit well |
| Oracle Cloud always-free VM | Live backend | Needs a card; account risk | You operate and patch it |

**Recommendation:** a read-only static snapshot on GitHub Pages (or Cloudflare Pages as the fallback). It has no server to attack, no secrets, no execution, no uploads and no paid calls by construction. Design and remaining work (about a day): [DEMO.md](DEMO.md).

## 7. Checklist before flipping to public (needs your approval)
- [ ] You approve section 3 decisions and the licence.
- [ ] Add `LICENSE` and `NOTICE`; add "not affiliated with Harbor or Terminal-Bench" wording.
- [ ] Refresh `docs/ARCHITECTURE.md`.
- [ ] Run the full test suite and CI once on the final commit.
- [ ] After going public: enable private vulnerability reporting, secret scanning and Dependabot; set repo description and topics.
- [ ] Only then build and deploy the static demo.

## 8. Release record (2026-12-16)
- Maintainer decisions: keep the four research notes with banners; accept the address and path in old commits; no history rewrite; Apache-2.0.
- Added `LICENSE` (official text), `NOTICE`, the Terminal-Bench canary note beside the excerpts, and a rewritten `docs/ARCHITECTURE.md` (it had corrupted characters).
- Demo built and checked: 72 page renders and 17 interaction checks with no problems; no requests to other hosts; the bundle and snapshots contain no tokens, passwords, keys, IP addresses or user paths.
- Local end-to-end suite against a fresh stack: 12 passed.
- GitHub Pages terms checked on 2026-12-16 (1 GB site, 100 GB per month soft bandwidth; not for commercial SaaS).
- `backup/pre-attribution-cleanup` stays local and was not pushed.
- Published 2026-12-16: repository made public and demo deployed. Both return HTTP 200 without authentication; the live demo passed the same 72 renders and 17 interaction checks. Private vulnerability reporting and Dependabot alerts are enabled.
