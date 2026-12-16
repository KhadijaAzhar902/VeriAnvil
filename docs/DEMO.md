# Public demo

Live: <https://khadijaazhar902.github.io/VeriAnvil/>

A static export of the real web UI (`NEXT_PUBLIC_DEMO=1`) reading JSON snapshots in `frontend/public/demo/`, recorded from a local stack driven with the original synthetic samples and the mock model provider. No API server, database, worker, Docker socket or secret is on the public host.

| Control | How it is met |
|---|---|
| Execution and administration | No backend exists; the client's POST helpers refuse, and token fields are replaced by a read-only notice |
| Uploads | The upload control is not rendered |
| Paid API calls | No keys, no server, no outbound requests (checked by Playwright: no third-party requests) |
| Themes | Light, Dark and System |
| Labelling | Banner on every page; mock results badged; real research on its own page |
| Privacy | No cookies or analytics of our own; theme and sidebar choice stay in the browser. GitHub Pages keeps its own server logs |

## Rebuild
```bash
# 1. record fresh data from a clean local stack (needs OPERATOR_TOKEN in .env)
docker compose -p vademo up -d --build
python scripts/demo_data.py
docker compose -p vademo down -v      # removes only this scratch project's volumes
# 2. build
cd frontend
NEXT_PUBLIC_DEMO=1 NEXT_PUBLIC_BASE_PATH=/VeriAnvil npm run build   # output in out/
# 3. check (serve out/ under /VeriAnvil first)
python scripts/demo_check.py http://127.0.0.1:8765/VeriAnvil docs/screenshots
```
`.github/workflows/pages.yml` builds and publishes it on pushes to `main` that touch the frontend.

## Differences from the local platform
- Some filter combinations (for example analytics by provider or date) are not in the snapshot and say so.
- Timestamps and measurements are those of the recording.
