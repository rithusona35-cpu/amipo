# AMYPO PS7 — Final Submission Checklist (All 9 Official Deliverables)

| # | Official Deliverable | Repository / Archive Artifact | Status |
|---:|---|---|---|
| **1** | Git repository with readable commit history | https://github.com/rithusona35-cpu/amipo (`HEAD: 75e5c2f472e0ff7bb8497a2e0d715e1a027e238c`, CI [`50650721164`](https://github.com/rithusona35-cpu/amipo/actions/runs/50650721164) `success`) | **READY** |
| **2** | README with exact setup & startup instructions | [README.md](../README.md) (GPU + CPU-only commands, verified V4 metrics, limitations) | **READY** |
| **3** | Dockerfile & Docker Compose one-command startup | [Dockerfile](../Dockerfile), [docker-compose.yml](../docker-compose.yml) *(Chroma `0.4.24` rebuild caveat disclosed)* | **READY (DISCLOSED)** |
| **4** | OpenAPI YAML / Postman collection | [docs/postman_collection.json](postman_collection.json) (live FastAPI `/openapi.json` also served at `:8000`) | **READY** |
| **5** | Architecture diagram (PNG / PDF) | [docs/architecture.png](architecture.png), [docs/architecture.pdf](architecture.pdf) | **READY** |
| **6** | Model / technique card | [docs/MODEL_CARD.md](MODEL_CARD.md), [docs/SELF_BUILT_MODEL.md](SELF_BUILT_MODEL.md), [docs/TRAINING_DATA.md](TRAINING_DATA.md) | **READY** |
| **7** | Official evaluation harness report | [docs/AMYPO_OFFICIAL_EVALUATION_REPORT.md](AMYPO_OFFICIAL_EVALUATION_REPORT.md), [docs/EVALUATION_REPORT.md](EVALUATION_REPORT.md) *(external organizer harness not bundled)* | **READY (DISCLOSED)** |
| **8** | 3–5 min end-to-end demo video | [docs/brief/amipo_ps7_live_showcase_demo.mp4](brief/amipo_ps7_live_showcase_demo.mp4) (`4.85 MB`, secret-screened; legacy pre-V4 banner disclosed) | **READY (DISCLOSED)** |
| **9** | One-page final approach summary | [docs/FINAL_ONE_PAGE_SUMMARY.md](FINAL_ONE_PAGE_SUMMARY.md), [docs/COMPETITION_JUDGES_BRIEF.md](COMPETITION_JUDGES_BRIEF.md) | **READY** |

## Official Final Submission Package (`dist/`, Excluded from Git)
- **Latest Final Frozen Archive**: `dist/AMYPO_PS7_OFFICIAL_FINAL_SUBMISSION_v4.zip` (with `.sha256` and `.manifest.json`; supersedes `v3` while preserving all earlier versions)
- **Preserved Earlier Official Archives**: `AMYPO_PS7_OFFICIAL_FINAL_SUBMISSION.zip`, `AMYPO_PS7_OFFICIAL_FINAL_SUBMISSION_v2.zip` (`c1825654...`), `AMYPO_PS7_OFFICIAL_FINAL_SUBMISSION_v3.zip` (`6e94c772daaccbd2ca11734c05c377d7837400ee3af78824a88b7fef997bcb27`)

## Preserved Earlier Frozen Archives (`dist/`, Excluded from Git)
- `AMYPO_PS7_FINAL_COMPETITION_PROTOTYPE.zip` — `16,949,978` B | SHA-256 `de738356ef6066f08cef7f67d6d1c65b1caeb3a3f45aefc0cde7d702638388f9`
- `AMYPO_PS7_FINAL_COMPETITION_PROTOTYPE_v2.zip` — `15,152,685` B | SHA-256 `91fc6af733b7aee157f59fb183033ac6401662f09e8417da68ef1f4ba7c64d4b`
- `AMYPO_PS7_FINAL_COMPETITION_PROTOTYPE_v3.zip` — `14,928,266` B | SHA-256 `c446b640697c55fd5c7d67571a6c173ef67b5b364f6e218179977ec4787c048f`
- `AMYPO_PS7_FINAL_COMPETITION_PROTOTYPE_v4.zip` — `14,926,863` B | SHA-256 `745b620528300950be42d3870682a930be4d21a2a964aa67ddc98c4aba9f8e92`
- `AMYPO_PS7_FINAL_CPU_EDITION_v1.zip` — `14,937,519` B | SHA-256 `ad3212d3bd71583ccd3a16eb17fb96e9a680c24cc7c224c2d6ee3400b575ea73`

*(External runtime prerequisites excluded from ZIPs: Python 3.11 `.venv-py311`, `models/all-MiniLM-L6-v2`, Ollama binary + `institution-qa` weights, and local `.env`.)*

## Final Verdict
**`DEMO READY WITH DISCLOSURES`**
