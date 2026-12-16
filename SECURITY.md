# Security policy

VeriAnvil is a prototype. It handles untrusted benchmark packages and can run code in a sandbox, so security reports are welcome.

## Reporting a vulnerability
Please use GitHub's **private vulnerability reporting** (Security tab, "Report a vulnerability") for this repository. Do not open a public issue for a vulnerability. Include the affected version or commit, steps to reproduce, and the impact you observed. There is no bug bounty and no guaranteed response time; this is a volunteer project, and I will acknowledge reports as soon as I reasonably can.

## In scope
- Archive ingestion flaws (path traversal, zip bombs, symlinks, size or entry limits)
- Sandbox escape or bypass of the network, resource, allow-list or token controls described in [docs/EXECUTION.md](docs/EXECUTION.md)
- Secrets exposure (API keys, operator token) in logs, API responses or reports
- Authentication or authorisation bypass on the operator endpoints
- Injection or cross-site scripting in the web UI or API

## Out of scope
- Findings that need the operator to disable the documented safeguards
- Denial of service by an operator-level user against their own deployment
- The known limits below

## Known limits (please read before reporting)
- Docker alone is **not** a sufficient boundary for hostile code. Execution is limited to allow-listed original synthetic fixtures. Uploaded packages are never executed.
- The experiment VM tooling in `experiments/diff3/` enforces its prep-phase firewall inside the guest; it is meant for reviewed public tasks only. See [docs/product/EXECUTION_SECURITY.md](docs/product/EXECUTION_SECURITY.md).
- The default configuration uses development credentials from `.env.example`. Change them before any shared deployment, and set `OPERATOR_TOKEN`.
- Billable LLM providers are refused unless explicitly enabled with a key and per-run approval.

- The sandbox image pins pytest 8.3.4, which has a published temporary-directory advisory (fixed in 9.0.3). It runs only inside single-use containers with no network, and the major upgrade is not yet done.

## Supported versions
Only the latest commit on `main` is supported.
