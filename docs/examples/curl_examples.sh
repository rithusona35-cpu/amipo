#!/usr/bin/env bash
# =============================================================================
# AMYPO Institutional QA System - cURL Integration Examples (Step E6)
# =============================================================================
# Base URL: http://localhost:8000
# Optional Service Token: export SERVICE_TOKEN="amypo-secret-dev"
# =============================================================================

BASE_URL="http://127.0.0.1:8000"
AUTH_HEADER=""
if [ -n "$SERVICE_TOKEN" ]; then
    AUTH_HEADER="-H \"Authorization: Bearer $SERVICE_TOKEN\""
fi

echo "--- 1. Liveness Probe ---"
curl -s -X GET "$BASE_URL/api/v1/health/liveness" | jq .

echo -e "\n--- 2. Deep Readiness Probe (Database, Vectorstore, LLM) ---"
curl -s -X GET "$BASE_URL/api/v1/health/readiness" | jq .

echo -e "\n--- 3. In-Scope Document Policy Query ---"
curl -s -X POST "$BASE_URL/api/v1/ask" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: req-curl-doc-001" \
  -H "X-User-Id: student_aarav" \
  -d '{
    "question": "What is the minimum attendance required to appear for end semester examinations?",
    "user_id": "student_aarav"
  }' | jq .

echo -e "\n--- 4. In-Scope Relational Database Query (Student Look-up) ---"
curl -s -X POST "$BASE_URL/api/v1/ask" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: req-curl-db-001" \
  -H "X-User-Id: staff_user" \
  -d '{
    "question": "What is the CGPA of student STU001?",
    "user_id": "staff_user"
  }' | jq .

echo -e "\n--- 5. Multi-Turn Session Memory (Pronoun Resolution) ---"
# Turn 1: Establish context
curl -s -X POST "$BASE_URL/api/v1/ask" \
  -H "Content-Type: application/json" \
  -H "X-Session-Id: sess_demo_101" \
  -H "X-User-Id: staff_user" \
  -d '{
    "question": "What courses are taught by Dr. Rajesh Kumar?",
    "user_id": "staff_user"
  }' | jq .

# Turn 2: Follow-up using pronoun
curl -s -X POST "$BASE_URL/api/v1/ask" \
  -H "Content-Type: application/json" \
  -H "X-Session-Id: sess_demo_101" \
  -H "X-User-Id: staff_user" \
  -d '{
    "question": "When does his class meet?",
    "user_id": "staff_user"
  }' | jq .

echo -e "\n--- 6. Out-of-Scope Clean Refusal (Deterministic Fast Rejection) ---"
curl -s -X POST "$BASE_URL/api/v1/ask" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: req-curl-oos-001" \
  -H "X-User-Id: student_aarav" \
  -d '{
    "question": "What is the weather forecast for tomorrow in Tokyo?",
    "user_id": "student_aarav"
  }' | jq .

echo -e "\n--- 7. Near-Scope Unrecorded Fact Clean Refusal ---"
curl -s -X POST "$BASE_URL/api/v1/ask" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: req-curl-trap-001" \
  -H "X-User-Id: student_aarav" \
  -d '{
    "question": "What is the principal mobile phone number?",
    "user_id": "student_aarav"
  }' | jq .

echo -e "\n--- 8. Validation Error (Empty Question -> HTTP 422) ---"
curl -s -i -X POST "$BASE_URL/api/v1/ask" \
  -H "Content-Type: application/json" \
  -d '{
    "question": ""
  }'

echo -e "\n--- 9. Submit User Feedback ---"
curl -s -X POST "$BASE_URL/api/v1/feedback" \
  -H "Content-Type: application/json" \
  -d '{
    "request_id": "req-curl-doc-001",
    "rating": 5,
    "feedback_text": "Accurately cited regulation 4.1."
  }' | jq .
