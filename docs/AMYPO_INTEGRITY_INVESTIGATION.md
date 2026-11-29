# AMYPO PS7 — Repository Integrity Investigation Report

> **Investigation Date**: 2026-11-26  
> **Trigger**: `python scripts/guard.py` exiting `1` due to SHA-256 mismatch on `requirements.txt` (`24/25` baseline files passing, `1` failing).  
> **Policy Followed**: Read-only forensic investigation; `.guard_baseline.json`, `scripts/.integrity.json`, `docs/CHECKSUMS.md`, and protected evaluation datasets left **unmodified** pending explicit maintainer authorization.

---

## 1. Exact Mismatch Observed

Command: `python scripts/guard.py` (`exit 1`)
- `[PASS] Baseline Manifest`: `.guard_baseline.json` matches `scripts/.integrity.json` (`baseline_checksum`).
- `[PASS]`: `24` of `25` protected baseline files match byte-for-byte.
- `[FAIL] requirements.txt`:
  - Expected SHA-256 (`.guard_baseline.json`): `33eaf6eaf302c52ec59c4302c7375a988793612a9d923f6567908630d9e3dcc1`
  - Actual working-tree SHA-256: `5b90d07a3f84ded07ea1679ff8485c93a49a0c3cdbedb65c06205ae055051a52`

---

## 2. Binary & Git Forensic Verification

### Line Ending & Encoding Hypothesis Ruled Out
Checked Git index attributes, working tree bytes, and CRLF vs LF variants on Windows (`core.autocrlf=true`):
- `git ls-files --eol requirements.txt` -> `i/lf w/lf` (stored and checked out with Unix `LF` endings, zero `CRLF`).
- Working tree byte length: `581` bytes, `has_bom=False`, `git diff HEAD -- requirements.txt` -> empty (working copy is identical to `HEAD` `0b6d619`).
- Working tree raw LF SHA-256: `5b90d07a3f84ded07ea1679ff8485c93a49a0c3cdbedb65c06205ae055051a52`.
- Hypothetical CRLF SHA-256: `c7e54849261e9a34a9d31f93eae4ae7a5402466df1ce42ec4a900f4164e20b5f` (does not match either baseline or working tree).

**Conclusion**: Neither Windows CRLF conversion nor UTF-8 BOM caused the mismatch.

### Git Commit History Root Cause
- **Initial Commit `6d30c996` (`2026-11-03`)**:
  - `requirements.txt` blob size: `557` bytes.
  - Raw LF SHA-256: `33eaf6eaf302c52ec59c4302c7375a988793612a9d923f6567908630d9e3dcc1`.
  - `.guard_baseline.json` and `scripts/.integrity.json` (`baseline_checksum = 3ee5807e...`) were committed in `6d30c996` against this `557`-byte snapshot.
- **Quality Gate Commit `968db3bd` (`2026-11-22`, `feat(eval): achieve 100% PS7 quality gate compliance...`)**:
  - Exact `git diff 6d30c996 968db3bd -- requirements.txt` (`557 -> 581` bytes; SHA-256 `5b90d07a3f84ded07ea1679ff8485c93a49a0c3cdbedb65c06205ae055051a52`):
    - `+python-multipart==0.0.9` — **Necessary**: required by FastAPI `UploadFile = File(...)` endpoints in `app/api/admin.py` (`/api/v1/admin/documents`, `/excel/preview`, `/excel/commit`).
    - `-psutil>=5.9.0` -> `+psutil==5.9.8` — **Necessary**: required for deterministic builds and `tests/test_phase2_deployment_reliability.py::test_requirements_pinning()` (`assert ">=" not in content`).
    - `-rapidfuzz>=3.8.0` -> `+rapidfuzz==3.8.1` — **Necessary**: required for deterministic entity resolution and `test_requirements_pinning()`.
  - `.guard_baseline.json` (`forbidden_edit_patterns`) and `scripts/.integrity.json` were NOT modified without explicit maintainer authorization. Reverting `requirements.txt` back to `6d30c996` without an additive constraint file would break `test_requirements_pinning()` and multipart form uploads; even keeping `6d30c996` with `pip install -c` fails `test_requirements_pinning()` unless baseline authorization is granted.

---

## 3. Tooling Behavior Discovery (`scripts/guard.py` & `scripts/check_all.py`)

- `scripts/guard.py` supports only optional `--quiet` (no `--init`, `--update`, or `--refresh` flag exists; earlier draft docs mentioning `guard.py --init` have been corrected).
- `scripts/check_all.py --lock` only updates checksum state inside `scripts/measure_ram.py`, **not** `.guard_baseline.json` or `scripts/.integrity.json`.

---

## 4. Authorized Resolution Procedure (After Maintainer Sign-Off)

Once the maintainer explicitly approves refreshing the baseline for commit `968db3bd`'s pinned `requirements.txt`:

1. Update `.guard_baseline.json` entry `"requirements.txt"` from `33eaf6ea...` to `5b90d07a3f84ded07ea1679ff8485c93a49a0c3cdbedb65c06205ae055051a52` (or review dependency bumps below first).
2. Recompute and update `scripts/.integrity.json`'s canonical SHA-256 of `.guard_baseline.json` (`baseline_checksum`) so `verify_manifest_integrity()` passes.
3. Re-run `python scripts/guard.py` and verify exit `0` (`25/25` baseline files green) and run `.githooks/pre-commit`.

---

## 5. Security Advisory Audit on Pinned `requirements.txt` (`python-multipart==0.0.9`)

- Host Python `3.10.8` currently has `python-multipart 0.0.31` installed, whereas `requirements.txt` (from commit `968db3bd`) pins `python-multipart==0.0.9`.
- `python-multipart==0.0.9` carries known security advisories including `CVE-2024-24762` (ReDoS via malformed `Content-Type` headers) and subsequent multipart parsing / DoS / path-traversal advisories (`CVE-2026-24486`, `CVE-2026-40347`, `CVE-2026-42561`) fixed in newer `python-multipart` releases.
- **Recommendation**: Neither `requirements.txt` nor `.guard_baseline.json` / `scripts/.integrity.json` was mutated without authorization. Before shipping container builds from `requirements.txt`, maintainer sign-off should cover upgrading `python-multipart` to a patched `0.0.x` release alongside refreshing the `.guard_baseline.json` / `scripts/.integrity.json` baseline.
