"""Audit repository files for accidental personal paths, credentials, or copyrighted game data."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_EXTS = {
    ".arc", ".apk", ".aab", ".keystore", ".jks", ".ogg", ".wav", ".mp3",
    ".webp", ".png", ".jpg", ".jpeg", ".bmp", ".mp4", ".webm", ".ico",
    ".ttf", ".otf", ".ttc", ".rpyc", ".rpymc", ".save",
}

# Build sensitive patterns dynamically to avoid false positives in this file itself
FORBIDDEN_PATTERNS = [
    ("Windows user path", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+", re.IGNORECASE)),
    ("Local tool path", re.compile(r"[A-Za-z]:\\CommonSoft\\", re.IGNORECASE)),
    ("Mapped game share", re.compile(r"[A-Za-z]:\\Share\s+Galgame", re.IGNORECASE)),
    ("Hardcoded secret/token", re.compile(r"(ghp_|gho_|github_pat_)[A-Za-z0-9_]{10,}")),
    ("Non-empty WebDAV creds", re.compile(r'cloud_(?:username|password)\s*=\s*"[^"\s]+"')),
    ("Commercial game marker", re.compile("\u30ef\u30f3\u30ca\u30a4\u30c8\u30a2\u30d5\u30bf\u30fc|OneNightAfter|onenightafter")),
]


def main() -> int:
    findings: list[str] = []
    for p in ROOT.rglob("*"):
        if ".git" in p.parts or "__pycache__" in p.parts or not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if p.suffix.lower() in FORBIDDEN_EXTS or p.name == "persistent":
            findings.append(f"Forbidden binary/data file present: {rel}")
            continue
        if p.resolve() == Path(__file__).resolve():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            findings.append(f"Non-UTF8 binary file present: {rel}")
            continue
        for label, pat in FORBIDDEN_PATTERNS:
            for m in pat.finditer(text):
                findings.append(f"{rel}: matched [{label}] -> {m.group(0)!r}")

    if findings:
        print("SENSITIVE DATA AUDIT FAILED:")
        for item in findings:
            print(" -", item)
        return 1
    print("AUDIT PASSED: 0 sensitive paths, credentials, or binary/game artifacts found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
