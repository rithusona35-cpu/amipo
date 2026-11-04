# Local Offline Institutional QA System: Screen Recording & Development Walkthrough

This document records the video demonstration assets and development walkthrough of the **AMYPO Local Offline Institutional Database & Regulations QA Assistant**.

---

## 1. Video Recordings & File Paths

### Primary Video 1: 3-Minute Comprehensive HD Demonstration (`.mp4`)
A full high-definition 3-minute continuous walkthrough demonstrating offline air-gapped QA, SQLite database queries, policy PDF retrieval, confidence scores, and citation grounding badges.

- **File Name**: `SIH_DEMO_VISUAL_3MIN.mp4` (18.4 MB)
- **Local Path**: [`docs/SIH_DEMO_VISUAL_3MIN.mp4`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/SIH_DEMO_VISUAL_3MIN.mp4)
- **Artifact Path**: `C:\Users\AnbuRithu\.gemini\antigravity-ide\brain\64db5e05-3094-4cd0-a060-03f75409bba2\SIH_DEMO_VISUAL_3MIN.mp4`

---

### Primary Video 2: Live Browser Interactive Testing Session (`.webp`)
Live animated screen recording captured directly from the local browser testing session against the Streamlit user interface (`http://localhost:8501`), submitting and inspecting queries in real time.

- **File Name**: `model_demo_testing_1792670199659.webp` (7.6 MB)
- **Artifact Path**: `C:\Users\AnbuRithu\.gemini\antigravity-ide\brain\64db5e05-3094-4cd0-a060-03f75409bba2\model_demo_testing_1792670199659.webp`

---

## 2. Key System Development Features Shown in the Recording

1. **100% Offline Air-Gapped Architecture**: Local SQLite (`institution.db`), local ChromaDB vectorstore with 58 chunks, and quantized 4-bit local LLM (`institution-qa:latest`).
2. **Policy Document RAG with Grounded Provenance**: Multi-document temporal reconciliation (`attendance_policy_2024` vs `attendance_policy_2026`) with bracketed chunk citations (`[attendance_policy_2026_p1_c1]`).
3. **Sub-100ms Relational Database Retrieval**: Instant SQL execution for student transcripts (`STU001` Aarav Sharma, CGPA 9.4) in **0.071s** citing `[student_by_id:row_1]`.
4. **Entity Ambiguity Disambiguation**: Safely identifies multiple matches for generic names ("Rohan") and prompts for student ID clarification.
5. **Adversarial Security & Read-Only Defense**: Intercepts destructive SQL injection attacks (`DROP TABLE students; --`) with strict read-only safety refusals.
