# Market research: independent benchmark quality assurance

> **Context:** a research note written during an early commercial-validation phase. Statements about competitors and markets reflect sources read at the time and are not product claims. The project is now open source; see [PROJECT_CLOSURE.md](PROJECT_CLOSURE.md) for what the experiments did and did not show.

Research date: 2026-12-12. Scope: market and technical research only; no code was changed, no company was contacted, no paid API was called.

## 0. How to read this document

* **Confirmed** = I (or a delegated fetch agent) read the primary page or paper on 2026-12-12 and the statement is on it.
* **Secondary** = reported by a third-party page or search snippet; the primary source was not read.
* **Unverified** = I could not find or open a source. Absence from my searches is **not** evidence that a product or feature does not exist.
* Fetch agents read pages through a text-extraction proxy. Where a page was truncated, the report below says so, and numbers taken from model-generated summaries of truncated text are marked *(summary)*. Before any number here is quoted externally, re-read the primary source.
* Pages seen only through search snippets are labelled as such.

## 1. The core finding: benchmark defects are large, public and now well documented

| ID | Source | Date | Confirmed content |
|---|---|---|---|
| E1 | OpenAI, "Why we no longer evaluate SWE-bench Verified" <https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/> | 2026-02-23 | Audit of 138 Verified problems that o3 did not solve consistently in 64 runs, each reviewed by at least six engineers. 59.4% had material test-design and/or description problems: narrow tests 35.5%, wide tests 18.8%, other 5.1%. Contamination red-teaming showed frontier models could reproduce gold patches. OpenAI stopped reporting Verified. Notes that catching this "took multiple extensive human labeling campaigns". No tooling released (not found on the page). |
| E2 | OpenAI, "Separating signal from noise in coding evaluations" <https://openai.com/index/separating-signal-from-noise-coding-evaluations/> | 2026-07-08 | Audit of the 731-task SWE-Bench Pro public split: automated filter flagged 286; agent-assisted pipeline flagged 200 (27.4%); a five-reviewer human campaign flagged 249 (34.1%); category agreement 74% where both flagged. Categories: overly strict tests, underspecified prompts, low-coverage tests, misleading prompts. Estimate "~30% broken"; earlier Pro recommendation retracted. Agent investigators could run tests; no public release mentioned. |
| E3 | Zapier AutomationBench issues #24, #29, #42 <https://github.com/zapier/AutomationBench/issues/29> | 2026 | *Search snippets only, pages not opened.* #29: checks in 115 public tasks reject correct work, with a stacked-PR fix proposal. #42: 26 tasks with equivalent-expression concerns, 52 with hidden/unclear requirements, labelled candidate findings. |
| E4 | "Amazon finds defects in 40% of AutomationBench test tasks" (aimatter.in) <https://aimatter.in/2026/12/10/amazon-finds-defects-in-40-of-automationbench-test-tasks/> | 2026-12-10 | **Secondary only.** Claims Amazon audited 600 public tasks and found ~40% defective, mostly in instructions and checks. I did **not** locate or read the Amazon primary source, so the headline "Amazon Science AutomationBench audit" is **unconfirmed** as to its authorship, method and numbers. A Prime Intellect audit of three benchmarks is also reported secondarily (alphasignal.ai, superpowerdaily.com). |
| E5 | Epoch AI benchmark reviews <https://epoch.ai/benchmarks> (read 2026-12-12) | activity item dated 2026-11-23 | Epoch publishes benchmark reviews with verdicts ("Verified"/"Flawed"/insufficient information): "Four new benchmark reviews: 1 Verified and 3 Flawed. Another 4 lacked enough information." Methodology page not read. |
| E6 | "Establishing Best Practices for Building Rigorous Agentic Benchmarks" (ABC), arXiv 2507.02825, NeurIPS 2025 D&B <https://arxiv.org/abs/2507.02825> | 2025 | *Abstract level only.* Checklist for task and outcome validity; reports issues in SWE-bench-Verified (insufficient tests) and tau-bench (empty responses counted as success); applying it to CVE-Bench cut overestimation by 33 points. |

**Conclusion (supported, narrower than first written):** OpenAI's audit of the SWE-Bench Pro public split (E2) estimates about 30% broken tasks. E1's 59.4% is **not** a benchmark-wide rate: it is the share of 138 tasks selected because a strong model kept failing them, which enriches for defects. E5 and E3 show further defects exist but give no comparable rate (E3 was read only as search snippets). The evidence supports that defects are material on the audited benchmarks, with *overly strict tests* (rejecting valid alternative solutions), *under-specification*, and *low test coverage* as the dominant classes. The problem is real and recognised.

**Note that E1/E2 were done by human campaigns plus in-house agents and the tooling was not released.** This is evidence that labs build such tooling internally, which is a risk to a vendor selling to labs (see COMPETITIVE_ANALYSIS.md).

## 2. Research tools that automate benchmark auditing

| ID | Tool / paper | Date | Confirmed facts |
|---|---|---|---|
| E7 | **Auto Benchmark Audit (ABA)**, Wang et al. (Duke, Together AI, Stanford), arXiv 2605.26079 <https://arxiv.org/abs/2605.26079>; site <https://autobenchaudit.com/>; code link in paper header <https://github.com/IsThatYou/auto-bench-audit> (licence checked 2026-12-12 via the GitHub API: MIT; README read) | 2026-05-25 (v1) | Agentic auditor (Claude Code with Opus 4.7) taking a benchmark name and URL. Findings carry category (Instruction / Environment / Evaluation), severity 0-2, file evidence, suggested fix. Static mode and optional trajectory mode. 168 benchmarks, 34,285 tasks, 25.7% with a major issue, 15.1% with only minor. Manual review: strict precision 73% / partial 91% (n=56 major findings) *(summary)*. Recall on Terminal-Bench 2 maintainers' fix PR #53: 14/21 strict (66.7%) *(summary)*. About $0.60 per task *(summary)*. Static and trajectory modes agree on only 29-63% of max-severity findings *(summary)*. Describes itself as a research project; no pricing or signup seen. No mutation testing, alternative-solution generation or attack generation found in the parts read. |
| E8 | **BenchGuard**, Tu et al. (UW, Phylo, Genentech), arXiv 2604.24955, COLM 2026 camera-ready <https://arxiv.org/abs/2604.24955>; repo link in paper <https://github.com/XinmingTu/BenchGuard> (licence checked 2026-12-12: Apache-2.0; README read. It now also ships agent skills with an opt-in `--allow-exec` that runs exploit sketches in Docker, and `eval/` tooling for recall **and precision**, so the paper's limits no longer describe the current tool) | 2026-04-27 (v1), 2026-10-02 (v2) | Cross-verifies instruction, reference solution, evaluation script and environment config with structured LLM protocols and deterministic checks, for human-in-the-loop review. Accepts **Harbor-compatible** task format. 12 author-confirmed ScienceAgentBench issues; 83.3% of 24 expert-identified BIXBench Verified-50 issues matched with a five-model union *(summary)*. **Reports recall only; states precision is not measured.** Under $15 for 50 tasks. Research framework, not a service. Code/prompt release timing is inconsistent within the paper. |
| E9 | **VerifierBench / Verifier4Verifier (V4V)**, Yin et al. (UPenn, Berkeley, others), arXiv 2610.28679 <https://arxiv.org/abs/2610.28679> | 2026-10-19 | A **benchmark for agent-generated verifiers**, not an auditing product. 222 tasks from six agent benchmarks (BFCL v4, ACEBench, tau2-bench, AppWorld, AgentDojo, SWE-bench Verified), 4,993 hidden test cases including 1,344 valid variants, 2,629 ordinary errors, 798 attacks. V4V = six screening checks on its own data: replay, repeatability, provenance, input-label consistency, trivial baselines, and **mutation testing (1,410 task-operator configurations, all detected)**. 19 models scored 10.6-62.1 normalised balanced accuracy. Apache-2.0 scripts, upstream content keeps source terms. Not a precision/recall study of an auditor. Directly relevant as a **method catalogue** for verifier stress tests and as an evaluation corpus. |
| E10 | **BenchProofer** (Amazon Science blog) <https://www.amazon.science/blog/benchproofer-formally-verified-coding-benchmarks-on-demand> | unknown | **Unverified.** A search snippet described an open-source formal-verification tool that audits coding benchmarks and flagged "nearly one in three" test-passing patches for behaviour differing from the reference. The page failed to load twice (connection reset) and a second search found nothing; I cannot confirm it exists as described. Recheck before relying on it. |

**Conclusion (supported):** automated, LLM-driven benchmark auditing with evidence-cited findings already exists in open research form (E7, E8). The *method gaps* visible in what I read: neither E7 nor E8 is described as generating alternative-correct solutions or mutating verifiers (E9 does mutation on its own corpus); precision is reported by only one of them (E7) on small samples; none is described as a delivery workflow (reviewer assignment, remediation tracking, customer reports). These are statements about the parts I read, not about the full papers or code.

## 3. Harbor and Terminal-Bench (infrastructure and standards)

All confirmed from <https://docs.harborframework.com/> pages and the Terminal-Bench repo, read 2026-12-12, Apache-2.0 for both.

* **Task format** (E11): `instruction.md`, `task.toml`, `environment/` (Dockerfile or compose), `solution/` (e.g. `solve.sh`), `tests/` (`test.sh`). Reward is written by the task's own verifier to `/logs/verifier/reward.txt` or `reward.json`. LLM-as-judge is allowed inside tests. `task.toml` fields include verifier/agent/environment timeouts, `network_mode`, resources, healthchecks, multi-step `[[steps]]`. Docs: <https://docs.harborframework.com/tasks/overview>, `/tasks/verifier`, `/tasks/configuration`.
* **`harbor run`** executes tasks against agents (including `oracle` and `nop` agents), supports many sandboxes (Docker local; Daytona, Modal, others), concurrency, `-k` attempts, dataset registry (Harbor Hub), adapters for third-party benchmarks (`harbor datasets list`).
* **`harbor lint`** (E12, <https://docs.harborframework.com/tasks/lint>): static, offline, no API keys, rules include `shared-verifier`, `unpinned-python-dependency`, `verifier-runtime-install`, `verifier-network-download`, `agent-image-test-leak`, compose-privilege rules; `--json` and `--output-format github`; custom Python rules per dataset. **`harbor check`** is an LLM rubric review (default agent Claude); its default rubric (read in the repo) includes `behavior_in_task_description`, `behavior_in_tests`, `anti_cheating_measures` and `pinned_dependencies`, so it targets under-specification and test gaps. It was **not run** (needs a paid model). `harbor analyze` was not examined. I found no `harbor validate` command.
* **Terminal-Bench's own QA pipeline** (E13, `docs/TASK_REVIEW_AUTOMATION.md` in the terminal-bench repo, first ~39.9k of 61k characters read): automatic lint on PR; maintainer-triggered validation (Docker build, oracle must score 1.0, nop must score 0.0, CTRF report check); an LLM implementation-rubric review; agent trials; cheat trials; regrade; trajectory analysis with six checks (specification, reward hacking, difficulty crux, near misses, refusals, low timeout). Task guideline: "Re-running the verifier hundreds of times should show no failures."

**Implication:** the *features* oracle/nop validation, static lint, LLM rubric review, cheat trials and trajectory analysis are **already provided free and open-source inside the dominant terminal-agent benchmark ecosystem** for Harbor-format tasks. Whether Harbor also covers verifier mutation or alternative-solution generation I could not confirm; the pages I read did not mention them.

## 4. General evaluation platforms

Read on 2026-12-12 from the vendors' own pages (no page showed a publication date). Prices change; re-check before use.

| Product | Public pricing read | Eval features stated | Audits the benchmark/dataset/verifier itself? |
|---|---|---|---|
| Braintrust <https://www.braintrust.dev/pricing>, docs <https://docs.braintrust.dev/> | Starter $0; Pro $249/month; Enterprise custom | Versioned datasets, autoevals, LLM-judge and code scorers, online scoring, GitHub Action `eval-action` with `fail_on_regression` | **Not stated.** Advice to calibrate LLM scorers against human spot checks. A linked skills repo on "validating scorers" was not fetched. |
| LangSmith <https://www.langchain.com/pricing>, <https://www.langchain.com/langsmith/evaluation> | Developer $0/seat; Plus $39/seat/month; Enterprise custom; usage billed in LSUs | Offline/online evals, annotation queues, LLM judge, pytest/Vitest/GitHub thresholds | **Not stated** for datasets; judge calibration with human review. |
| Langfuse <https://langfuse.com/pricing>, <https://langfuse.com/docs> | Hobby free; Core $29; Pro $199; Enterprise $2,499/month; usage-based overage | Datasets, experiments, LLM judge, code evaluators, annotation queues; open-source and self-hostable (licence not stated on pages read) | **Not stated** for datasets; judge calibration guidance. |

**Conclusion (supported, scoped):** none of the three pages I read describe auditing a dataset's or verifier's *correctness*. These products are the commodity layer for run tracking, scoring, regression CI and trace analytics, which is what VeriAnvil Phases 4-5 re-implemented. I did not review their changelogs or private roadmaps.

## 5. Services and companies in the adjacent market

| Name | What was verifiable | Status |
|---|---|---|
| Patronus AI <https://www.patronus.ai/benchmarks> | Calls itself a behavioural research lab for AI with RL environments. Lists "Envil: a human-aligned taxonomy and benchmark for auditing agentic RL environments" (1,071 weaknesses, 524 human-verified, 336 tasks, 64 benchmarks per the page). Envil page not opened. | Closest commercial-lab signal to auditing RL environments. Product/service terms unknown. |
| Epoch AI <https://epoch.ai/benchmarks> | Publishes benchmark reviews (E5). | Research organisation; scope and capacity unknown. |
| Scale AI, Surge AI | Run private benchmarks/leaderboards and expert workforces. No dedicated audit product found on homepages read. | Likely have internal QA; not verified. |
| Two further names supplied to us | No reliable primary source was found for either. | **Excluded from all analysis.** |
| Mercor | Page blocked (HTTP 403). | Not read. |

A broader sweep of data-vendor QA tools and "benchmark audit" startups was **not** completed. Treat the competitor list as incomplete.

## 6. Name conflicts for "EvalForge" (not renaming yet)

Confirmed on 2026-12-12 via GitHub search, the npm registry JSON, crates.io API and direct fetches (PyPI and USPTO/WIPO/EUIPO could **not** be checked):

* npm package **`evalforge`** exists: "Framework-agnostic LLM agent evaluation harness", MIT, versions 0.2.1 (2026-03-25) to 1.0.0 (2026-04-11), individual maintainer; repo `heManKuMAR6/evalforge`. The name is taken on npm.
* GitHub **`jsdhwfmax/EvalForge`**: "Evaluator-neutral AI evaluation evidence, baseline regression gates, and JSON, JUnit, and SARIF reports for CI", Python, 193 stars at crawl time. It overlaps our Phase 5 positioning, so confusion is likely.
* At least ten more GitHub repositories use the name (e.g. `wandb/evalForge`, `Nhaked-try/evalforge`, `CodeBase-X1/EvalForge`; 368 search results total, only page 1 read).
* **evalforge.ai** hosts an "eval-forge" dashboard for EvalCore run reports; evalforge.com redirects to a for-sale page; evalforge.dev is parked.
* No trademark search was performed.

**Conclusion:** the name is crowded in exactly our category; searchability, package names and any trademark clearance are real risks. Recommend a naming decision **before any public release** (not now), with a proper trademark search by counsel.

## 7. Evidence gaps that matter

1. ABA and BenchGuard: licences and READMEs checked, source not reviewed. BenchGuard's README lists rejection of valid solutions and acceptance of shortcuts as targets.
2. Harbor `check` rubric read but not run; `analyze` not examined.
3. Amazon AutomationBench audit primary source not located; BenchProofer unverified. Neither is relied on.
4. BenchGuard's skills and ABA have not been run by us; their detection quality relative to ours is unmeasured.
5. No customer evidence of any kind: demand, budgets and buying process are untested (see PRODUCT_STRATEGY.md).
