"""Re-download the public contract sources listed in data/real_cases/manifest.json.

The repository stores the extracted text fixtures (small, diffable) and the
page-level manifest; the original PDFs/JSON payloads stay in ignored cache.
Run this to re-verify the provenance chain on a networked machine:

    python -X utf8 -B tools/fetch_real_materials.py

If the shell carries a dead HTTP(S) proxy, clear it first.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "real_cases" / "manifest.json"
OUT = ROOT / ".cache" / "real_materials"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, dest: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response, dest.open("wb") as fh:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    failures = 0
    for case in manifest["cases"]:
        provenance = case["provenance"]
        if provenance.get("document_url") and provenance.get("pdf_sha256"):
            url, expected = provenance["document_url"], provenance["pdf_sha256"]
            dest = OUT / f"{case['id']}.pdf"
        elif provenance.get("api_payload_url") and provenance.get("source_payload_sha256"):
            url, expected = provenance["api_payload_url"], provenance["source_payload_sha256"]
            dest = OUT / f"{case['id']}.json"
        else:
            print(f"[skip] {case['id']}: 清单未提供可下载源")
            continue
        if not dest.exists():
            print(f"[fetch] {case['id']} -> {dest}")
            try:
                fetch(url, dest)
            except Exception as exc:  # noqa: BLE001
                print(f"[error] {case['id']}: {exc}")
                failures += 1
                continue
        actual = sha256(dest)
        if actual == expected:
            print(f"[ok] {case['id']} sha256={actual}")
        else:
            print(f"[mismatch] {case['id']} expected={expected} actual={actual}")
            failures += 1
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
