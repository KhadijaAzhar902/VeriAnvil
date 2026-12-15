# Public demo: design and controls

Status: **designed, not built or deployed.** It needs approval of the publication audit first ([PUBLICATION_AUDIT.md](PUBLICATION_AUDIT.md)).

## Approach: a read-only static snapshot
The demo is the real web UI built in "demo mode" and served as static files, reading JSON snapshots recorded from a locally seeded stack (the synthetic samples only). There is no API server, database, worker, Docker socket or secret on the public host.

| Control | How it is met |
|---|---|
| Unrestricted execution disabled | No backend exists in the demo, so nothing can run; execution and evaluation buttons are replaced by a "disabled in the public demo" notice |
| Uploads disabled | The upload control is not rendered; the demo build has no endpoint to post to |
| Paid API calls disabled | No keys, no server, no outbound calls; provider settings show "mock only" |
| Light / Dark / System | Already implemented (`data-theme`, stored in `verianvil.theme`); works unchanged on static hosting |
| Honest labelling | A banner states: snapshot of synthetic data, read-only, research prototype |
| Privacy | No cookies, no analytics, no third-party requests; fonts are self-hosted by Next.js at build time |

## Work remaining (about one working day)
1. Demo flag (`NEXT_PUBLIC_DEMO=1`) in `frontend/lib/api.ts`: `get()` reads `/demo/<path>.json`, all `post` helpers refuse.
2. A snapshot script that records the GET responses of the seeded stack into `frontend/public/demo/`.
3. Static export (`output: "export"`) with `generateStaticParams` for the `[id]` routes, taken from the snapshot.
4. Playwright check of every page in both themes (the existing `scripts/ui_check.py` is reusable).
5. Banner and disabled-control notices.

## Hosting
See the hosting comparison in [PUBLICATION_AUDIT.md](PUBLICATION_AUDIT.md). Recommended: GitHub Pages (or Cloudflare Pages), static only.
