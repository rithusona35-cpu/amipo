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

def order_chunks_cluster(chunks: List[DummyChunk], margin: float = 0.04) -> List[DummyChunk]:
    if not chunks:
        return []
    # 1. Initial sort by exact relevance descending
    by_score = sorted(chunks, key=lambda c: c.score, reverse=True)

    # 2. Group into near-equal clusters
    clusters: List[List[DummyChunk]] = []
    current_cluster: List[DummyChunk] = [by_score[0]]

    for c in by_score[1:]:
        # If within margin of the cluster head (highest score in cluster)
        if current_cluster[0].score - c.score <= margin:
            current_cluster.append(c)
        else:
            clusters.append(current_cluster)
            current_cluster = [c]
    if current_cluster:
        clusters.append(current_cluster)

    # 3. Within each cluster, sort by authority (1 < 2 < 3 < 4), then newer recency, then exact score
    result: List[DummyChunk] = []
    for cluster in clusters:
        cluster.sort(key=lambda c: (
            c.authority_rank or 1,
            -date_num(c.effective_date),
            -c.score,
        ))
        result.extend(cluster)
    return result

# Test 1 from test_doc_quality:
c_pol = DummyChunk("chunk_pol_1", 0.78, 1, "2024-08-01")
c_faq = DummyChunk("chunk_faq_1", 0.80, 2, "2024-09-01")
c_log = DummyChunk("chunk_log_1", 0.79, 4, "2024-01-01")

s = order_chunks_cluster([c_faq, c_log, c_pol], margin=0.04)
print("Order:", [x.chunk_id for x in s])
assert [x.chunk_id for x in s] == ["chunk_pol_1", "chunk_faq_1", "chunk_log_1"]

# Test 2 from test_doc_quality:
c_2024 = DummyChunk("chunk_2024", 0.75, 1, "2024-08-01")
c_2026 = DummyChunk("chunk_2026", 0.75, 1, "2026-08-01")
s2 = order_chunks_cluster([c_2024, c_2026], margin=0.04)
print("Order 2:", [x.chunk_id for x in s2])
assert [x.chunk_id for x in s2] == ["chunk_2026", "chunk_2024"]

# Test 3: Large difference (0.95 vs 0.70)
c_high = DummyChunk("chunk_high", 0.95, 3, "2023-01-01")
c_low = DummyChunk("chunk_low", 0.70, 1, "2026-08-01")
s3 = order_chunks_cluster([c_low, c_high], margin=0.04)
print("Order 3:", [x.chunk_id for x in s3])
assert [x.chunk_id for x in s3] == ["chunk_high", "chunk_low"]
print("All assertions passed!")

