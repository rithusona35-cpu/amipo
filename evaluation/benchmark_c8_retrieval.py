"""Comprehensive Precision@k, Recall@k, Latency, and RAM Benchmarking for STEP C8.

Compares retrieval configurations on the DEV split:
(a) all-MiniLM-L6-v2 baseline (dense vector only)
(b) bge-small-en-v1.5 embeddings (re-indexed)
(c) baseline + BM25 hybrid weights sweep (0.7/0.3, 0.5/0.5, 0.3/0.7, 0.85/0.15)
(d) baseline + cross-encoder reranker (cross-encoder/ms-marco-MiniLM-L-6-v2) on top 20
(e) chunk size / overlap grid (350/50, 500/80, 700/100)
(f) similarity-floor sweep (0.0, 0.25, 0.35, 0.45)

All models are loaded strictly from local offline cache.
Reports exact metrics:
- Precision@3, Precision@5, Precision@8, Precision@10
- Recall@3, Recall@5, Recall@8, Recall@10
- Peak RSS RAM (MB)
- Latency p50 (ms)
"""

import gc
import json
import logging
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import chromadb
from chromadb.config import Settings as ChromaSettings
import numpy as np
import psutil
from sentence_transformers import CrossEncoder, SentenceTransformer

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.ingestion.chunker import ChunkRecord, chunk_documents
from app.ingestion.pdf_loader import load_documents_from_dir
from app.ingestion.run_ingestion import load_cached_chunks
from app.retrieval.bm25_search import BM25Index
from app.retrieval.vector_search import RetrievalResult

logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("c8_benchmark")

DEV_SPLIT_PATH = Path("evaluation/dataset/dev_split.json")
CACHE_FILE = Path("data/processed/chunks.json")
VECTORSTORE_PATH = Path("vectorstore")
DOCUMENTS_DIR = Path("data/documents")

K_VALUES = (3, 5, 8, 10)


def get_current_rss_mb() -> float:
    """Returns current process RSS memory in MB."""
    process = psutil.Process(os.getpid())
    return round(process.memory_info().rss / (1024 * 1024), 2)


def evaluate_retriever_on_dev(
    retriever_fn: Callable[[str, int], List[str]],
    dev_cases: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Evaluates a retrieval function against ground-truth document expected sources in dev split."""
    precisions = {k: [] for k in K_VALUES}
    recalls = {k: [] for k in K_VALUES}
    latencies = []

    doc_cases = [
        c for c in dev_cases
        if any("_policy_" in s or "_guidelines_" in s for s in c.get("expected_source_record_ids", []))
    ]

    for tc in doc_cases:
        q = tc["question"]
        expected = [s.lower() for s in tc.get("expected_source_record_ids", [])]

        t0 = time.perf_counter()
        retrieved_ids = retriever_fn(q, max(K_VALUES))
        lat_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(lat_ms)

        retrieved_lower = [rid.lower() for rid in retrieved_ids]

        for k in K_VALUES:
            sub = retrieved_lower[:k]
            matched = 0
            for exp in expected:
                if any(exp in r or r in exp for r in sub):
                    matched += 1

            p_k = matched / k if k > 0 else 0.0
            r_k = matched / len(expected) if expected else 1.0
            precisions[k].append(p_k)
            recalls[k].append(r_k)

    summary = {
        "total_doc_cases": len(doc_cases),
        "p50_latency_ms": round(float(np.median(latencies)), 2) if latencies else 0.0,
        "p95_latency_ms": round(float(np.percentile(latencies, 95)), 2) if latencies else 0.0,
    }
    for k in K_VALUES:
        summary[f"p@{k}"] = round(float(np.mean(precisions[k])), 4) if precisions[k] else 0.0
        summary[f"r@{k}"] = round(float(np.mean(recalls[k])), 4) if recalls[k] else 0.0

    return summary


def run_c8_grid_benchmarks() -> Dict[str, Any]:
    print("=================================================================")
    print(" STEP C8: SYSTEMATIC RETRIEVAL BENCHMARK ON DEV SPLIT")
    print("=================================================================")

    if not DEV_SPLIT_PATH.exists():
        print(f"Error: {DEV_SPLIT_PATH} not found.")
        sys.exit(1)

    with open(DEV_SPLIT_PATH, "r", encoding="utf-8") as f:
        dev_cases = json.load(f)

    base_chunks = load_cached_chunks(CACHE_FILE)
    print(f"Loaded {len(base_chunks)} baseline chunks from {CACHE_FILE}.")

    # Persistent Chroma Client
    chroma_client = chromadb.PersistentClient(
        path=str(VECTORSTORE_PATH.resolve()),
        settings=ChromaSettings(anonymized_telemetry=False),
    )

    all_results: Dict[str, Any] = {}

    # -----------------------------------------------------------------
    # (a) Baseline: all-MiniLM-L6-v2 (Dense Only)
    # -----------------------------------------------------------------
    print("\n--- [a] Evaluating Baseline: all-MiniLM-L6-v2 (Dense Only) ---")
    gc.collect()
    rss_before = get_current_rss_mb()
    minilm_model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    base_col = chroma_client.get_collection("institutional_knowledge")

    def retrieve_dense_baseline(query: str, top_k: int = 10) -> List[str]:
        q_vec = minilm_model.encode([query], normalize_embeddings=True, show_progress_bar=False)
        res = base_col.query(query_embeddings=q_vec.tolist(), n_results=top_k)
        return res.get("ids", [[]])[0]

    res_a = evaluate_retriever_on_dev(retrieve_dense_baseline, dev_cases)
    res_a["peak_rss_mb"] = get_current_rss_mb()
    all_results["(a) all-MiniLM-L6-v2 Baseline (Dense)"] = res_a
    print(f"  P@3: {res_a['p@3']:.4f} | P@5: {res_a['p@5']:.4f} | P@8: {res_a['p@8']:.4f} | P@10: {res_a['p@10']:.4f}")
    print(f"  R@3: {res_a['r@3']:.4f} | R@5: {res_a['r@5']:.4f} | R@8: {res_a['r@8']:.4f} | R@10: {res_a['r@10']:.4f}")
    print(f"  Latency p50: {res_a['p50_latency_ms']:.2f}ms | RAM: {res_a['peak_rss_mb']} MB")

    # -----------------------------------------------------------------
    # (b) bge-small-en-v1.5 embeddings (Re-indexed)
    # -----------------------------------------------------------------
    print("\n--- [b] Evaluating: BAAI/bge-small-en-v1.5 (Re-indexed) ---")
    gc.collect()
    bge_model = SentenceTransformer("BAAI/bge-small-en-v1.5")
    bge_col_name = "bge_institutional_knowledge"

    try:
        bge_col = chroma_client.get_collection(bge_col_name)
    except Exception:
        print("  Re-indexing chunks with bge-small-en-v1.5...")
        bge_col = chroma_client.get_or_create_collection(
            name=bge_col_name,
            metadata={"hnsw:space": "cosine"},
        )
        texts = [c.text for c in base_chunks]
        ids = [c.chunk_id for c in base_chunks]
        bge_embeds = bge_model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        bge_col.upsert(
            ids=ids,
            documents=texts,
            embeddings=bge_embeds.tolist(),
            metadatas=[c.to_dict() for c in base_chunks],
        )

    def retrieve_bge(query: str, top_k: int = 10) -> List[str]:
        q_vec = bge_model.encode([query], normalize_embeddings=True, show_progress_bar=False)
        res = bge_col.query(query_embeddings=q_vec.tolist(), n_results=top_k)
        return res.get("ids", [[]])[0]

    res_b = evaluate_retriever_on_dev(retrieve_bge, dev_cases)
    res_b["peak_rss_mb"] = get_current_rss_mb()
    all_results["(b) BAAI/bge-small-en-v1.5 Embeddings"] = res_b
    print(f"  P@3: {res_b['p@3']:.4f} | P@5: {res_b['p@5']:.4f} | P@8: {res_b['p@8']:.4f} | P@10: {res_b['p@10']:.4f}")
    print(f"  R@3: {res_b['r@3']:.4f} | R@5: {res_b['r@5']:.4f} | R@8: {res_b['r@8']:.4f} | R@10: {res_b['r@10']:.4f}")
    print(f"  Latency p50: {res_b['p50_latency_ms']:.2f}ms | RAM: {res_b['peak_rss_mb']} MB")

    # -----------------------------------------------------------------
    # (c) Baseline + BM25 Hybrid Weights Sweep
    # -----------------------------------------------------------------
    print("\n--- [c] Evaluating: Baseline + BM25 Hybrid Weights Sweep ---")
    bm25_idx = BM25Index(base_chunks)

    weight_configs = [
        (0.70, 0.30, "Hybrid 70/30 (Current)"),
        (0.50, 0.50, "Hybrid 50/50 (Equal)"),
        (0.30, 0.70, "Hybrid 30/70 (Lexical Heavy)"),
        (0.85, 0.15, "Hybrid 85/15 (Dense Heavy)"),
    ]

    for w_vec, w_bm25, label in weight_configs:
        def retrieve_hybrid(query: str, top_k: int = 10, wv=w_vec, wb=w_bm25) -> List[str]:
            q_vec = minilm_model.encode([query], normalize_embeddings=True, show_progress_bar=False)
            d_res = base_col.query(query_embeddings=q_vec.tolist(), n_results=min(20, base_col.count()))
            d_ids = d_res.get("ids", [[]])[0]
            d_dists = d_res.get("distances", [[]])[0]
            dense_scores = {cid: max(0.0, 1.0 - float(dst)) for cid, dst in zip(d_ids, d_dists)}

            sparse_res = bm25_idx.search(query=query, top_k=20, min_score=0.0)
            sparse_scores = {r.chunk_id: r.score for r in sparse_res}

            all_ids = set(dense_scores.keys()).union(set(sparse_scores.keys()))
            fused = []
            for cid in all_ids:
                sv = dense_scores.get(cid, 0.0)
                sb = sparse_scores.get(cid, 0.0)
                score = (wv * sv) + (wb * sb)
                if sv >= 0.50:
                    score = max(score, sv * 0.85)
                fused.append((cid, score))

            fused.sort(key=lambda x: x[1], reverse=True)
            return [cid for cid, s in fused[:top_k]]

        res_c = evaluate_retriever_on_dev(retrieve_hybrid, dev_cases)
        res_c["peak_rss_mb"] = get_current_rss_mb()
        all_results[f"(c) {label}"] = res_c
        print(f"  {label:<25} -> P@3: {res_c['p@3']:.4f} | P@5: {res_c['p@5']:.4f} | R@5: {res_c['r@5']:.4f} | Lat: {res_c['p50_latency_ms']:.2f}ms")

    # -----------------------------------------------------------------
    # (d) Baseline + Cross-Encoder Reranker on Top 20
    # -----------------------------------------------------------------
    print("\n--- [d] Evaluating: Baseline + Cross-Encoder ms-marco-MiniLM-L-6-v2 on Top 20 ---")
    gc.collect()
    cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    chunk_text_map = {c.chunk_id: c.text for c in base_chunks}

    def retrieve_with_reranker(query: str, top_k: int = 10) -> List[str]:
        # Step 1: Retrieve top 20 candidates via hybrid
        q_vec = minilm_model.encode([query], normalize_embeddings=True, show_progress_bar=False)
        d_res = base_col.query(query_embeddings=q_vec.tolist(), n_results=min(20, base_col.count()))
        cand_ids = d_res.get("ids", [[]])[0]
        if not cand_ids:
            return []

        # Step 2: Rerank top 20 pairs
        pairs = [(query, chunk_text_map.get(cid, "")) for cid in cand_ids]
        scores = cross_encoder.predict(pairs)
        scored = list(zip(cand_ids, scores))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [cid for cid, s in scored[:top_k]]

    res_d = evaluate_retriever_on_dev(retrieve_with_reranker, dev_cases)
    res_d["peak_rss_mb"] = get_current_rss_mb()
    all_results["(d) Baseline + Cross-Encoder Reranker (Top 20)"] = res_d
    print(f"  P@3: {res_d['p@3']:.4f} | P@5: {res_d['p@5']:.4f} | P@8: {res_d['p@8']:.4f} | P@10: {res_d['p@10']:.4f}")
    print(f"  R@3: {res_d['r@3']:.4f} | R@5: {res_d['r@5']:.4f} | R@8: {res_d['r@8']:.4f} | R@10: {res_d['r@10']:.4f}")
    print(f"  Latency p50: {res_d['p50_latency_ms']:.2f}ms | RAM: {res_d['peak_rss_mb']} MB")

    # -----------------------------------------------------------------
    # (e) Chunk Size & Overlap Grid Sweep
    # -----------------------------------------------------------------
    print("\n--- [e] Evaluating: Chunk Size / Overlap Grid Sweep ---")
    loaded_docs = load_documents_from_dir(DOCUMENTS_DIR)
    chunk_grids = [
        (350, 50, "Chunks 350 / 50"),
        (500, 80, "Chunks 500 / 80 (Baseline)"),
        (700, 100, "Chunks 700 / 100"),
    ]

    for c_size, c_overlap, label in chunk_grids:
        grid_col_name = f"grid_{c_size}_{c_overlap}"
        try:
            grid_col = chroma_client.get_collection(grid_col_name)
        except Exception:
            grid_col = chroma_client.get_or_create_collection(
                name=grid_col_name,
                metadata={"hnsw:space": "cosine"},
            )
            g_chunks = chunk_documents(loaded_docs, chunk_size=c_size, chunk_overlap=c_overlap)
            texts = [c.text for c in g_chunks]
            ids = [c.chunk_id for c in g_chunks]
            embeds = minilm_model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
            grid_col.upsert(ids=ids, documents=texts, embeddings=embeds.tolist(), metadatas=[c.to_dict() for c in g_chunks])

        def retrieve_grid(query: str, top_k: int = 10, col=grid_col) -> List[str]:
            q_vec = minilm_model.encode([query], normalize_embeddings=True, show_progress_bar=False)
            res = col.query(query_embeddings=q_vec.tolist(), n_results=top_k)
            return res.get("ids", [[]])[0]

        res_e = evaluate_retriever_on_dev(retrieve_grid, dev_cases)
        res_e["peak_rss_mb"] = get_current_rss_mb()
        all_results[f"(e) {label}"] = res_e
        print(f"  {label:<25} -> P@3: {res_e['p@3']:.4f} | P@5: {res_e['p@5']:.4f} | R@5: {res_e['r@5']:.4f} | Lat: {res_e['p50_latency_ms']:.2f}ms")

    # -----------------------------------------------------------------
    # (f) Similarity-Floor Sweep
    # -----------------------------------------------------------------
    print("\n--- [f] Evaluating: Similarity Floor Sweep on Hybrid Search ---")
    floors = [0.00, 0.25, 0.35, 0.45]

    for fl in floors:
        label = f"Floor {fl:.2f}"
        def retrieve_floor(query: str, top_k: int = 10, cutoff=fl) -> List[str]:
            q_vec = minilm_model.encode([query], normalize_embeddings=True, show_progress_bar=False)
            d_res = base_col.query(query_embeddings=q_vec.tolist(), n_results=min(20, base_col.count()))
            d_ids = d_res.get("ids", [[]])[0]
            d_dists = d_res.get("distances", [[]])[0]
            dense_scores = {cid: max(0.0, 1.0 - float(dst)) for cid, dst in zip(d_ids, d_dists)}

            sparse_res = bm25_idx.search(query=query, top_k=20, min_score=0.0)
            sparse_scores = {r.chunk_id: r.score for r in sparse_res}

            all_ids = set(dense_scores.keys()).union(set(sparse_scores.keys()))
            fused = []
            for cid in all_ids:
                sv = dense_scores.get(cid, 0.0)
                sb = sparse_scores.get(cid, 0.0)
                score = (0.70 * sv) + (0.30 * sb)
                if sv >= 0.50:
                    score = max(score, sv * 0.85)
                # Apply floor cutoff
                if score >= cutoff:
                    fused.append((cid, score))

            fused.sort(key=lambda x: x[1], reverse=True)
            return [cid for cid, s in fused[:top_k]]

        res_f = evaluate_retriever_on_dev(retrieve_floor, dev_cases)
        res_f["peak_rss_mb"] = get_current_rss_mb()
        all_results[f"(f) Hybrid Floor {fl:.2f}"] = res_f
        print(f"  {label:<25} -> P@3: {res_f['p@3']:.4f} | P@5: {res_f['p@5']:.4f} | R@5: {res_f['r@5']:.4f} | Lat: {res_f['p50_latency_ms']:.2f}ms")

    # -----------------------------------------------------------------
    # Save Report Artifact
    # -----------------------------------------------------------------
    report_file = Path("evaluation/local_report/c8_retrieval_comparison.json")
    report_file.parent.mkdir(parents=True, exist_ok=True)
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2)

    print("\n" + "=" * 100)
    print("STEP C8: FINAL RETRIEVAL BENCHMARK COMPARISON TABLE (DEV SPLIT)")
    print("=" * 100)
    header = f"{'Configuration':<42} | {'P@3':<7} | {'P@5':<7} | {'P@8':<7} | {'P@10':<7} | {'R@5':<7} | {'Latency':<8} | {'RAM (MB)':<8}"
    print(header)
    print("-" * 100)
    for name, data in all_results.items():
        row = f"{name:<42} | {data['p@3']:<7.4f} | {data['p@5']:<7.4f} | {data['p@8']:<7.4f} | {data['p@10']:<7.4f} | {data['r@5']:<7.4f} | {data['p50_latency_ms']:<6.1f}ms | {data['peak_rss_mb']:<8.1f}"
        print(row)
    print("=" * 100)

    return all_results


if __name__ == "__main__":
    run_c8_grid_benchmarks()
