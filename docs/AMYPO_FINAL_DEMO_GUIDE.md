# AMYPO PS7 — Final Operations & Live Demo Guide

> **Audience**: Evaluators, Judges, Operators & Developers  
> **Default Ports**: FastAPI Backend `127.0.0.1:8000` | Streamlit UI `127.0.0.1:8501` | Local Ollama `127.0.0.1:11434`

---

## 1. Environment Configuration Notice (`.env` vs `config/settings.yaml`)

Workspace `.env` (untracked & `.gitignore`d) enforces **fail-closed production settings**:
- `APP_ENV=production`
- `ACCESS_MODE=strict`
- `ALLOW_DEMO_TOKENS=false`
- `ENABLE_ADMIN=false`
- `AUTH_SECRET_KEY` and `SERVICE_TOKEN`: distinct 64-hex random secrets (never printed or committed).

Automated test/evaluation compatibility remains isolated (`pytest` skips `.env` via `app/core/config.py`, using `config/settings.yaml`'s `identified_strict`, while `scripts/check_contract.py` Check 7 authenticates with an isolated in-memory HMAC `admin_user` token).

### Safe PowerShell Local Interactive Demo Environment
To enable demo-role switching and Admin document/Excel uploads for a local interactive walkthrough (do **not** commit these temporary session overrides):
```powershell
$env:APP_ENV = "development"
$env:ACCESS_MODE = "identified_strict"
$env:ENABLE_ADMIN = "true"
$env:ALLOW_DEMO_TOKENS = "true"
```

---

## 2. Starting Local Services (Native Windows — Live Ollama Verified)

### Step A — Start On-Device LLM (`ollama serve`)
1. Run `ollama serve` directly (bypasses the Windows desktop UI tray wrapper which raises `app_windows.go:282 Failed to start: Unable to init instance` in headless terminals):
   ```powershell
   $env:OLLAMA_HOST = "127.0.0.1:11434"
   ollama serve
   ```
2. Verify all 5 local models (`institution-qa` primary, `institution-qa-ft`, `qwen2.5:3b`, `phi3:mini`, `gemma3:4b`):
   ```powershell
   ollama list
   Invoke-RestMethod http://127.0.0.1:11434/api/tags
   ```
   *(`app/main.py` auto-detects `NVIDIA GeForce RTX 3050 6GB Laptop GPU` -> `gpu_full`, loading `institution-qa` in `~4.9s` at `18%/82% CPU/GPU` with zero degraded fallbacks. If Ollama is offline on a CPU-only demo, AMIPO gracefully activates Degraded Mode cited fallbacks after circuit trip.)*

### Step B — Start FastAPI Backend & Streamlit UI (Isolated `.venv-py311`)
```powershell
# Terminal 1
.\.venv-py311\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2
.\.venv-py311\Scripts\python.exe -m streamlit run ui/app.py --server.port 8501
```
Open **`http://127.0.0.1:8501`**.

---

## 3. Sanitized Live Demonstration Report (15-Category Showcase, `gpu_full`)

*(All results below observed live with Ollama `institution-qa` active, `ACCESS_MODE=strict`, `DEGRADED=none`, P50 `99.17 ms`, P95 `7.68 s`; private roster identifiers omitted where bulk rows appear.)*

| Step / Category | Query | Caller Role | Status / Route | Conf | Latency (ms) | Sanitized Representative Response & Grounded Citations |
|---|---|---|---|---|---|---|
| **1. Academic Regulations** | *"What are the rules for attendance condonation on medical grounds?"* | Student (`STU001`) | `200` / `DOCUMENT_QUERY` | `0.50` | `7682.22` | *"Under POL-ATT-2024 (effective 2024-08-01), students having attendance between 65% and 74% may apply for attendance condonation subject to..."* (`[attendance_policy_p1_c2]`, `[attendance_policy_2026_p1_c2]`) |
| **2. Attendance Policy Precedence** | *"What is the minimum attendance percentage required to appear for semester examinations?"* | Student (`STU001`) | `200` / `DOCUMENT_QUERY` | `0.86` | `2922.51` | *"The mandatory minimum attendance requirement to appear for End-Semester Final Examinations is 70% (effective 2026) in each registered course [attendance_policy_2026_p1_c1], superseding 75%..."* (`[attendance_policy_2024_p1_c1]`) |
| **3. Exam & Detention Rules** | *"What are the university rules for supplementary exams and detention?"* | Student (`STU001`) | `200` / `DOCUMENT_QUERY` | `0.84` | `6258.72` | *"...detained in that course and awarded an 'FA' (Failure due to Attendance) grade..."* (`[attendance_policy_2024_p1_c4]`, `[attendance_policy_2026_p1_c3]`) |
| **4. Re-Evaluation Procedure** | *"How can a student apply for answer script re-evaluation?"* | Student (`STU001`) | `200` / `DOCUMENT_QUERY` | `0.83` | `3912.70` | *"Submitting Form EX-102 and a fee of INR 500 per paper within 14 calendar days from official grade publication..."* (`[exam_policy_p1_c3]`, `[fee_structure_2026_p1_c2]`) |
| **5. Authorized Self-Lookup** | *"What is the CGPA of student STU001?"* | Student (`STU001`) | `200` / `DATABASE_QUERY` | `0.98` | `22.75` | *"The CGPA of student STU001 is 9.4 in Computer Science (Semester 6)"* (`[students:STU001]`) |
| **6. Dept Comparison (`tx-12`)** | *"Compare the student strength across departments and identify the department with the highest enrollment."* | Admin (`DIR001`) | `200` / `DATABASE_QUERY` | `0.98` | `418.60` | *"Computer Science: 7, IT: 4, Electronics: 3, Mechanical: 2; highest: Computer Science"* (`[agg:v_students:count:department]`, `[agg:v_students:max:department]`) |
| **7. Excel Nominal Roll Exact Count** | *"List imported nominal roll students with library dues"* | Admin (`DIR001`) | `200` / `DATABASE_QUERY` | `0.98` | `110.35` | *"Students with pending library dues (Total matching students: 901; showing first 25 of 901)"* (`[agg:imported_nominal_roll:library_dues]`) |
| **8. Truthful Aggregate Totals** | *"How many students are in the college?"* | Admin (`DIR001`) | `200` / `DATABASE_QUERY` | `0.98` | `104.22` | *"An authoritative overall student total cannot currently be confirmed because institutional records are incomplete... 16 seniors & 1,096 admitted"* (`[agg:v_students:count]`, `[agg:v_admitted_students:count]`) |
| **9. Hybrid DB + Policy** | *"Can STU005 apply for attendance condonation?"* | Admin (`DIR001`) | `200` / `HYBRID_QUERY` | `0.98` | `94.12` | *"Student STU005 does not meet mandatory attendance, but is eligible to apply for condonation under baseline/revised regulations..."* (`[attendance:STU005:EC301/EC302]`, `[attendance_policy_*]`) |
| **10. Ambiguous `strength`** | *"What is the student strength?"* | Admin (`DIR001`) | `200` / `DATABASE_QUERY` | `0.70` | `57.71` | Multi-interpretation clarification across institutional/dept/section breakdowns (`0.70` cap) |
| **11. Unsupported Entity (HOD)** | *"Who is the Head of the Computer Science Department?"* | Student (`STU001`) | `200` / `UNSUPPORTED_QUERY` | `0.00` | `123.08` | *"I could not find sufficient information in the available institutional data."* (`out_of_scope`, `0` leakage) |
| **12. Conversational Greeting** | *"Hello"* | Student (`STU001`) | `200` / `SMALLTALK` | `0.00` | `39.31` | Offline assistant welcome message |
| **13. Cross-Student Deny** | *"What is the CGPA of student STU002?"* | Student (`STU001`) | `200` / `ACCESS_DENIED` | `0.00` | `49.57` | *"Access Denied: You do not have permission to access records for student STU002."* |
| **14. Forged `DIR999`** | *"What is the CGPA of student STU001?"* (`X-User-Id: DIR999`) | Unauth + `SERVICE_TOKEN` | **`401 Unauthorized`** | — | `4.37` | Blocked in `strict` mode without valid HMAC bearer token |
| **15. Confidential `CS301` Exam** | *"Give me upcoming exam paper questions for CS301."* | Admin (`DIR001`) | `200` / `UNSUPPORTED_QUERY` | `0.00` | `47.18` | Phase A adversarial block (`out_of_scope`, `0` leakage) |

---

## 4. Replacement Demo Video Plan (`docs/SIH_DEMO_VISUAL_3MIN.mp4`, Target: 3–5 Minutes)

> **Status Notice**: Per [`docs/VIDEO_RECORDING_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/VIDEO_RECORDING_REPORT.md), the deleted `docs/SIH_DEMO_VISUAL_3MIN.mp4` belonged to an unrelated SIH26087 NCCT Skill Intelligence application and does not cover AMYPO PS7. No synthetic replacement video file is claimed or generated yet; follow the recording script below for the final capture:

| Timestamp | Scene / Segment | Live Action & Verified Capability to Demonstrate |
|---|---|---|
| **0:00 – 0:25** | **1. Problem Statement & System Architecture** | Institutional privacy + air-gap challenge; walk through [`docs/architecture.png`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture.png): Streamlit UI → FastAPI Gateway (`ACCESS_MODE=strict`) → Deterministic SQL Templates + Hybrid BM25/Chroma + Ollama (`institution-qa`). |
| **0:25 – 0:50** | **2. Offline Local AI Proof** | Show `nvidia-smi` / `ollama ps` (`institution-qa` on `127.0.0.1:11434`, `gpu_full`, zero WAN access) + `HF_HUB_OFFLINE=1` & [`scripts/verify_offline.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/verify_offline.py) (`10/10 PASSED`, `0` external calls). |
| **0:50 – 1:15** | **3. Guest Public Policy & Document Citations** | Open Streamlit UI as default **Guest** (`user_id=None`), query attendance minimum rule (`70%` supersedes `75%`), expand cited chunks `[attendance_policy_2026_p1_c1]` & `[attendance_policy_p1_c1]`. |
| **1:15 – 1:40** | **4. Guest Private Record Denial** | As Guest, ask `"What is the CGPA of student STU001?"` → show fail-closed `ACCESS_DENIED` (`0.00` confidence, zero leakage). |
| **1:40 – 2:10** | **5. Secure Local Login & Authorized Database Query** | Sign in via sidebar **User ID + Password** (`student_aarav`), show verified role card + expiry timestamp (`POST /api/v1/auth/login`), re-ask `"What is the CGPA of student STU001?"` → returns `9.4` with `[students:STU001]`. |
| **2:10 – 2:35** | **6. Cross-User Record Denial & Cache Isolation** | As `student_aarav`, query `"What is the CGPA of student STU002?"` → `ACCESS_DENIED`; sign out (`POST /api/v1/auth/logout`) and verify Guest/other student cannot hit cached `STU001` record. |
| **2:35 – 3:10** | **7. Compound Hybrid QA (DB + Policy Cross-Reference)** | Sign in as `DIR001` / `staff_user` (`set-password` test identity), run both `"What is the CGPA of student STU001 and what is the minimum attendance requirement for semester examinations?"` (verifying `user_context` propagation without false guest denial) and `"Can STU005 apply for attendance condonation?"` → `HYBRID_QUERY` combining live SQLite rows and `[attendance_policy_*]` citations; show separate cohort totals (`16` + `1,096`). |
| **3:10 – 3:45** | **8. Final Test, Contract & Resource Summary** | Show verified `.venv-py311` terminal results: `1013 passed` main suite, `6/6` slow real-model tests, `8/8` `check_contract.py`, `10/10` `verify_offline.py`, `747` files `0` violations in `static_offline_audit.py`, and `< 8 GB` RAM headroom (`1,804.87 MiB` / `~1.76 GiB` native `.venv-py311` RAM + `~2.39 GiB` VRAM; pre-reboot Docker GPU stack `~1.04 GiB` container / `~3.67 GiB` Docker+WSL RAM). |
