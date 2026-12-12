# Identifiers that still say "evalforge"

The product was built as EvalForge and renamed VeriAnvil on 2026-12-12. These keep the old name on purpose, because
changing them would break existing installations, stored data or recorded evidence.

| Identifier | Why it stays |
|---|---|
| Compose project `name: evalforge`, volumes `evalforge_pgdata`, `evalforge_packages` | renaming would start with empty volumes |
| Database name and user `evalforge` (defaults and `.env.example`) | existing data directories |
| Sandbox image `evalforge/runtime-py312:1`, its labels and `evalforge.*` container labels | recorded in results; the janitor matches labels |
| Celery task names `evalforge.qc.*`, `evalforge.eval.*`, `evalforge.exec.*`; Redis key prefix | queued messages and leases |
| Report format ids `evalforge.*/1` | API compatibility |
| Sandbox protocol: `@@EVALFORGE_RESULT@@`, `evalforge_plugin.py`, `EVALFORGE_RESULTS`, `/opt/evalforge` | host and image must agree |
| Test variables `EVALFORGE_TEST_PG_URL`, `EVALFORGE_REQUIRE_PG`, `EVALFORGE_E2E_*` | CI configuration |
| `cli/evalforge_cli.py`, `EVALFORGE_API`, `EVALFORGE_TOKEN` | aliases for existing CI scripts |
| `localStorage` key `evalforge.operatorToken` | read once so saved tokens keep working |
| `experiments/`, `samples/`, test fixtures and the allow-lists | hashed evidence; editing them would void results |
| `docs/product/MARKET_RESEARCH.md` section 6 | it is the name-collision research about the old name |

A search for "VeriAnvil" found no existing product or repository of that name on 2026-12-12. That is one web search, not
a trademark clearance.
