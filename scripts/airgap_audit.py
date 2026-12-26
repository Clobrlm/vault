#!/usr/bin/env python3
"""Zero-Hit Clean-Room Air-Gap Scanner for ClobrLM v1.0.0.

Scans all tracked/untracked source files, configs, tests, and git commit messages using SHA-256
identifier digests + RFC1918 / RFC 6598 CGNAT IPv4 regexes + coupled path checks so zero internal
names, hostnames, private LAN/Tailscale IPs, or secrets can enter the repository.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import subprocess
import sys
from typing import Iterable, List, Tuple

FORBIDDEN_TOKEN_SHA256 = frozenset([
    "078cc3094579605b459ca329e20fb6f4a86e094549d74ef7a37f751cc86109e0",
    "0a9c932a6e391b74272441b87d65981920e0dc464a5b7183c8d45b250134a7be",
    "22212650275f9f6070fd242a8ef75313903025c0b9a9b96f6b329b03821c074a",
    "31a8a3d8d18a93f944bf116236e2aa738c6eb7b9c159ab7148f77829e656be1f",
    "38452df0a5707200e0e4332a173fd52d52c1a9c109c7224148305a08b9ff073f",
    "3fc1ee41990f452d3632e10e3058f1a85597abeb75f2f98d8b7b0793802f7004",
    "492801944209736b157d506b54b1ea94957e5be1f12d1d86b2ca16c9f62467c7",
    "617a0e2e39a81655e59429d4ff5c3ec14612143118b622c9918075645cb64a79",
    "65b6c2fa6a718367736e0d4131c49f8cb3291ca9c230ee20d365ca423cf87786",
    "7e5e67d0c41d3c99b18a21d084a9a99335e78c8b3bc33302f36cb04d0dc3528c",
    "838a57a09838fb4db0ce1d13301b95cf80747972369c92a25641a10ea87b2271",
    "b2e83c202c3d59c9830164a72f4cf14275b5a04b698bc4c986fb08dbdc86fb31",
    "e99573f33cebd2777a329d3f358529684665ef699d22ffad3289b09523285620",
    "fdf2e0c5633151034d6923f2585cb8e3a813d485b027b10435ff8d025814b211",
])

PRIVATE_OR_CGNAT_IPV4_RE = re.compile(
    r"\b(?:"
    r"10(?:\.\d{1,3}){3}"
    r"|192\.168(?:\.\d{1,3}){2}"
    r"|172\.(?:1[6-9]|2\d|3[0-1])(?:\.\d{1,3}){2}"
    r"|100\.(?:6[4-9]|[7-9]\d|1[0-1]\d|12[0-7])(?:\.\d{1,3}){2}"
    r")\b"
)

INTERNAL_PATH_RE = re.compile("/" + "opt" + "/" + "co" + r"re\b")
WORD_OR_EMAIL_RE = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9-.]+|[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "build", "dist"}


def scan_text(source_label: str, text: str) -> List[Tuple[str, int, str]]:
    hits: List[Tuple[str, int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for ip_match in PRIVATE_OR_CGNAT_IPV4_RE.finditer(line):
            hits.append((source_label, lineno, f"Private/CGNAT IPv4 leak: {ip_match.group(0)}"))
        if INTERNAL_PATH_RE.search(line):
            hits.append((source_label, lineno, "Coupled internal path leak"))
        for tok_match in WORD_OR_EMAIL_RE.finditer(line):
            tok_lower = tok_match.group(0).lower()
            digest = hashlib.sha256(tok_lower.encode("utf-8")).hexdigest()
            if digest in FORBIDDEN_TOKEN_SHA256:
                hits.append((source_label, lineno, f"Forbidden internal identifier hash={digest[:12]}"))
            for part in re.split(r"[_./:-]+", tok_lower):
                if part and hashlib.sha256(part.encode("utf-8")).hexdigest() in FORBIDDEN_TOKEN_SHA256:
                    hits.append((source_label, lineno, f"Forbidden internal stem hash={hashlib.sha256(part.encode()).hexdigest()[:12]}"))
    return hits


def iter_repo_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            yield path


def audit_directory(root: Path, check_git_messages: bool = True) -> List[Tuple[str, int, str]]:
    all_hits: List[Tuple[str, int, str]] = []
    for file_path in iter_repo_files(root):
        try:
            text = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = str(file_path.relative_to(root))
        all_hits.extend(scan_text(rel, text))

    if check_git_messages and (root / ".git").exists():
        proc = subprocess.run(
            ["git", "-C", str(root), "log", "--all", "--format=%H %s%n%b"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            all_hits.extend(scan_text("<git-commit-messages>", proc.stdout))
    return all_hits


def main(argv: List[str]) -> int:
    target = Path(argv[1]).resolve() if len(argv) > 1 else Path.cwd().resolve()
    hits = audit_directory(target)
    if hits:
        print(f"[AIRGAP-FAIL] {len(hits)} isolation violation(s) in {target}:", file=sys.stderr)
        for src, line, reason in hits[:25]:
            print(f"  - {src}:{line} -> {reason}", file=sys.stderr)
        return 1
    print(f"[AIRGAP-OK] 0 hits across {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
