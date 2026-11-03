"""Export OpenAPI Specification and Postman Collection (Step C10).

Exports:
1. openapi.yaml: Complete OpenAPI 3.1.0 schema containing ALL routes (/api/v1/health, /api/v1/ask, /api/v1/feedback, /api/v1/admin/*).
2. docs/postman_collection.json: Complete Postman v2.1.0 collection with pre-configured requests, headers, and sample payloads.
"""

import json
from pathlib import Path
import sys
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import app

def export_all():
    schema = app.openapi()
    
    # 1. Export openapi.yaml
    openapi_path = PROJECT_ROOT / "openapi.yaml"
    with open(openapi_path, "w", encoding="utf-8") as f:
        yaml.dump(schema, f, sort_keys=False, allow_unicode=True)
    print(f"Exported openapi.yaml with {len(schema.get('paths', {}))} endpoints:")
    for path, methods in schema.get("paths", {}).items():
        for m in methods.keys():
            print(f"  [{m.upper()}] {path}")

    # 2. Build Postman Collection v2.1.0 with 12 comprehensive requests
    base_url = "{{baseUrl}}"
    
    postman_items = [
        # 1. Health Liveness
        {
            "name": "[Health] Liveness Probe",
            "request": {
                "method": "GET",
                "header": [],
                "url": {"raw": f"{base_url}/api/v1/health/liveness", "host": ["{{baseUrl}}"], "path": ["api", "v1", "health", "liveness"]},
                "description": "Fast process heartbeat probe returning uptime and memory status."
            },
            "response": []
        },
        # 2. Health Readiness
        {
            "name": "[Health] Readiness Probe",
            "request": {
                "method": "GET",
                "header": [],
                "url": {"raw": f"{base_url}/api/v1/health/readiness", "host": ["{{baseUrl}}"], "path": ["api", "v1", "health", "readiness"]},
                "description": "Comprehensive readiness probe verifying SQLite, ChromaDB, and local Ollama daemon."
            },
            "response": []
        },
        # 3. Base Health
        {
            "name": "[Health] Service Status",
            "request": {
                "method": "GET",
                "header": [],
                "url": {"raw": f"{base_url}/api/v1/health", "host": ["{{baseUrl}}"], "path": ["api", "v1", "health"]},
                "description": "Standard service health check endpoint."
            },
            "response": []
        },
        # 4. Ask: Document Policy Query
        {
            "name": "[Ask] Document Policy Query (Attendance Regulations)",
            "request": {
                "method": "POST",
                "header": [{"key": "Content-Type", "value": "application/json", "type": "text"}],
                "url": {"raw": f"{base_url}/api/v1/ask", "host": ["{{baseUrl}}"], "path": ["api", "v1", "ask"]},
                "body": {
                    "mode": "raw",
                    "raw": json.dumps({
                        "question": "What is the minimum attendance requirement to write end-semester examinations?",
                        "user_id": "STU001"
                    }, indent=2),
                    "options": {"raw": {"language": "json"}}
                },
                "description": "Queries institutional document regulations with grounded citations."
            },
            "response": []
        },
        # 5. Ask: Relational Database Query
        {
            "name": "[Ask] Relational Query (Student CGPA)",
            "request": {
                "method": "POST",
                "header": [{"key": "Content-Type", "value": "application/json", "type": "text"}],
                "url": {"raw": f"{base_url}/api/v1/ask", "host": ["{{baseUrl}}"], "path": ["api", "v1", "ask"]},
                "body": {
                    "mode": "raw",
                    "raw": json.dumps({
                        "question": "What is the CGPA and academic standing of student STU001?",
                        "user_id": "STU001"
                    }, indent=2),
                    "options": {"raw": {"language": "json"}}
                },
                "description": "Executes template-constrained SQL over canonical view v_students."
            },
            "response": []
        },
        # 6. Ask: Placement Eligibility
        {
            "name": "[Ask] Placement Eligibility (Company Criteria Check)",
            "request": {
                "method": "POST",
                "header": [{"key": "Content-Type", "value": "application/json", "type": "text"}],
                "url": {"raw": f"{base_url}/api/v1/ask", "host": ["{{baseUrl}}"], "path": ["api", "v1", "ask"]},
                "body": {
                    "mode": "raw",
                    "raw": json.dumps({
                        "question": "Is student STU001 eligible for campus placement drives according to policy?",
                        "user_id": "STU001"
                    }, indent=2),
                    "options": {"raw": {"language": "json"}}
                },
                "description": "Evaluates CDC placement criteria against student CGPA, arrears, and department."
            },
            "response": []
        },
        # 7. Ask: Hybrid Cross-Reference
        {
            "name": "[Ask] Hybrid Query (Attendance Condonation)",
            "request": {
                "method": "POST",
                "header": [{"key": "Content-Type", "value": "application/json", "type": "text"}],
                "url": {"raw": f"{base_url}/api/v1/ask", "host": ["{{baseUrl}}"], "path": ["api", "v1", "ask"]},
                "body": {
                    "mode": "raw",
                    "raw": json.dumps({
                        "question": "Can student STU005 apply for medical condonation under academic regulations?",
                        "user_id": "STU005"
                    }, indent=2),
                    "options": {"raw": {"language": "json"}}
                },
                "description": "Combines student attendance percentage with policy condonation fee and rules."
            },
            "response": []
        },
        # 8. Ask: Student RBAC Isolation
        {
            "name": "[Ask] Access Control (Student Viewing Own Record)",
            "request": {
                "method": "POST",
                "header": [
                    {"key": "Content-Type", "value": "application/json", "type": "text"},
                    {"key": "X-User-Id", "value": "STU001", "type": "text"}
                ],
                "url": {"raw": f"{base_url}/api/v1/ask", "host": ["{{baseUrl}}"], "path": ["api", "v1", "ask"]},
                "body": {
                    "mode": "raw",
                    "raw": json.dumps({
                        "question": "Show my registered courses and attendance breakdown.",
                        "user_id": "STU001"
                    }, indent=2),
                    "options": {"raw": {"language": "json"}}
                },
                "description": "Enforces strict RBAC student record isolation."
            },
            "response": []
        },
        # 9. Feedback Submission
        {
            "name": "[Feedback] Submit Grounded Answer Rating",
            "request": {
                "method": "POST",
                "header": [{"key": "Content-Type", "value": "application/json", "type": "text"}],
                "url": {"raw": f"{base_url}/api/v1/feedback", "host": ["{{baseUrl}}"], "path": ["api", "v1", "feedback"]},
                "body": {
                    "mode": "raw",
                    "raw": json.dumps({
                        "question": "What is the minimum attendance requirement to write end-semester exams?",
                        "answer": "The mandatory minimum attendance requirement to appear for End-Semester Final Examinations is 70% [attendance_policy_2026_p1_c1].",
                        "user_id": "STU001",
                        "rating": 1,
                        "comment": "Accurate response with valid citation."
                    }, indent=2),
                    "options": {"raw": {"language": "json"}}
                },
                "description": "Persists user feedback ratings and comments for continuous quality tracking."
            },
            "response": []
        },
        # 10. Admin Ingestion Status
        {
            "name": "[Admin] Ingestion Status & Manifest",
            "request": {
                "method": "GET",
                "header": [
                    {"key": "X-User-Id", "value": "admin_user", "type": "text"}
                ],
                "url": {"raw": f"{base_url}/api/v1/admin/ingestion-status", "host": ["{{baseUrl}}"], "path": ["api", "v1", "admin", "ingestion-status"]},
                "description": "Returns live document count, chunk count, ChromaDB collection count, and manifest."
            },
            "response": []
        },
        # 11. Admin Trigger Reindex
        {
            "name": "[Admin] Trigger Incremental Reindexing",
            "request": {
                "method": "POST",
                "header": [
                    {"key": "Content-Type", "value": "application/json", "type": "text"},
                    {"key": "X-User-Id", "value": "admin_user", "type": "text"}
                ],
                "url": {"raw": f"{base_url}/api/v1/admin/reindex", "host": ["{{baseUrl}}"], "path": ["api", "v1", "admin", "reindex"]},
                "body": {
                    "mode": "raw",
                    "raw": json.dumps({"force_rebuild": False}, indent=2),
                    "options": {"raw": {"language": "json"}}
                },
                "description": "Triggers hash-based incremental document reindexing into ChromaDB and BM25."
            },
            "response": []
        },
        # 12. Admin Upload Document
        {
            "name": "[Admin] Upload Policy Document",
            "request": {
                "method": "POST",
                "header": [
                    {"key": "X-User-Id", "value": "admin_user", "type": "text"}
                ],
                "url": {"raw": f"{base_url}/api/v1/admin/documents", "host": ["{{baseUrl}}"], "path": ["api", "v1", "admin", "documents"]},
                "body": {
                    "mode": "formdata",
                    "formdata": [
                        {
                            "key": "file",
                            "type": "file",
                            "src": "data/documents/hostel_policy.pdf"
                        }
                    ]
                },
                "description": "Uploads and validates a new policy PDF, TXT, CSV, or MD file."
            },
            "response": []
        }
    ]

    postman_collection = {
        "info": {
            "_postman_id": "c10-local-qa-system-postman",
            "name": "Local Institutional QA System API (PS7)",
            "description": "Production Postman collection for Local Institutional Database Question-Answering System. Includes 12 pre-configured requests covering Health, Grounded QA, Access Control, Feedback, and Admin Operations.",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
        },
        "variable": [
            {
                "key": "baseUrl",
                "value": "http://127.0.0.1:8000",
                "type": "string"
            },
            {
                "key": "adminKey",
                "value": "admin-secret-dev",
                "type": "string"
            }
        ],
        "item": postman_items
    }

    docs_dir = PROJECT_ROOT / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    postman_path = docs_dir / "postman_collection.json"
    with open(postman_path, "w", encoding="utf-8") as f:
        json.dump(postman_collection, f, indent=2)
    print(f"\nExported Postman Collection to {postman_path} with {len(postman_items)} requests.")

    # 3. Validate OpenAPI Schema
    required_paths = [
        "/api/v1/health",
        "/api/v1/health/liveness",
        "/api/v1/health/readiness",
        "/api/v1/ask",
        "/api/v1/feedback",
        "/api/v1/admin/documents",
        "/api/v1/admin/reindex",
        "/api/v1/admin/ingestion-status",
    ]
    missing = [p for p in required_paths if p not in schema.get("paths", {})]
    if missing:
        print(f"[ERROR] OpenAPI schema missing endpoints: {missing}")
        sys.exit(1)
    else:
        print(f"[SUCCESS] All {len(required_paths)} required API endpoints validated in openapi.yaml.")

if __name__ == "__main__":
    export_all()

