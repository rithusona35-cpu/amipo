import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from app.core.orchestrator import default_retriever, answer_question
from app.models.schemas import AskRequest

q = "Is student STU001 eligible for Tier 1 campus placement companies according to policy?"
ans = answer_question(AskRequest(question=q, user_id="student_aarav"))
print("Answer:", ans.answer)
print("Sources:", [s.record_id for s in ans.sources])
