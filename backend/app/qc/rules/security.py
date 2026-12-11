"""Static scanning of untrusted package content. Nothing is executed; findings are advisory input for the Phase-3 sandbox."""
import posixpath
import re

from app.qc.engine import QCContext, Rule, rule

SECRETS = [
    ("AWS access key id", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("API secret key (sk-…)", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("hardcoded credential assignment", re.compile(r"""(?i)\b(?:api[_-]?key|secret|passwd|password|token)\b\s*[:=]\s*['"][^'"\s]{12,}['"]""")),
]
TEXT_EXT = {".py", ".sh", ".bash", ".js", ".ts", ".rb", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".env", ".txt", ".md", ".sql", ".dockerfile", ""}
CODE_EXT = {".py", ".sh", ".bash", ".js", ".rb", ".pl"}
PLACEHOLDER_VALUE = re.compile(r"(?i)(example|changeme|placeholder|your[_-]|<.*>|xxxx|dummy|test)")

DANGER = [
    ("os.system / os.popen", re.compile(r"\bos\.(?:system|popen)\s*\("), "medium"),
    ("subprocess with shell=True", re.compile(r"shell\s*=\s*True"), "medium"),
    ("eval/exec of dynamic code", re.compile(r"(?<![\w.])(?:eval|exec)\s*\("), "medium"),
    ("pickle deserialisation", re.compile(r"\bpickle\.loads?\s*\("), "medium"),
    ("ctypes / native code loading", re.compile(r"^\s*(?:import ctypes|from ctypes)", re.M), "medium"),
    ("Docker socket reference", re.compile(r"docker\.sock"), "high"),
    ("download piped into a shell", re.compile(r"(?:curl|wget)[^\n|]*\|\s*(?:sudo\s+)?(?:ba)?sh\b"), "high"),
    ("recursive delete of root/home", re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?[a-zA-Z]*\s+(?:/|~|\$HOME)(?:\s|$|\*)"), "high"),
    ("fork bomb", re.compile(r":\(\)\s*\{\s*:\|:&?\s*\}"), "high"),
]


def _mask(s: str) -> str:
    return f"{s[:4]}…[{len(s)} chars]"


@rule("EF-SEC-001", title="Possible hardcoded secret", category="security", severity="high", confidence="heuristic",
      description="Pattern match for credentials/keys. Values are masked in evidence. Placeholder-looking values are ignored.",
      remediation="Remove the secret from the package and rotate it if it was real.")
def secrets(ctx: QCContext, r: Rule):
    count = 0
    for n in ctx.pkg.files:
        if posixpath.splitext(n)[1].lower() not in TEXT_EXT and posixpath.basename(n) not in (".env",):
            continue
        text = ctx.pkg.text(n)
        if not text:
            continue
        for label, rx in SECRETS:
            for m in rx.finditer(text):
                val = m.group(0)
                if PLACEHOLDER_VALUE.search(val) and label == "hardcoded credential assignment":
                    continue
                line = text.count("\n", 0, m.start()) + 1
                count += 1
                if count > 50:
                    return
                yield r.finding(f"{n}:{line}: {label}", file=n, evidence={"kind": label, "line": line, "masked": _mask(val)}, key=f"{n}:{label}:{line}")


@rule("EF-SEC-002", title="Dangerous construct in package code", category="security", severity="medium", confidence="heuristic",
      description="Static pattern match for code that can escape or abuse a sandbox. The code was NOT executed; "
                  "execution in Phase 3 happens in an isolated, network-less, resource-limited container.",
      remediation="Remove the construct or justify it in review; the sandbox must still treat the file as hostile.")
def dangerous(ctx: QCContext, r: Rule):
    for n in ctx.pkg.files:
        if posixpath.splitext(n)[1].lower() not in CODE_EXT and not n.lower().endswith("dockerfile"):
            continue
        text = ctx.pkg.text(n)
        if not text:
            continue
        for label, rx, sev in DANGER:
            lines = sorted({text.count("\n", 0, m.start()) + 1 for m in rx.finditer(text)})
            if lines:
                first = text.splitlines()[lines[0] - 1].strip()[:160]
                yield r.finding(f"{n}: {label} (line {', '.join(map(str, lines[:5]))})", file=n, severity=sev,
                                evidence={"pattern": label, "lines": lines[:20], "first_match": first}, key=f"{n}:{label}")
