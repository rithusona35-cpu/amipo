"""Performance & Memory Verification Script.
Measures cold vs warm latencies (p50, p95, p99), per-process RSS memory, and full stack footprint.
"""
import time
import os
import psutil
import numpy as np
import json
from app.models.schemas import AskRequest
from app.core.orchestrator import answer_question

def get_process_memory_breakdown():
    current_pid = os.getpid()
    proc = psutil.Process(current_pid)
    python_rss = proc.memory_info().rss / (1024 * 1024)
    
    ollama_procs = []
    total_ollama_rss = 0.0
    for p in psutil.process_iter(['pid', 'name', 'memory_info']):
        try:
            p_name = p.info['name'] or ''
            if 'ollama' in p_name.lower():
                rss = p.info['memory_info'].rss / (1024 * 1024)
                ollama_procs.append({'pid': p.info['pid'], 'name': p_name, 'rss_mb': round(rss, 2)})
                total_ollama_rss += rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
            
    return {
        "python_process_pid": current_pid,
        "python_process_rss_mb": round(python_rss, 2),
        "ollama_processes": ollama_procs,
        "ollama_total_rss_mb": round(total_ollama_rss, 2),
        "combined_stack_rss_mb": round(python_rss + total_ollama_rss, 2),
    }

def run_performance_audit():
    print("=== PERFORMANCE & MEMORY VERIFICATION ===")
    
    # 1. Cold start measurement
    t_cold_0 = time.perf_counter()
    cold_resp = answer_question(AskRequest(question="How many students are in the database?"))
    cold_lat_ms = (time.perf_counter() - t_cold_0) * 1000.0
    print(f"Cold-Start Latency (Database Count): {cold_lat_ms:.2f} ms")
    
    # 2. Warm Deterministic SQL Latency Distribution (20 iterations)
    sql_queries = [
        "How many students are currently in the database?",
        "List students whose attendance is below 75%.",
        "What is the minimum CGPA required by each company?",
        "Find students whose CGPA is above 8.5.",
        "Which students have a CGPA greater than 8.0 and attendance above 80%?",
        "What subjects and attendance does student 101 have?",
        "Which students are eligible for a company requiring an 8.0 CGPA?",
        "Who are the top 3 students by CGPA?",
        "List all students in the college.",
        "What is the attendance of student STU001?",
    ]
    
    warm_sql_lats = []
    print("\nRunning warm SQL benchmark iterations...")
    for i in range(20):
        q = sql_queries[i % len(sql_queries)]
        t0 = time.perf_counter()
        resp = answer_question(AskRequest(question=q))
        lat = (time.perf_counter() - t0) * 1000.0
        warm_sql_lats.append(lat)
        
    p50_sql = np.percentile(warm_sql_lats, 50)
    p95_sql = np.percentile(warm_sql_lats, 95)
    p99_sql = np.percentile(warm_sql_lats, 99)
    print(f"Warm SQL Latency Distribution (n=20):")
    print(f"  Min: {min(warm_sql_lats):.2f} ms | p50: {p50_sql:.2f} ms | p95: {p95_sql:.2f} ms | p99: {p99_sql:.2f} ms | Max: {max(warm_sql_lats):.2f} ms")

    # 3. RAG Generation Latencies (3 iterations)
    rag_queries = [
        "What is the attendance condonation policy under POL-ATT-2024?",
        "What is the hostel night curfew timing?",
        "What is the placement policy for Tier 1 dream companies?",
    ]
    rag_lats = []
    print("\nRunning RAG benchmark iterations...")
    for q in rag_queries:
        t0 = time.perf_counter()
        resp = answer_question(AskRequest(question=q))
        lat = (time.perf_counter() - t0) * 1000.0
        rag_lats.append(lat)
        print(f"  RAG Query '{q[:35]}...': {lat:.2f} ms (conf: {resp.confidence:.2f})")

    p50_rag = np.percentile(rag_lats, 50)
    p95_rag = np.percentile(rag_lats, 95)
    print(f"RAG Latency Distribution (n=3): p50: {p50_rag:.2f} ms | p95: {p95_rag:.2f} ms")

    # 4. Memory Profiling (Single process vs Stack)
    mem_info = get_process_memory_breakdown()
    print("\nMemory Footprint Verification:")
    print(f"  Python App Process RSS: {mem_info['python_process_rss_mb']} MB")
    print(f"  Ollama Daemon Total RSS: {mem_info['ollama_total_rss_mb']} MB (over {len(mem_info['ollama_processes'])} processes)")
    print(f"  Combined Stack Host RSS: {mem_info['combined_stack_rss_mb']} MB")
    print(f"  Budget Ceiling: 8,000.00 MB")
    print(f"  Budget Margin: {8000.0 - mem_info['combined_stack_rss_mb']:.2f} MB headroom ({(8000.0 - mem_info['combined_stack_rss_mb'])/8000.0*100:.1f}%)")

    perf_report = {
        "cold_start_lat_ms": round(cold_lat_ms, 2),
        "sql_p50_ms": round(p50_sql, 2),
        "sql_p95_ms": round(p95_sql, 2),
        "sql_p99_ms": round(p99_sql, 2),
        "rag_p50_ms": round(p50_rag, 2),
        "rag_p95_ms": round(p95_rag, 2),
        "memory_breakdown": mem_info,
    }
    with open("docs/audit_scratch_performance.json", "w", encoding="utf-8") as f:
        json.dump(perf_report, f, indent=2)

if __name__ == "__main__":
    run_performance_audit()

