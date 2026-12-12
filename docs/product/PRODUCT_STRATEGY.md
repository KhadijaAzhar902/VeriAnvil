# Product strategy: independent benchmark quality assurance

Date: 2026-12-12. Evidence IDs refer to [MARKET_RESEARCH.md](MARKET_RESEARCH.md). Every statement about demand or willingness to pay is a **hypothesis**; no customer has been contacted.

## 1. Recommendation: PIVOT (narrow), conditional on validation

Not a clean GO, not RECONSIDER.

**Why not GO as currently built.** The parts of EvalForge that are most complete (model-run evaluation, regression, analytics, dashboards) sit in a crowded, well-funded commodity layer (Braintrust, LangSmith, Langfuse, Harbor), and our name collides with an existing repo that markets the same regression-gate idea. LLM-driven static benchmark audits are already available as open research code at about $0.60 per task or less (E7, E8). Competing on those fronts has no evidenced edge.

**Why not RECONSIDER.** The underlying problem is large and independently documented: 59.4% of a deliberately failure-enriched sample of 138 SWE-bench Verified items (E1, not a benchmark-wide rate), an estimated ~30% of SWE-Bench Pro (E2), Epoch "Flawed" verdicts (E5), and open maintainer reports on AutomationBench (E3). The defect classes (overly strict tests that reject valid alternative solutions; under-specification; low test coverage) are *behavioural properties of verifiers*, which static reading finds imperfectly and execution can test. Our codebase already has an execution-backed, reproducibility-aware validation core and a strict evidence model. Whether that is distinctive is unproven: see [EXPERIMENT_1.md](EXPERIMENT_1.md).

**The pivot:** stop positioning as "an AI evaluation platform" and become **a verifier-centric audit tool for datasets of tasks**: execution-backed stress tests of the verifier, alternative-solution validation, reproducible defect evidence, batch audit, and a reviewer/remediation workflow producing a pre-delivery report. Run it **where the customer's data lives** (CLI/CI action) and **interoperate with Harbor** rather than replace it.

**Key uncertainties that could flip this to RECONSIDER** (all untested):
1. Execution-based checks may not find meaningfully more defects than open LLM audits (H1, H2).
2. Buyers may not exist beyond labs that build in-house, or may not pay (H3).
3. Safe execution of customer-supplied code may cost more than the value (barrier in COMPETITIVE_ANALYSIS §7).
4. The name and brand collision.

The decision rule is in VALIDATION_PLAN §9: continue only if the experiments clear the stated bars; otherwise stop or fall back to a smaller open-source utility.

## 2. Positioning

> "Before you deliver or train on a benchmark, prove its verifiers work: we run them, break them, and attack them, and hand you reproducible evidence."

Differentiated claims we may legitimately make **only after** validation: incremental defects beyond (Harbor lint + oracle/nop + an open LLM auditor); reproducible evidence per finding (re-runnable); quantified false-positive rate on a labelled corpus.

Claims we must **not** make now: "more accurate than ABA/BenchGuard", "competitors lack X", or any market-size claim. I have no measurements of either.

## 3. Product principles

1. **Evidence over opinion**: every finding is `confirmed` (objectively reproducible: a test passed on a mutant, a valid alternative was rejected, a flaky digest) or `heuristic` (LLM/static suspicion). Never mix them in a single score. (Reuses the existing confirmed/heuristic model.)
2. **Inconclusive is a first-class outcome**; missing data or infrastructure errors are never a pass (already enforced).
3. **Interoperate, don't replace**: import Harbor tasks, export SARIF/JSON, run in the customer's CI.
4. **Customer-hosted execution first**; hosted SaaS only after isolation and procurement work.
5. **Measure ourselves**: ship precision/recall numbers on public corpora, with the corpus and scripts published.

## 4. Feasibility and value of each proposed capability

Feasibility is engineering effort on the existing codebase; value is relative, from the evidence, not from customers.

| Capability | Feasibility | Evidence of value | Key risk | Verdict |
|---|---|---|---|---|
| **Verifier mutation and stress testing** (mutate reference solution, run verifier; surviving mutants = weak tests; also verifier-side attacks such as always-accept outputs) | Medium. Extends oracle/negative-control machinery. Python operators are straightforward (AST mutations); other languages are costly. The V4V method catalogue (E9: replay, repeatability, trivial baselines, mutation) gives a ready design. | Targets E1/E2 "low-coverage tests" and weak verifiers; E9 evaluates it only on its own corpus. | Equivalent mutants (false "weak test" alarms); cost of many runs. | **High priority; test H1.** |
| **Alternative-correct-solution validation** (generate or collect semantically equivalent solutions; verifier must accept them) | Medium-hard. Needs generated variants, validated by differential testing, plus the original tests; can use a deterministic transform catalogue first (rename, reorder, equivalent idioms) before LLM generation. | Targets "narrow tests" (35.5% of audited Verified problems, E1; "overly strict tests" in E2). | Generated alternatives may be wrong; LLM use is billable and needs approval. | **High priority; test H2** with deterministic transforms first. |
| **Requirement-to-test traceability** | Easy to extend (we have annotation-based coverage); inference of requirements from prose needs an LLM. | Under-specification and hidden requirements are top categories (E1, E2, E3 #42). | Annotation burden on customers; LLM inference is a heuristic. | Medium. Make requirement extraction *heuristic* and clearly labelled. |
| **Reproducible defect evidence** | Easy-moderate. Repeat-run digests exist; bundle a re-runnable evidence pack per finding (command, inputs, digest, expected vs actual). | Maintainer-facing credibility; OpenAI notes extensive manual labelling was needed (E1). | Evidence packs for customer code raise confidentiality issues. | **High; core to the pitch.** |
| **Batch dataset auditing** | Moderate: queue, concurrency governor and janitor exist; needs per-task isolation of failures, cost caps, resumability. | ABA audits 168 benchmarks (E7), so scale is expected. | Cost at scale for LLM stages. | High. |
| **Finding review and remediation workflow** | Moderate: needs finding state machine, assignment, comments, waivers, audit log, re-audit linking via existing fingerprints. | Plausible for vendors who must show QA to buyers (assumption). | Could be replaced by a spreadsheet or issue tracker; needs auth (Phase 6). | Medium. Build minimal; export to GitHub issues/SARIF first. |
| **Duplicate task detection** | Easy-moderate: normalised-text and AST similarity first; embeddings optional. | No source I read quantifies duplicates; I cannot claim demand. | May find few duplicates. | Low-medium; quick win, measure prevalence on public corpora. |
| **QC time and cost analytics** | Easy (we have run timing/resource data) but need baselines of reviewer time. | Directly supports ROI story if time studies (VALIDATION_PLAN §7) show savings. | Meaningless without measured human baseline. | Medium; build after time study design exists. |
| **Customer-ready pre-delivery audit report** | Easy-moderate (report generator exists for regressions). Needs signed hash of package, tool and ruleset versions, finding evidence, methodology and limitations section. | Natural deliverable for any service model. | Content must be defensible; avoid overclaiming "GO = correct". | **High**, low cost. |

## 5. Customer segments (hypotheses to validate, not facts)

| Segment | Hypothesised need | Hypothesised buying behaviour | Concerns |
|---|---|---|---|
| **RL-environment / eval-data vendors** delivering tasks to labs | Pre-delivery proof of verifier correctness; fewer returns | Per-dataset or per-task audit fee, or subscription | May have internal QA; price sensitivity; confidentiality |
| **Frontier-lab and large-company eval teams** | Audit third-party or internal benchmarks | Internal tooling preferred (E1, E2 used internal pipelines) | Low willingness to buy; may adopt open source |
| **Benchmark authors and maintainers (academia, OSS)** | Catch defects before release; respond to audits | Free tool; maybe sponsored | No budget; good for credibility and corpus building |
| **Enterprises building private evals** | Trust internal benchmark scores before decisions | Subscription or services | Often small datasets; may use eval platforms (§4 of MARKET_RESEARCH) |
| **AI assurance / audit firms** | Reusable evidence-grade tooling | Licence or white-label | Long sales cycle |

## 6. Business model options (all unvalidated)

1. **Open-core**: open-source CLI + static/execution audit; paid hosted batch, review workflow, signed reports, support. Benefit: aligns with ecosystem norms (Harbor is Apache-2.0); drives adoption and a public benchmark corpus. Risk: hard to monetise.
2. **Audit-as-a-service**: priced per dataset or per task, human-reviewed. Benefit: revenue without a mature platform. Risk: services scale linearly; competes with data vendors' own QA.
3. **Subscription SaaS for vendors/labs**: per-seat plus usage (task audits). Risk: needs auth, tenancy, isolation (Phase 6 and beyond).
4. **Licensing/white-label** to assurance firms. Risk: slow.

I would test model 1 + selective model 2 first, because both can start without hosting customer code.

## 6b. Cost reference points (not yet our numbers)

ABA reports about $0.60 per task audit with a frontier model (E7, summary); BenchGuard reports under $15 for 50 tasks with five models (E8). Our cost per audited task is unmeasured; VALIDATION_PLAN §8 defines how to measure it. Any pricing below these open baselines needs a non-LLM or execution-evidence rationale.

## 7. Risks register

| Risk | Likelihood (judgement) | Mitigation |
|---|---|---|
| Open tools (ABA, Harbor `check`/`analyze`) already cover most value | Medium-high | Measure incremental findings; stop if small |
| Labs build in-house | High for top labs | Target vendors/maintainers/enterprises |
| Executing customer code is unsafe or costly | High | Customer-hosted execution; never run untrusted code in our infra without VM-grade isolation |
| False positives erode trust | Medium | Confirmed/heuristic split; measure FP rate; reviewer workflow |
| Name conflict / trademark | High | Rename decision before public release |
| Training-data or benchmark licence limits | Medium | Use original synthetic fixtures and permissively licensed corpora; check each licence |
| Overclaiming from small samples | Medium | Report confidence intervals; publish corpus and scripts |
