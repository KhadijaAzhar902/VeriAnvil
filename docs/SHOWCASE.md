# Showcase

Ready-to-use text. Nothing here has been posted anywhere. Edit it into your own voice before publishing.

- **GitHub:** https://github.com/KhadijaAzhar902/VeriAnvil
- **Live demo:** https://khadijaazhar902.github.io/VeriAnvil/

## LinkedIn launch post

> What if the benchmark is the thing that's wrong?
>
> AI models are ranked by benchmark scores, and those scores are only as good as the tests behind them. I built VeriAnvil, an open-source platform that tests the tests.
>
> It ingests benchmark packages, runs 53 static quality rules, validates verifiers in network-less Docker sandboxes, compares model evaluations and gates regressions.
>
> Then I asked the harder question: does it find defects that others miss? On real Terminal-Bench tasks, targeted probes reproduced 8 verifier gaps the maintainers had already fixed. New defects found: 0. My stop criterion was five, so I closed the product idea and published the evidence, including what didn't work.
>
> That decision is the part I'm proudest of.
>
> Try the read-only demo (synthetic data): https://khadijaazhar902.github.io/VeriAnvil/
> Code (Apache-2.0): https://github.com/KhadijaAzhar902/VeriAnvil
>
> Built with AI coding assistance; the direction, constraints and go/no-go decisions were mine.
>
> #AIEvaluation #LLM #Benchmarks #OpenSource #Python #TypeScript

## LinkedIn Featured description

VeriAnvil: open-source AI benchmark integrity and evaluation platform (FastAPI, Next.js, PostgreSQL, Celery, Docker). Interactive demo with synthetic data, plus an honest write-up of what the verifier research did and did not find.

## CV bullet points

- Built an open-source AI benchmark integrity platform (FastAPI, PostgreSQL, Celery, Next.js) with hardened package ingestion, 53 evidence-producing quality rules, regression comparison and quality gates, covered by automated tests and CI.
- Designed layered isolation for running benchmark code: allow-listed fixtures in network-less, resource-capped containers, and a disposable VM with verified network blocking for third-party tasks.
- Ran a controlled verifier study on Terminal-Bench 4.0 and 4.1 with a pre-set stop rule; reproduced 8 already-fixed verifier gaps, found no new ones, and ended the product thesis on that evidence.

## Portfolio project description

**VeriAnvil: testing the tests behind AI benchmarks**

*Problem.* A lenient verifier inflates model scores; a strict one punishes correct solutions; a broken task measures nothing.

*What I built.* A platform that ingests versioned benchmark packages, checks them with static rules, validates oracle and negative-control behaviour in sandboxes, evaluates models (a deterministic mock provider by default), tracks regressions and applies quality gates. It has a web UI with light, dark and system themes, a CLI and a REST API.

*Engineering.* Modular FastAPI backend with three worker roles, atomic run claiming and idempotent jobs, Redis resource leases, a Docker API proxy reachable only by the execution worker, Alembic migrations, Prometheus metrics. The public demo is a static export fed by recorded snapshots, so it has no server to attack.

*Research.* Three experiments, ending with real Terminal-Bench tasks judged by both old and repaired verifiers. Generic mutation found no real defects (0 of 12 survivors). Probes written from the change logs reproduced 8 known gaps. That is recall of known fixes, not discovery.

*Outcome.* A working prototype, reusable isolation and judging tools, and a documented decision not to pursue a product without evidence of new findings.

## Explaining it in an interview

"Benchmarks have tests, and those tests can be wrong. I built a platform that checks packages statically and at runtime. To see whether my verifier checks added anything, I compared them with the simple baseline of running the correct solution and doing nothing. The trick for judging was to run the same wrong answer through an old verifier and the maintainers' repaired one. I could reproduce known fixes with targeted probes but found nothing new, so I stopped. I used AI coding assistance and I can walk through the design decisions and their trade-offs."

Be ready for: why Docker alone is not a security boundary; why the probes are not evidence of discovery; why a static demo; what you would need to reopen the research ([PROJECT_CLOSURE.md](product/PROJECT_CLOSURE.md)).

## Suggested LinkedIn carousel

| # | Image (`docs/screenshots/`) | Caption |
|---|---|---|
| 1 | `demo-landing.png` | Test the tests |
| 2 | `demo-dashboard-dark.png` | Verdicts and findings at a glance |
| 3 | `demo-execution-dark.png` | Sandboxed oracle and control runs |
| 4 | `demo-evaluation.png` | Model comparison (simulated data) |
| 5 | `demo-regression.png` | Regression detection |
| 6 | `demo-research-dark.png` | What the research actually showed |
