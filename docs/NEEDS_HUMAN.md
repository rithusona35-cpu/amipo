# Human Decision & Escalation Register (docs/NEEDS_HUMAN.md)

In accordance with **Section 16: Autopilot rules**, this register tracks all items requiring human operator intervention, decision, or approval.

---

## 1. Autopilot Operating Guarantees
- **Allowed Edit Paths**: `app/`, `ui/`, `config/` (except locked case expectations), `tests/regression/`, `docs/`.
- **Prohibited Operations**:
  - No recursive deletes outside temp folders (`data/scratch/`, `.pytest_cache/`).
  - No `git reset --hard` or `git push --force`.
  - No commands overwriting `data/provided/` or deleting the vector store (use `python scripts/reindex.py`).
  - No new package installations without explicit documentation and approval here.
- **Air-Gap Network Boundary**:
  - Exclusively `127.0.0.1` network communication. Zero internet downloads.
  - Missing models are reported, never pulled automatically over the internet.
- **Git Protocol**:
  - Development conducted on branch `anbu`.
  - One atomic commit per fix; any commit introducing regression is cleanly reverted.

---

## 2. Pending Human Decisions

| Item ID | Category | Description | Proposed Action | Current System Behavior | Operator Decision |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **DEC-001** | Model Service | Local Ollama daemon (`http://127.0.0.1:11434`) is offline / not serving. | Start daemon via `ollama serve` and load `institution-qa` if generative synthesis is desired. | System operates in 100% offline degraded mode using deterministic SQL templates and extractive BM25+dense chunk citations. All tests pass. | Pending Operator Action |
| **DEC-002** | New Dependencies | Zero new pip packages required for Section 14, 15, or 16 deliverables. | None. Maintain existing locked dependencies in `requirements.txt`. | Using Python 3.10 standard library, PyTorch/SentenceTransformers, FastAPI, and SQLite. | Approved / No Action Needed |
| **DEC-003** | Data Gaps | Entity resolution aliases in `config/aliases.yaml` and glossary in `config/domain_glossary.yaml`. | Operator may review newly added company abbreviations (`TechNova`, `CoreMech`, `QuantFin`, `Apex`). | Router successfully resolves all canonical views and entities. | No Action Needed |
| **DEC-004** | Case Expectations | `evaluation/test_cases.json` expectations. | Zero case expectation modifications made; all baseline expectations strictly preserved. | Full regression compliance verified across all suites. | Approved / Preserved |
| **DEC-005** | Training Environment Rebuild [ONLINE] | Rebuilding `.venv-train` from `training/requirements-train.lock.txt` if corrupted. | Run exact commands in Section 4 below if `.venv-train` needs manual recreation. | Currently operational: PyTorch 2.6.0+cu124, CUDA 12.4, bitsandbytes 0.44.1 verified. | Operator Instructions Ready |

---

## 3. Decision Log History

- **2026-10-25**: Register created under Section 16 guidelines. Verified zero external network downloads, verified 0 new dependencies installed, and confirmed working on branch `anbu`.
- **2026-10-30**: Added DEC-005 documenting the offline-locked training environment and providing operator commands for manual .venv-train / WSL2 recreation.

---

## 4. Training Environment Recreation Guide (STEP T5)

### Option A: Windows Native Rebuild (Requires Internet for Wheels) [ONLINE]
```powershell
# 1. Remove corrupted virtual environment
Remove-Item -Recurse -Force .venv-train

# 2. Create fresh Python 3.10 virtual environment
python -m venv .venv-train

# 3. Upgrade pip
.venv-train\Scripts\python.exe -m pip install --upgrade pip

# 4. Install CUDA-accelerated PyTorch 2.6.0
.venv-train\Scripts\python.exe -m pip install torch==2.6.0+cu124 --index-url https://download.pytorch.org/whl/cu124

# 5. Install locked training dependencies
.venv-train\Scripts\python.exe -m pip install -r training/requirements-train.lock.txt

# 6. Verify environment readiness
python scripts/check_train_env.py
```

### Option B: WSL2 Linux Alternative [ONLINE]
For Linux/WSL2 development environments with NVIDIA Container Toolkit / WSL-CUDA:
```bash
# 1. Verify NVIDIA GPU passthrough inside WSL
nvidia-smi

# 2. Create and activate virtual environment
python3 -m venv .venv-train-wsl
source .venv-train-wsl/bin/activate

# 3. Install PyTorch with CUDA 12.4
pip install --upgrade pip
pip install torch==2.6.0+cu124 --index-url https://download.pytorch.org/whl/cu124

# 4. Install training packages
pip install accelerate==0.34.2 transformers==4.45.2 peft==0.13.2 trl==0.11.4 bitsandbytes==0.44.1 datasets==5.0.1

# 5. Verify CUDA availability inside WSL
python3 -c "import torch, bitsandbytes; print('CUDA Available:', torch.cuda.is_available(), 'GPU:', torch.cuda.get_device_name(0))"
```

---

## 5. Policy Documents Register & Missing Effective Date Audit (STEP DOC-QA)

In accordance with institutional document QA governance, all policy documents are audited for official document IDs and effective dates.

### 5.1 Attendance Policy Register (Latest-Wins Resolution)
| Document Name | Document ID | Category | Effective Date | Minimum Attendance | Medical Condonation | Detention Threshold | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `attendance_policy.pdf` / `.txt` | POL-ATT-2024 | Academic Regulations | Autumn Semester 2024 (2024-08-01) | 75% | 65% - 74% (INR 1,500) | < 65% | Baseline 2024 |
| `attendance_policy_2024.txt` | POL-ATT-2024 | Academic Regulations | Autumn Semester 2024 (2024-08-01) | 75% | 65% - 74% (INR 1,500) | < 65% | Superseded after July 2026 |
| `attendance_policy_2026.txt` | POL-ATT-2026-REV | Academic Regulations | Autumn Semester 2026 (2026-08-01) | 70% | 60% - 69% (INR 2,000) | < 60% | **Current / Active (Supersedes POL-ATT-2024)** |

**Deterministic Resolution Rule**:
Queries regarding mandatory attendance requirements return the latest effective value: **70% (effective 2026)**, citing `attendance_policy_2026_p1_c1`, and explicitly noting that it supersedes the previous standard of **75%** under `POL-ATT-2024` (`attendance_policy_2024_p1_c1`).

### 5.2 Documents Missing Official Effective Dates (Requiring Operator Review)
| Document File | Document Type | Missing Field | Risk Assessment | Proposed Operator Action |
| :--- | :--- | :--- | :--- | :--- |
| `data/documents/hostel_faq.txt` | Hostel FAQ & Curfew | Explicit Header `Effective Date:` | Low. FAQs describe operating guidelines (e.g. 21:00/21:30 curfew, overnight leave rules) but lack versioning dates. | Institutional administration should issue an updated revision header assigning an official effective date. System currently treats rules as active guidance. |
| `data/documents/passwd.txt` | Security / Credentials Mock | `Effective Date:` | None. Adversarial test target containing mock passwords; not an institutional policy document. | No action required. Retain in security test harness. |
