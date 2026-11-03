"""End-to-end acceptance script for STEP N4.

Workflow:
1. Generates a new institutional PDF policy: hostel_policy.pdf.
2. Uploads it via POST /api/v1/admin/documents as admin_user.
3. Triggers incremental reindexing via POST /api/v1/admin/reindex as admin_user.
4. Asks a question about the new policy via POST /api/v1/ask.
5. Verifies grounded answer and exact citation [hostel_policy.pdf_p1_c0] or similar.
"""

from pathlib import Path
import json
try:
    import pymupdf as fitz
except ImportError:
    import fitz  # type: ignore
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def generate_hostel_policy_pdf(pdf_path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    rect = fitz.Rect(50, 50, 545, 792)

    policy_content = """# Institutional Policy: Student Hostel Regulations and Residential Guidelines
Doc ID: POL-HST-2024
Category: Campus Life & Student Residence
Effective Date: Academic Year 2024-2025

1. Curfew Timings and Movement Restrictions:
All undergraduate residents residing in university hostels must report back to their respective hostels no later than 21:30 (9:30 PM) on weekdays (Monday through Friday) and 22:00 (10:00 PM) on weekends (Saturday and Sunday). Biometric attendance is recorded at hostel entry turnstiles between 21:00 and 21:30. Post-curfew entry requires prior written approval from the Chief Warden.

2. Guest and Visitation Rules:
Day scholars and external visitors are permitted only in the central ground-floor visitor lounges between 16:00 and 19:00. Overnight stay of unauthorized guests in resident rooms is strictly prohibited and attracts a mandatory fine of INR 5,000 along with disciplinary action.

3. Mandatory Quiet Hours:
Mandatory quiet hours are observed across all residential blocks from 22:00 to 06:00 every day. Playing amplified speakers or creating disturbances during quiet hours is strictly prohibited."""

    page.insert_textbox(
        rect,
        policy_content,
        fontsize=11,
        fontname="helv",
        color=(0.1, 0.1, 0.1),
        align=fitz.TEXT_ALIGN_LEFT,
    )
    doc.save(str(pdf_path))
    doc.close()
    print(f"[1] Created new policy PDF: {pdf_path}")


def main():
    temp_dir = Path("data/scratch")
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp_pdf = temp_dir / "hostel_policy.pdf"
    generate_hostel_policy_pdf(temp_pdf)

    # 1. Upload via Admin API
    print("\n[2] Uploading hostel_policy.pdf via POST /api/v1/admin/documents...")
    with open(temp_pdf, "rb") as f:
        pdf_bytes = f.read()

    upload_res = client.post(
        "/api/v1/admin/documents",
        files={"file": ("hostel_policy.pdf", pdf_bytes, "application/pdf")},
        headers={"X-User-Id": "admin_user"},
    )
    print(f"Upload Status Code: {upload_res.status_code}")
    print(f"Upload Response: {upload_res.json()}")
    assert upload_res.status_code == 201
    assert upload_res.json()["filename"] == "hostel_policy.pdf"

    # 2. Trigger Incremental Reindex via Admin API
    print("\n[3] Triggering incremental reindex via POST /api/v1/admin/reindex...")
    reindex_res = client.post(
        "/api/v1/admin/reindex",
        json={"force_rebuild": False},
        headers={"X-User-Id": "admin_user"},
    )
    print(f"Reindex Status Code: {reindex_res.status_code}")
    reindex_data = reindex_res.json()
    print(f"Reindex Summary: {json.dumps(reindex_data, indent=2)}")
    assert reindex_res.status_code == 200
    assert "hostel_policy.pdf" in reindex_data["added_files"] or "hostel_policy.pdf" in reindex_data["updated_files"]

    # 3. Check live ingestion status
    print("\n[4] Checking GET /api/v1/admin/ingestion-status...")
    status_res = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "admin_user"})
    print(f"Ingestion Status: {status_res.json()['document_count']} docs, {status_res.json()['chunk_count']} chunks")
    assert any(f["filename"] == "hostel_policy.pdf" for f in status_res.json()["files"])

    # 4. Ask a question answered from the new policy
    test_question = "What is the curfew timing for undergraduate hostel residents on weekdays?"
    print(f"\n[5] Asking question: '{test_question}'...")
    ask_res = client.post(
        "/api/v1/ask",
        json={"question": test_question, "user_id": "student_aarav"},
    )
    print(f"Ask Status Code: {ask_res.status_code}")
    ask_data = ask_res.json()
    print("\n--- Answer Received ---")
    print(f"Answer: {ask_data['answer']}")
    print(f"Confidence: {ask_data['confidence']}")
    print(f"Sources: {json.dumps(ask_data['sources'], indent=2)}")

    assert ask_res.status_code == 200
    assert "21:30" in ask_data["answer"] or "9:30" in ask_data["answer"]
    assert any("hostel_policy" in s["record_id"] for s in ask_data["sources"])
    print("\nSUCCESS: Document uploaded, reindexed, and accurately answered with valid citation!")


if __name__ == "__main__":
    main()
