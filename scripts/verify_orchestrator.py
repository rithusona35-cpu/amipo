"""Script to manually verify orchestrator question-answering across all categories."""

import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest


def test_question(q: str) -> None:
    print("\n" + "=" * 60)
    print(f"QUESTION: {q}")
    print("=" * 60)

    request = AskRequest(question=q)
    response = answer_question(request)

    print(f"\nANSWER:\n{response.answer}\n")
    print(f"CONFIDENCE: {response.confidence:.2f}")
    print(f"SOURCES ({len(response.sources)}):")
    for idx, s in enumerate(response.sources, 1):
        snippet = s.snippet.replace("\n", " ")
        if len(snippet) > 120:
            snippet = snippet[:120] + "..."
        print(f"  [{idx}] Record ID: {s.record_id}")
        print(f"      Snippet: {snippet}")


if __name__ == "__main__":
    # 1. Document Query
    test_question("What is the minimum attendance requirement to write end-semester exams?")

    # 2. Database Query
    test_question("What is the CGPA of student STU001?")

    # 3. Hybrid Query
    test_question("Can student STU005 get attendance condonation under institutional policy?")

    # 4. Out-of-Domain Query (Short-circuited)
    test_question("What is the capital of France?")
