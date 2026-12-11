"""Package-declared images are NEVER pulled or built. They are mapped onto trusted, predefined runtime profiles."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.config import get_settings


@dataclass(frozen=True)
class RuntimeProfile:
    key: str
    image: str
    preinstalled: dict[str, str]  # lowercase name -> pinned version available inside the (network-less) image


def profiles() -> list[RuntimeProfile]:
    return [RuntimeProfile("py312-pytest", get_settings().exec_runtime_image, {"pytest": "8.3.4", "pyyaml": "6.0.2"})]


def resolve_image(declared: str | None) -> RuntimeProfile | None:
    if declared is None or re.fullmatch(r"python:3\.12(\.\d+)?(-slim)?", declared.strip()):
        return profiles()[0]
    return None


def check_dependencies(profile: RuntimeProfile, deps: list[str]) -> list[str]:
    """Returns problems. There is no network inside the sandbox, so every declared dep must already be in the image, pinned."""
    problems = []
    for d in deps:
        m = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)\s*==\s*([A-Za-z0-9_.+!-]+)\s*", d)
        if not m:
            problems.append(f"dependency '{d}' is not an exact pin")
            continue
        name, ver = m.group(1).lower().replace("_", "-"), m.group(2)
        have = profile.preinstalled.get(name)
        if have is None:
            problems.append(f"dependency '{d}' is not available in trusted runtime {profile.key} (no network inside sandbox)")
        elif have != ver:
            problems.append(f"dependency '{d}' conflicts with preinstalled {name}=={have}")
    return problems
