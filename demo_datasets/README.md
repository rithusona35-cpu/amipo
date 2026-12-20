# Competition Synthetic Demo Dataset (`demo_datasets/`)

All files in this folder are **100% synthetic** and isolated for live competition ingestion demonstrations:
- `zenith_photonics_2026.pdf` — Synthetic Policy `POL-ZNT-2026` (Effective `2026-09-10`, Version `2.0`, Min CGPA `8.42`, Min Attendance `82%`, Eligible Depts `R&A` and `ECE`, Cleanroom Quota `16 hrs/week`, Monthly Stipend `INR 9,750`, Deadline `2026-09-28`, Late Fee `INR 650`, Dean of Research medical leave up to `4 weeks`).
- `zenith_photonics_2026.csv` — Same-stem CSV verifying collision-free `_csv_<fp6>` chunk IDs alongside the PDF.
- `zenith_students_demo.xlsx` — `5` synthetic student rows (`ZNT2026_001`..`ZNT2026_005`):
  - Eligible for Zenith Photonics (`R&A` or `ECE`, CGPA >= `8.42`, Attendance >= `82%`): **`3`** (`ZNT2026_001` Kiran Natarajan `8.75`, `ZNT2026_002` Meenakshi Iyer `8.55`, `ZNT2026_004` Divya Krishnan `9.10`).
  - Excluded: `ZNT2026_003` (CGPA `7.80 < 8.42`), `ZNT2026_005` (`Mechanical Engineering`, ineligible department).
- **Restore Clean State Between Rehearsals**: See `docs/COMPETITION_RECOVERY_GUIDE.md` Section 2.7 (`backup_pre_v4`).
