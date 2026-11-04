#!/usr/bin/env python3
"""Final pre-submission checklist: tests every finding from the repository review against your local repo. Standard library only.

    python final_check.py --root . [--kit-scripts C:\\verify\\scripts] [--out final_check.txt]

PASS = fixed, FAIL = still a problem, WARN = review, MANUAL = cannot be checked from files (do it by hand), INFO = value for your attention.
Exit code 1 if any FAIL. It reads the files git tracks (what is pushed), so commit your changes first.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

SECRET_RE = re.compile(r"sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}|"
                       r"(?i:(?:password|passwd|secret|api[_-]?key|token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"])")
rows: list[tuple[str, str, str]] = []


def add(level: str, name: str, detail: str = "") -> None:
    rows.append((level, name, detail))
    print(f"[{level:<6}] {name}" + (f": {detail}" if detail else ""))


def git(root: Path, *a: str) -> str | None:
    try:
        p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
        return p.stdout if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="PS7 final checklist")
    ap.add_argument("--root", default=".")
    ap.add_argument("--kit-scripts")
    ap.add_argument("--out")
    args = ap.parse_args()
    root = Path(args.root).resolve()

    listing = git(root, "ls-files")
    files = [l for l in (listing or "").splitlines() if l.strip()] if listing is not None else \
        [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts]
    low = {f.lower(): f for f in files}

    def text(rel: str) -> str | None:
        p = root / rel
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() and p.stat().st_size < 3_000_000 else None

    print("== A. History and publication ==")
    n = (git(root, "rev-list", "--count", "HEAD") or "").strip()
    if n.isdigit():
        add("PASS" if int(n) >= 15 else ("WARN" if int(n) >= 5 else "FAIL"), "readable commit history", f"{n} commit(s); aim for one commit per logical change (15 or more)")
    else:
        add("WARN", "commit history", "not a git repository or git missing")
    tags = (git(root, "tag") or "").split()
    add("PASS" if tags else "WARN", "release tags (for example stage-2-mvp, v1.0.0)", ", ".join(tags) if tags else "none")
    add("MANUAL", "repository is PRIVATE until submission", "GitHub: Settings, General, Danger Zone, Change visibility. I cannot check this from files")

    print("\n== B. Confidentiality and secrets ==")
    prov = [f for f in files if "data/provided" in f.lower() or "benchmark" in f.lower()]
    add("PASS" if not prov else "FAIL", "no AMYPO-provided or benchmark files tracked", ", ".join(prov[:5]) if prov else "none")
    dbs = [f for f in files if f.lower().endswith((".db", ".sqlite", ".sqlite3"))]
    add("PASS" if not dbs else "WARN", "database files tracked", f"{dbs}: confirm they contain only synthetic data" if dbs else "none")
    leaks = []
    for f in files:
        if f.lower().endswith((".py", ".md", ".yaml", ".yml", ".json", ".txt", ".env", ".sh", ".ps1")):
            t = text(f)
            if t and any(SECRET_RE.search(l) for l in t.splitlines()):
                leaks.append(f)
    add("PASS" if not leaks else "FAIL", "no secrets in tracked files", ", ".join(leaks[:5]) if leaks else "none found")

    print("\n== C. README versus the official contract ==")
    readme = text("README.md")
    if readme is None:
        add("FAIL", "README.md present")
    else:
        add("PASS" if re.search(r"/api/v1/health(?![/\w])", readme) else "FAIL", "README documents the required GET /api/v1/health")
        add("PASS" if '"snippet"' in readme else "FAIL", "README /ask example shows a snippet field in sources")
        add("PASS" if "source_type" not in readme else "FAIL", "README sources have no extra source_type field")
        old_ids = [m for m in ("student_by_id:row_1", "_p1_c1]") if m in readme]
        add("PASS" if not old_ids else "FAIL", "README uses current record ids (no positional or old-style ids)", ", ".join(old_ids))
        curl_local = [l for l in readme.splitlines() if "curl" in l.lower() and "localhost" in l.lower()] + \
                     [l for l in readme.splitlines() if l.strip().startswith(("-", "*")) and "localhost" in l.lower()]
        add("PASS" if not re.search(r"https?://localhost", readme) else "FAIL", "README uses 127.0.0.1, not localhost", f"{len(re.findall(r'localhost', readme))} occurrence(s)" if "localhost" in readme else "")
        add("PASS" if "All numbers are measured" not in readme else "FAIL", "README does not claim all numbers are measured (estimates are labelled)")
        add("PASS" if "AMIPO" not in readme else "WARN", "organization spelled AMYPO (not AMIPO)")
        add("PASS" if "Stop-Process -Name python" not in readme else "FAIL", "troubleshooting does not kill every Python process")
        add("PASS" if re.search(r"(?i)demo[^.\n]{0,40}(video|mp4)|(video)[^.\n]{0,40}demo", readme) else "FAIL", "README links the 3-5 minute demo video")
        add("PASS" if re.search(r"(?i)\bLOCAL\b|official harness", readme) else "WARN", "metrics are labelled LOCAL or OFFICIAL")
        m = re.search(r"(?i)answer accuracy[^\n]*", readme)
        if m:
            pct = re.search(r"(\d+(?:\.\d+)?)\s*%", m.group(0))
            ratio = re.search(r"(\d+)\s*/\s*(\d+)", m.group(0))
            nq = re.search(r"(\d+)\s*(?:local\s+)?(?:benchmark\s+)?questions", m.group(0))
            if ratio and pct:
                k, d = int(ratio.group(1)), int(ratio.group(2))
                add("PASS" if abs(round(k / d * 100, 1) - float(pct.group(1))) < 0.06 else "FAIL", "accuracy percentage matches its counts", f"{k}/{d} = {k / d * 100:.1f}% vs stated {pct.group(1)}%")
            elif pct and nq:
                d = int(nq.group(1))
                ok = any(abs(round(k / d * 100, 1) - float(pct.group(1))) < 0.06 for k in range(d + 1))
                add("PASS" if ok else "FAIL", "accuracy percentage is a possible count out of the stated questions", f"{pct.group(1)}% of {d}: " + ("possible" if ok else "no whole number of questions gives this"))
            else:
                add("WARN", "accuracy line", "state exact counts, for example 73/77 (94.8%)")
        add("PASS" if "tok/s" not in (re.search(r"(?i)fast-?path[^\n]*", readme) or [""])[0] else "FAIL", "no tokens-per-second claim for the rule fast path")

    print("\n== D. OpenAPI ==")
    oa = text("openapi.yaml")
    if oa is None:
        add("FAIL", "openapi.yaml present")
    else:
        paths = set(re.findall(r"^\s{1,4}(/[^\s:]+):", oa, flags=re.M))
        for required in ("/api/v1/ask", "/api/v1/health"):
            add("PASS" if required in paths else "FAIL", f"openapi lists {required} exactly")
        for needle in ("record_id", "snippet", "confidence"):
            add("PASS" if needle in oa else "FAIL", f"openapi schema contains {needle}")

    print("\n== E. Files and hygiene ==")
    add("PASS" if any(f.lower().startswith("license") for f in files) else "FAIL", "LICENSE file present (ask which licence you want)")
    add("PASS" if "audit_repo.py" not in files else "FAIL", "audit_repo.py is not in the repo root (keep it outside the repo)")
    dup = [n for n in ("MODEL_CARD.md", "OFFLINE_TEST_RESULTS.md") if n in files and f"docs/{n}" in files]
    add("PASS" if not dup else "FAIL", "no duplicated documents at the root and in docs/", ", ".join(dup))
    add("PASS" if any(re.fullmatch(r"docs/architecture.*\.(png|pdf)", f.lower()) for f in files) else "FAIL", "architecture diagram exported as PNG or PDF in docs/")
    add("PASS" if "docs/SUBMISSION_CHECKLIST.md" in files else "FAIL", "docs/SUBMISSION_CHECKLIST.md present")
    add("PASS" if any(f.lower().endswith((".mp4", ".mov", ".mkv", ".webm")) for f in files) or (readme and re.search(r"https?://\S*(youtu|drive\.google|vimeo|loom)", readme)) else "WARN", "demo video file or link", "a video may be too large for git; a link in the README is fine")
    add("PASS" if any("swagger" in f.lower() or f.lower().startswith("static/") for f in files) else "WARN", "vendored offline Swagger/ReDoc assets are tracked (so /docs works on a fresh clone offline)")
    gi = text(".gitignore") or ""
    missing = [p for p in ("vectorstore", "corpus.jsonl", ".env", "__pycache__", "*.gguf") if p not in gi]
    add("PASS" if not missing else "WARN", ".gitignore covers vectorstore, corpus, env, caches, model files", ", ".join(missing))
    req = text("requirements.txt")
    if req:
        reqs = [l.strip() for l in req.splitlines() if l.strip() and not l.startswith("#")]
        unp = [r for r in reqs if "==" not in r]
        add("PASS" if not unp else "WARN", "requirements pinned with ==", f"{len(unp)} unpinned" if unp else "")

    print("\n== F. Defaults and consistency ==")
    blob = "\n".join((text(f) or "") for f in files if f.endswith((".md", ".yaml", ".yml")) or f.startswith(("app/", "config/")))
    add("PASS" if "ENABLE_ADMIN" in blob else "FAIL", "admin endpoints are switchable and off by default (ENABLE_ADMIN)")
    add("PASS" if "identified_strict" in (readme or "") else "WARN", "README lists every ACCESS_MODE value the code supports")
    thr = re.search(r"ABSTENTION_THRESHOLD[^\n]*?`([0-9.]+)`", readme or "")
    if thr:
        add("WARN" if float(thr.group(1)) <= 0.05 else "INFO", "ABSTENTION_THRESHOLD", f"{thr.group(1)}: justify with a threshold sweep (accuracy, false refusal, hallucination)")
    nl = re.search(r"NL_TO_SQL_ENABLED[^\n]*?`(true|false)`", readme or "")
    if nl:
        add("INFO", "NL_TO_SQL_ENABLED default", f"{nl.group(1)}: if true, document template coverage and the guard tests")
    add("PASS" if not ("PROFILE=low_ram" in (readme or "") and "HARDWARE_PROFILE" not in (readme or "")) else "WARN", "one hardware-profile variable name used consistently")
    local_code = [f for f in files if f.startswith(("app/", "ui/", "config/")) and "localhost" in (text(f) or "")]
    add("PASS" if not local_code else "FAIL", "no 'localhost' in app/ui/config", ", ".join(local_code[:4]))
    prints = sum(len(re.findall(r"^\s*print\(", text(f) or "", flags=re.M)) for f in files if f.startswith("app/") and f.endswith(".py"))
    add("PASS" if prints == 0 else "WARN", "no print() calls in app/ (use logging)", f"{prints}" if prints else "")

    if args.kit_scripts:
        print("\n== G. Independent checks are the originals ==")
        kit = Path(args.kit_scripts)
        for kf in sorted(kit.glob("*.py")):
            rf = root / "scripts" / kf.name
            if rf.exists():
                same = hashlib.sha256(rf.read_bytes()).hexdigest() == hashlib.sha256(kf.read_bytes()).hexdigest()
                add("PASS" if same else "FAIL", f"scripts/{kf.name} identical to the original")
        extra = sorted(p.name for p in (root / "scripts").glob("*.py") if p.name not in {k.name for k in kit.glob("*.py")}) if (root / "scripts").exists() else []
        add("INFO", "agent-authored scripts with no original", ", ".join(extra) or "none")

    c = {k: sum(1 for r in rows if r[0] == k) for k in ("PASS", "FAIL", "WARN", "MANUAL", "INFO")}
    print(f"\nSummary: {c['PASS']} PASS, {c['FAIL']} FAIL, {c['WARN']} WARN, {c['MANUAL']} MANUAL, {c['INFO']} INFO")
    if args.out:
        Path(args.out).write_text("\n".join(f"[{l:<6}] {n}" + (f": {d}" if d else "") for l, n, d in rows) + f"\n\nSummary: {c}\n", encoding="utf-8")
    return 1 if c["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
