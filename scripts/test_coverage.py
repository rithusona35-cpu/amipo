import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.conversation import extract_turn_entities, process_conversational_turn, session_manager
from app.core.orchestrator import default_sql_executor, get_user_context
from app.core.router import route_query

with open("evaluation/test_cases.json", "r", encoding="utf-8") as f:
    cases = json.load(f)

db_cases = [c for c in cases if c["expected_query_type"] in ("DATABASE_QUERY", "HYBRID_QUERY")]
covered = 0
missing = []

for c in db_cases:
    session_id = f"test_cov_{c['id']}"
    session = session_manager.get_session(session_id)
    if session:
        session.turns.clear()
    for turn in c.get("dialogue_history", []):
        entities = extract_turn_entities(turn["user"])
        entities.update(extract_turn_entities(turn["assistant"]))
        session_manager.record_turn(
            session_id,
            turn["user"],
            turn["user"],
            turn["assistant"],
            turn.get("query_type", "DATABASE_QUERY"),
            entities,
        )
    ctx = get_user_context(c.get("user_id"))
    conv = process_conversational_turn(c["question"], session_id=session_id, user_context=ctx)
    eff_q = conv.effective_question
    decision = route_query(eff_q)
    res = default_sql_executor(eff_q, decision.extracted_slots, user_context=ctx)
    if res is not None and res.row_count > 0:
        covered += 1
    else:
        missing.append((c["id"], c["question"], eff_q, decision.extracted_slots, res.row_count if res else None))

pct = (covered / len(db_cases)) * 100
print(f"Total Database Cases: {len(db_cases)}")
print(f"Covered Cases: {covered} ({pct:.1f}%)")
print(f"Missing Cases: {len(missing)}")
if missing:
    for m in missing:
        print("  Missing:", m)
