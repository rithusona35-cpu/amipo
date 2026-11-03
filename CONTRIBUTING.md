# Contributing to Local Institutional QA System

Thank you for your interest in contributing to the **Local Institutional Database Question-Answering System**. This guide provides development standards, offline principles, testing procedures, and pull request requirements.

---

## 🔒 Cardinal Rule: 100% Offline & Privacy-First

Every contribution must adhere strictly to these non-negotiable architectural constraints:
1. **Zero Cloud APIs**: Never introduce external cloud API dependencies (OpenAI, Anthropic, Google Gemini, Pinecone, etc.).
2. **Zero Telemetry**: All database engines, model loaders, and libraries must have telemetry explicitly disabled.
3. **Hard 8GB RAM Ceiling**: All code, model weights, and indexing pipelines must operate concurrently under an 8.0 GB RAM ceiling.
4. **No Free-Form Raw SQL Execution**: Relational database operations must execute via parameterized, whitelisted SQL templates with slot bounds validation.

---

## 🛠️ Development Setup

1. **Clone and Virtual Environment**:
   ```bash
   git clone <repo-url>
   cd amipo
   python -m venv venv
   source venv/bin/activate  # On Windows: .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   pip install pytest-cov flake8
   ```

2. **Initialize Local Database & Ingest Docs**:
   ```bash
   python -m app.database.init_db
   python -m app.ingestion.run_ingestion
   ```

3. **Verify Local Model**:
   Ensure Ollama is installed and running locally with the target model:
   ```bash
   ollama pull phi3:mini
   ollama serve
   ```

---

## 🧪 Testing Standards & Code Quality

Before opening any Pull Request, you must verify that all automated test suites pass and maintain minimum test coverage:

```bash
# 1. Run all unit and integration tests
pytest -v

# 2. Run coverage check (Minimum 85% overall coverage required)
pytest --cov=app --cov-fail-under=80 --cov-report=term-missing

# 3. Run RAM benchmark under load
python scripts/benchmark_ram.py

# 4. Verify 100% offline socket isolation
python scripts/verify_offline_mode.py
```

---

## 📐 PR Checklist

When submitting a pull request, ensure your branch satisfies:
- [ ] Conforms to PEP 8 styling.
- [ ] No unhandled exceptions reach the user or API client (all endpoints return clean typed JSON).
- [ ] Every request traces end-to-end via `request_id` from HTTP headers down to SQLite `query_log`.
- [ ] Parameterized queries only (no f-strings into SQL).
- [ ] Regression tests added for every new feature or bug fix.
- [ ] All 50+ pytest unit and integration tests pass.
