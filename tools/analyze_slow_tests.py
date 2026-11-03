import importlib.util
import inspect
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.router import route_query, QueryType

def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

# 1. test_domain_check_regression
td = load_module("test_domain_check_regression", PROJECT_ROOT / "tests" / "regression" / "test_domain_check_regression.py")
classes = [
    td.TestDomain1Attendance,
    td.TestDomain2Examinations,
    td.TestDomain3Placements,
    td.TestDomain4Hostel,
    td.TestDomain5CalendarAndRecords,
]

domain_doc_queries = []
for cls in classes:
    for name, method in inspect.getmembers(cls, predicate=inspect.isfunction):
        if name.startswith("test_"):
            src = inspect.getsource(method)
            for line in src.splitlines():
                if 'q = "' in line:
                    q = line.split('q = "')[1].split('"')[0]
                    dec = route_query(q)
                    if dec.query_type in (QueryType.DOCUMENT_QUERY, QueryType.HYBRID_QUERY):
                        domain_doc_queries.append((f"{cls.__name__}::{name}", q, dec.query_type.value))

print(f"test_domain_check_regression doc queries calling real LLM: {len(domain_doc_queries)} / 25")
for item in domain_doc_queries:
    print(f"  {item[0]}: {item[1]} ({item[2]})")

# 2. test_step_false_refusals
with open(PROJECT_ROOT / "tests" / "regression" / "test_step_false_refusals.py", encoding="utf-8") as f:
    src_fr = f.read()

fr_matches = re.findall(r'\("([^"]+)",\s*"([^"]+)"\)', src_fr)
fr_doc_queries = []
for dom, q in fr_matches:
    dec = route_query(q)
    if dec.query_type in (QueryType.DOCUMENT_QUERY, QueryType.HYBRID_QUERY):
        fr_doc_queries.append((dom, q, dec.query_type.value))

print(f"\ntest_step_false_refusals doc queries calling real LLM: {len(fr_doc_queries)} / {len(fr_matches)}")
for item in fr_doc_queries:
    print(f"  {item[0]}: {item[1]} ({item[2]})")

# 3. test_step_routing
tsr = load_module("test_step_routing", PROJECT_ROOT / "tests" / "regression" / "test_step_routing.py")
routing_doc_queries = []
for q in tsr.PARAPHRASES:
    dec = route_query(q)
    if dec.query_type in (QueryType.DOCUMENT_QUERY, QueryType.HYBRID_QUERY):
        routing_doc_queries.append((q, dec.query_type.value))

print(f"\ntest_step_routing doc queries calling real LLM: {len(routing_doc_queries)} / {len(tsr.PARAPHRASES)}")
for item in routing_doc_queries:
    print(f"  {item[0]} ({item[1]})")

total_real_llm_calls = len(domain_doc_queries) + len(fr_doc_queries) + len(routing_doc_queries)
print(f"\nTOTAL REAL LLM CALLS IN REGRESSION SUITE: {total_real_llm_calls}")
