#!/usr/bin/env python3
"""evalforge - CI/CD quality-gate client (standard library only).

    evalforge check --benchmark synthetic-eval-suite --version 1.0.0 --policy standard

Exit codes
    0  PASS          every check passed
    1  FAIL          at least one check failed (or INCONCLUSIVE with --strict)
    2  INCONCLUSIVE  evidence was missing / insufficient for at least one check, and nothing failed
    3  USAGE         bad arguments, unknown benchmark/version/policy, invalid policy file
    4  UNAVAILABLE   the VeriAnvil API could not be reached or returned a server error
    5  AUTH          operator token missing, wrong, or the server has operator control disabled
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

EXIT_PASS, EXIT_FAIL, EXIT_INCONCLUSIVE, EXIT_USAGE, EXIT_UNAVAILABLE, EXIT_AUTH = 0, 1, 2, 3, 4, 5
ICON = {"PASS": "PASS", "FAIL": "FAIL", "INCONCLUSIVE": "????"}


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="verianvil", description="VeriAnvil CI/CD client")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="evaluate a benchmark version against a quality policy", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    t = c.add_argument_group("target")
    t.add_argument("--benchmark", help="benchmark slug or id (with --version)")
    t.add_argument("--version", help="benchmark version label, e.g. 1.0.0")
    t.add_argument("--version-id", help="benchmark version id (alternative to --benchmark/--version)")
    t.add_argument("--run-id", help="evaluation run id (default: latest completed evaluation of the version)")
    t.add_argument("--baseline-id", help="baseline id (default: the benchmark's default baseline)")
    pol = c.add_argument_group("policy (one of)")
    pol.add_argument("--policy", help="stored policy name, optionally NAME@VERSION")
    pol.add_argument("--policy-file", help="JSON policy file (sent inline)")
    c.add_argument("--api", default=os.environ.get("VERIANVIL_API") or os.environ.get("EVALFORGE_API", "http://127.0.0.1:8000"), help="API base URL (env VERIANVIL_API)")
    c.add_argument("--token", default=os.environ.get("VERIANVIL_TOKEN") or os.environ.get("EVALFORGE_TOKEN"), help="operator token (env VERIANVIL_TOKEN; prefer the env var so it stays out of process lists)")
    c.add_argument("--json", action="store_true", help="print the full machine-readable result as JSON on stdout")
    c.add_argument("--output", help="also write the JSON result to this file")
    c.add_argument("--github", action="store_true", help="emit GitHub Actions annotations and write $GITHUB_STEP_SUMMARY")
    c.add_argument("--strict", action="store_true", help="treat INCONCLUSIVE as a failure (exit 1)")
    c.add_argument("--no-record", action="store_true", help="do not store the decision on the server")
    c.add_argument("--timeout", type=float, default=60.0, help="HTTP timeout in seconds (default 60)")
    return p


def _post(url: str, token: str, body: dict, timeout: float) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def _detail(d: dict) -> str:
    x = d.get("detail", d)
    if isinstance(x, dict):
        return "; ".join(x["errors"]) if x.get("errors") else x.get("message") or json.dumps(x)
    return str(x)


def _text(res: dict, strict: bool) -> str:
    lines = [f"VeriAnvil quality gate: {res['decision']}  (policy {res['policy']['name']}" + (f" v{res['policy']['version']}" if res["policy"].get("version") else "") +
             f", benchmark version {res['version']['version']})", f"  {res['summary']}"]
    if res.get("contains_mock"):
        lines.append("  NOTE: evaluation data includes mock-provider (simulated) results.")
    for c in res["checks"]:
        lines.append(f"  [{ICON[c['status']]}] {c['id']}: {c['message']}")
    fails = [c for c in res["checks"] if c["status"] == "FAIL"]
    unk = [c for c in res["checks"] if c["status"] == "INCONCLUSIVE"]
    if fails:
        lines.append("\nHow to fix:")
        lines += [f"  - {c['id']}: {c['message']}" for c in fails]
    if unk:
        lines.append("\nMissing evidence (" + ("treated as failure: --strict" if strict else "not a failure, but not a pass either") + "):")
        lines += [f"  - {c['id']}: {c['message']}" for c in unk]
    if res.get("id"):
        lines.append(f"\nRecorded check: {res['id']}")
    return "\n".join(lines)


def _github(res: dict, out) -> None:
    for c in res["checks"]:
        if c["status"] == "FAIL":
            print(f"::error title=VeriAnvil {c['id']}::{c['message']}", file=out)
        elif c["status"] == "INCONCLUSIVE":
            print(f"::warning title=VeriAnvil {c['id']}::{c['message']}", file=out)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"### VeriAnvil quality gate: {res['decision']}\n\n| Check | Status | Message |\n|---|---|---|\n")
            for c in res["checks"]:
                f.write(f"| {c['id']} | {c['status']} | {c['message'].replace('|', '/')} |\n")


def run_check(a: argparse.Namespace, out=sys.stdout, err=sys.stderr) -> int:
    if not a.version_id and not (a.benchmark and a.version):
        print("error: give --version-id, or --benchmark together with --version", file=err)
        return EXIT_USAGE
    if bool(a.policy) == bool(a.policy_file):
        print("error: give exactly one of --policy or --policy-file", file=err)
        return EXIT_USAGE
    if not a.token:
        print("error: no operator token: set VERIANVIL_TOKEN (or pass --token)", file=err)
        return EXIT_AUTH
    body: dict = {"record": not a.no_record}
    if a.version_id:
        body["version_id"] = a.version_id
    else:
        body.update(benchmark=a.benchmark, version=a.version)
    for k, v in (("eval_run_id", a.run_id), ("baseline_id", a.baseline_id)):
        if v:
            body[k] = v
    if a.policy_file:
        try:
            with open(a.policy_file, encoding="utf-8") as f:
                body["policy"] = json.load(f)
        except (OSError, ValueError) as e:
            print(f"error: cannot read policy file: {e}", file=err)
            return EXIT_USAGE
    else:
        name, _, ver = a.policy.partition("@")
        body["policy_name"] = name
        if ver:
            if not ver.isdigit():
                print("error: --policy NAME@VERSION needs a numeric version", file=err)
                return EXIT_USAGE
            body["policy_version"] = int(ver)
    try:
        status, data = _post(a.api.rstrip("/") + "/api/v1/quality/check", a.token, body, a.timeout)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"error: cannot reach the VeriAnvil API at {a.api}: {getattr(e, 'reason', e)}", file=err)
        return EXIT_UNAVAILABLE
    if status in (401, 503):
        print(f"error: {_detail(data) or 'authorization failed'} (HTTP {status}). Check VERIANVIL_TOKEN and that OPERATOR_TOKEN is configured on the server.", file=err)
        return EXIT_AUTH
    if status >= 500:
        print(f"error: the API returned HTTP {status}: {_detail(data)}", file=err)
        return EXIT_UNAVAILABLE
    if status != 200:
        print(f"error: request rejected (HTTP {status}): {_detail(data)}", file=err)
        return EXIT_USAGE
    code = {"PASS": EXIT_PASS, "FAIL": EXIT_FAIL, "INCONCLUSIVE": EXIT_FAIL if a.strict else EXIT_INCONCLUSIVE}[data["decision"]]
    data["exit_code"] = code
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    if a.github:
        _github(data, out)
    print(json.dumps(data, indent=2) if a.json else _text(data, a.strict), file=out)
    return code


def main(argv: list[str] | None = None, out=sys.stdout, err=sys.stderr) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as e:  # argparse exits with 2 for usage errors; remap to our documented code
        return EXIT_PASS if e.code in (0, None) else EXIT_USAGE
    return run_check(args, out, err)


if __name__ == "__main__":
    sys.exit(main())
