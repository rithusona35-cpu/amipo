import pytest
from app.core.query_spec import split_multi_intent_query
from app.llm.prompts import build_user_prompt
from types import SimpleNamespace

@pytest.mark.parametrize("left,right", [
    ("State the evening curfew","the refundable security deposit"),
    ("Give the salary for a placement drive","the visitor curfew"),
    ("List the annual tuition fee","the number of students admitted"),
])
def test_independent_subjects(left,right):
    assert split_multi_intent_query(left+" and "+right)==[left,"What is "+right]

@pytest.mark.parametrize("query", [
    "List the students with high CGPA and the attendance details for them",
    "Give my salary and the curfew for my hostel",
    "Compare the hostel rent and the number of beds",
    "Give STU777's CGPA and the attendance for that student",
])
def test_shared_context_is_preserved(query):
    assert split_multi_intent_query(query)==[query]

def test_fee_prompt_uses_current_row_and_does_not_invent_cutoffs():
    chunk=SimpleNamespace(chunk_id="new_p2_c1",document_type="policy",source_file="new.pdf",
                          text="| Marine lab | Term | INR 316 |",effective_date="2028")
    text=build_user_prompt("What is the lab fee for the exam?",[chunk])
    assert "[new_p2_c1]" in text and chunk.text in text
    assert "75%" not in text and "70%" not in text
    assert text.rindex("What is the lab fee")>text.index(chunk.text)
