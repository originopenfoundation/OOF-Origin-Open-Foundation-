#!/usr/bin/env python3
"""Validate repository-owned security controls without claiming edge coverage."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SECRET_PATTERN = r"\b(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----)"
KNOWN_NON_SECRET_MATCH = "sk-" + "nder-brataj-and-blendi-fevziu-to-promote-purported-miracle-cream-in-albania"
KNOWN_NON_SECRET_FILES = {
    "data/ai-incidents/incident-store.json",
    "data/ai-incidents/public/incident-details/oof-aii-647968-purportedly-ai-generated-facebook-video-allegedly-misused-sk-nder-brataj.json",
}


def unexpected_secret_matches(output: str) -> list[str]:
    findings = []
    for line in output.splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[0] in KNOWN_NON_SECRET_FILES and parts[2] == KNOWN_NON_SECRET_MATCH:
            continue
        # Report locations without copying potential credentials into CI logs.
        findings.append(":".join(parts[:2]))
    return findings


def require(path: Path, expected: tuple[str, ...], errors: list[str]) -> None:
    if not path.is_file():
        errors.append(f"Missing required file: {path.relative_to(ROOT)}")
        return
    source = path.read_text(encoding="utf-8")
    for value in expected:
        if value not in source:
            errors.append(f"{path.relative_to(ROOT)} is missing required control: {value}")


def main() -> int:
    errors: list[str] = []
    require(ROOT / "robots.txt", ("User-agent: *", "Allow: /", "Sitemap: https://originopenfoundation.org/sitemap.xml"), errors)
    require(ROOT / ".well-known" / "security.txt", ("Contact: mailto:contact@originopenfoundation.org", "Policy: https://originopenfoundation.org/SECURITY.md", "Expires:"), errors)
    require(ROOT / "SECURITY.md", ("Reporting a vulnerability", "main1"), errors)
    require(
        ROOT / "lara" / "security" / "index.js",
        ("retryAfterSeconds", "maxEntries", "concurrencyGate", "Content-Security-Policy", "X-Frame-Options"),
        errors,
    )
    require(
        ROOT / "lara" / "server.js",
        ("LARA_TRUST_PROXY", "LARA_CHAT_CONCURRENCY", "LARA_REQUEST_TIMEOUT_MS", "maxHeaderSize:8192", "Retry-After"),
        errors,
    )
    tracked = subprocess.run(["git", "ls-files", ".env", "lara/content"], cwd=ROOT, text=True, capture_output=True, check=False)
    if tracked.returncode:
        errors.append("Could not inspect tracked private configuration files.")
    elif tracked.stdout.strip():
        errors.append("Private configuration is tracked: " + ", ".join(tracked.stdout.splitlines()))

    secrets = subprocess.run(
        ["git", "grep", "-nIo", "-E", SECRET_PATTERN],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if secrets.returncode == 0 and (findings := unexpected_secret_matches(secrets.stdout)):
        errors.append("Potential credential material is tracked at:\n" + "\n".join(findings))
    elif secrets.returncode not in (0, 1):
        errors.append("Could not scan tracked text for common credential patterns.")

    if errors:
        print("Security baseline validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Security baseline validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
