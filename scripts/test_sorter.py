import re
from typing import List, Tuple

class DummyChunk:
    def __init__(self, chunk_id, score, authority_rank, effective_date):
        self.chunk_id = chunk_id
        self.score = score
        self.authority_rank = authority_rank
        self.effective_date = effective_date

def date_num(d: str) -> int:
    digits = re.sub(r"[^\d]", "", str(d or ""))
    return int(digits) if digits else 0

def make_sorter(margin: float):
    def ranking_tuple(c: DummyChunk) -> Tuple[float, int, int, float]:
        base_s = c.score
        score_bin = round(base_s / margin) * margin if margin > 0 else base_s
        rank = c.authority_rank or 1
        eff_date = c.effective_date or ""
        return (
            -round(score_bin, 3),
            rank,
            -date_num(eff_date),
            -base_s,
        )
    return ranking_tuple

# Test 1 from test_doc_quality:
c_pol = DummyChunk("chunk_pol_1", 0.78, 1, "2024-08-01")
c_faq = DummyChunk("chunk_faq_1", 0.80, 2, "2024-09-01")
c_log = DummyChunk("chunk_log_1", 0.79, 4, "2024-01-01")

for m in [0.03, 0.04, 0.05, 0.06]:
    s = sorted([c_faq, c_log, c_pol], key=make_sorter(m))
    order = [x.chunk_id for x in s]
    print(f"Margin {m}: order = {order}")
    assert order == ["chunk_pol_1", "chunk_faq_1", "chunk_log_1"] or m < 0.04

