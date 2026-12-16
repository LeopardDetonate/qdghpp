#!/usr/bin/env python3
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Public release safety scanner for polymarket-checks (zero external dependencies).

Blocks secrets, internal hostnames/IPs, local developer filesystem paths,
unapproved 20-byte 0x wallet literals, symlinks escaping the repository,
and accidentally tracked build/env artifacts.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
}

FORBIDDEN_TRACKED_PATTERNS = (
    re.compile(r"(^|/)\.env(\.|$)"),
    re.compile(r"\.(whl|tar\.gz|pem|key|p12|sqlite|db)$"),
    re.compile(r"^dist/"),
    re.compile(r"^build/"),
)

SECRET_AND_INTERNAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"BEGIN [A-Z0-9 ]*PRIVATE KEY")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_pat", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("github_fine_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("api_secret_token", re.compile(r"\bsk-(?:live|proj|ant)-[A-Za-z0-9_\-]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("local_user_path_unix", re.compile(r"/(?:Users|home)/[A-Za-z0-9._\-]+/")),
    ("local_user_path_win", re.compile(r"[A-Za-z]:\\\\Users\\\\[A-Za-z0-9._\-]+")),
    (
        "internal_infra_identifier",
        re.compile(
            r"\b(?:"
            r"57\.181\.\d+\.\d+|34\.1\.229\.\d+|43\.164\.\d+\.\d+|52\.196\.\d+\.\d+|45\.77\.\d+\.\d+"
            r"|btc-5m-predictor|millibook-data-plane|millibook-platform"
            r"|poly-ams-gcp|predict-prod|seoul-gateway|tokyo-vpn|riverbridge123"
            r"|r2\.cloudflarestorage\.com"
            r")\b",
            re.IGNORECASE,
        ),
    ),
)

# Matches 20-byte Ethereum/Polygon addresses (40 hex chars), excluding 32-byte condition_ids (64 hex chars).
WALLET_ADDR_RE = re.compile(r"(?<![A-Fa-f0-9])0x[A-Fa-f0-9]{40}(?![A-Fa-f0-9])")
ALLOWED_SYNTHETIC_WALLETS = {
    "0x0000000000000000000000000000000000000000",
    "0x1111111111111111111111111111111111111111",
    "0xdead00000000000000000000000000000000beef",
}

MAX_FILE_BYTES = 1_048_576  # 1 MiB


def iter_repo_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        rel_parts = path.relative_to(root).parts
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in rel_parts):
            continue
        if path.is_symlink():
            target = path.resolve()
            if not str(target).startswith(str(root)):
                raise RuntimeError(f"Symlink escapes repo root: {path} -> {target}")
            continue
        if path.is_file():
            files.append(path)
    return files


def check_git_tracked(root: Path) -> list[str]:
    errors: list[str] = []
    git_dir = root / ".git"
    if not git_dir.exists():
        return errors
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-files"],
        check=True,
        capture_output=True,
        text=True,
    )
    for rel in proc.stdout.splitlines():
        for pat in FORBIDDEN_TRACKED_PATTERNS:
            if pat.search(rel):
                errors.append(f"Forbidden tracked artifact in git index: {rel}")
    return errors


def main() -> int:
    errors: list[str] = []
    errors.extend(check_git_tracked(REPO_ROOT))
    files = iter_repo_files(REPO_ROOT)
    total_bytes = 0

    for path in files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        size = path.stat().st_size
        total_bytes += size
        if size > MAX_FILE_BYTES:
            errors.append(f"{rel}: file exceeds 1 MiB limit ({size} bytes)")
            continue
        if rel == "scripts/check_public_safety.py":
            continue

        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"{rel}: unexpected non-UTF-8 binary file in repository")
            continue

        for label, pattern in SECRET_AND_INTERNAL_PATTERNS:
            match = pattern.search(text)
            if match:
                errors.append(f"{rel}: matched forbidden pattern [{label}] -> {match.group(0)!r}")

        for match in WALLET_ADDR_RE.finditer(text):
            addr = match.group(0).lower()
            if addr not in ALLOWED_SYNTHETIC_WALLETS:
                errors.append(f"{rel}: unapproved 20-byte 0x wallet address literal -> {match.group(0)}")

    if errors:
        print("Public safety check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"Public safety passed · {len(files)} files · {total_bytes:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
