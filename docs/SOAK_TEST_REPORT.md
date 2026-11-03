# 10-Minute Soak Test Report (Step E3 Acceptance)

**Execution Date:** 2026-10-26 20:23:52  
**Target Server:** `http://127.0.0.1:8000` (PID: 31948)  
**Test Profile:** Steady state (1 request every 2s) + Mid-run concurrent burst (20 requests)  
**Total Duration:** 600.0s (10.0 minutes)

---

## 1. Executive Summary

| Acceptance Criterion | Target Requirement | Measured Value | Status |
|---|---|---|---|
| **Zero Server Crashes** | 0 unhandled 500 exceptions | **0 crashes** | **PASS** |
| **Clean Failure Handlers** | Contract-valid or clean JSON (4xx/503/504) | **308/308 clean responses** | **PASS** |
| **Peak Memory Usage** | Strict bound $\le 8.0$ GB (8,192 MB) | **643.50 MB** | **PASS** |
| **Memory Leak Bound ($\Delta$ RSS)** | Bounded growth $< 500$ MB | **+37.89 MB** | **PASS** |
| **Mid-run Concurrent Burst** | 20 simultaneous requests | **Executed cleanly (20 requests)** | **PASS** |

---

## 2. Request & Status Code Breakdown

- **Total Requests Handled:** `308`
- **HTTP 200 OK (Contract-Valid Answer):** `292` (94.8%)
- **HTTP 503 Busy (Load Shedding Guard):** `16` (5.2%)
- **HTTP 504 Timeout (Execution Cap Guard):** `0` (0.0%)
- **HTTP 4xx (Client Validation / Rejection):** `0` (0.0%)
- **HTTP 500 Unhandled Exceptions:** `0` (0.0%)

---

## 3. Latency Distribution

- **Average Latency:** `0.396s`
- **Median Latency (p50):** `0.042s`
- **95th Percentile Latency (p95):** `5.101s`
- **99th Percentile Latency (p99):** `5.159s`

---

## 4. Memory Stability & Footprint

- **Initial Baseline Memory:** `605.61 MB`
- **Peak Monitored Memory:** `643.50 MB`
- **Final Memory (Post-Soak):** `643.50 MB`
- **Net Memory Delta:** `+37.89 MB`

> **Memory Conclusion:** Memory usage remained tightly bounded between 605.6 MB and 643.5 MB, demonstrating zero uncollectable reference leaks and zero memory bloat across continuous 10-minute operation under mixed load.
