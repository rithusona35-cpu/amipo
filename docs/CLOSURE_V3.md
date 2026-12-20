# AMYPO PS7 v3 release review

**Verdict — NOT READY.** This is an internal validation candidate. The accuracy, ingestion, deployment parity and integrity gates remain open.

## Architecture and scope

Streamlit sends requests to FastAPI. Authentication establishes the active role and the API bounds concurrent work. The router selects parameterized SQLite templates, BM25 and Chroma retrieval with MiniLM embeddings, placement rules, or a combination. The local Ollama model synthesizes document answers. The pipeline validates citations and sets response confidence. Confidence is a response heuristic.

## Benchmarks

The historical CSV has 300 unique IDs and no duplicates. Its category totals reconcile to 277 PASS, 3 PARTIAL and 20 FAIL. Eight accepted cases used a non-200 HTTP status. The CSV has no per-row build identifier. See the packaged historical scorecard.

The strict-mode native run completed all 300 first responses. It returned 292 HTTP 200, five 401, two 403 and one 422. Keyword screening flagged 246 matches, 23 misses and 31 manual reviews. Treat these as screening figures. For example, read-only SQL confirmed all 36 department-by-year counts and all 12 departmental averages despite keyword misses. Conversely, R3-295 matched a token while applying the older 65% detention rule to 2026. Evidence also showed wrong scopes, incomplete compound answers and unsupported conclusions. A grading pass sufficient to certify 285 strict passes remains outstanding.

The independent 60-case holdout was frozen before execution. It yielded 43 automated matches and 17 misses. All ten targeted year-and-department numerical checks missed. Even treating every match as correct, this is below 54. The original grading manifest was preserved. The replacement runner records first responses because the archived reports refer to an unavailable original execution script. Conversation context was not independently certified by this runner.

## Stability and tests

Three permit-lifetime cases failed before the repair and all six lifecycle tests passed after it. A running thread now holds its permit through timeout or disconnect. The overload test returned one 200 and four expected 503s. The following 300 calls completed with zero 503s. Earlier production 503 logs alone do not identify their specific cause.

The complete regression attempt reported 1,030 passes, four failures and six deselections. Failures covered an independent-clause split, a 120-second live-auth startup timeout, an older disconnect test that expects immediate permit release, and out-of-scope P95 exceeding its budget. The six slow tests, 11 deployment reliability tests, eight API contract checks, Compose configuration and dependency consistency checks passed in separate passes. Overlapping tests should count once.

Native request P50/P95/P99 in milliseconds was 3,594/8,109/10,578 for 118 document responses, 62/172/266 for 83 database responses, and 203/6,203/6,203 for 19 hybrid responses. Native Ollama reported 82% GPU offload, and 40 host samples showed 2,232 MiB VRAM use. Docker snapshots and host-wide process samples are in the local evidence. The 17.49-second historical latency was not directly reproduced or diagnosed. The stack was tested on a 16 GB workstation. Native instrumentation saw zero outbound attempts in the ten-case application audit. Static audit passed. The host Ollama desktop launcher separately logged an update check after relaunch. Startup, ingestion and host egress together remain uncertified.

## Data and browser

Read-only reconciliation matched 1,096 first-year admission numbers and 7,500 upper-year registration numbers to the four workbooks. The PDF named 10500 yielded 824 unique extractable UMIS identifiers, all in the first-year workbook. The second-year PDF yielded 196 matching IDs. The counts describe separate tables. Grades, attendance and skills each cover 16 core students.

The isolated browser verified student own-CGPA access, denial of another student's CGPA, staff aggregate access and denial of the admin panel for staff. Sign-out returned the UI to Guest. The strict benchmark separately observed revoked-token rejection. An administrator uploaded and indexed a new PDF in 0.93 seconds, then previewed and committed 15 valid workbook rows. All 15 IDs persisted after restart. A duplicate import skipped 15, an invalid workbook received HTTP 400, and foreign key checking returned zero errors. The application did not reliably answer the ten new document and ten hybrid questions. A policy CGPA query used the 6.4 student-table minimum instead of the policy's 8.25, with 0.98 confidence. The PDF and CSV with the same stem produced a colliding chunk identifier. Those routing and indexing defects remain open. Temporary credential records were removed from the isolated database after testing. A service header also admitted an upload in the isolated admin-enabled profile. Keep admin disabled on shared deployments pending a review of service-token scope.

## Packaging, integrity and demo

Docker restarted, but its backend predates three repaired source files and its volume lacks the imported nominal-roll table. The native strict snapshot is the evidence reference. Packaging strips credentials, revoked tokens, query logs and feedback from a database copy and checks extraction against a file manifest. The packaged database contains 7,500 upper-year rows. Prior ZIPs were preserved.

The guard returned exit 1 for the protected requirements checksum. Expected 33eaf6eaf302c52ec59c4302c7375a988793612a9d923f6567908630d9e3dcc1, actual 5b90d07a3f84ded07ea1679ff8485c93a49a0c3cdbedb65c06205ae055051a52. Commit 968db3b added python-multipart 0.0.9 and pinned psutil and rapidfuzz. The [multipart advisory](https://github.com/advisories/GHSA-59g5-xgcq-4qw3) lists versions below 0.0.18 as affected. The protected manifests require maintainer disposition. No authoritative public hardware criterion was located. The user-specified accuracy targets are internal targets.

Sampled frames from the 199.64-second demo showed document citations, database results, role restrictions and a post-ingestion answer. The video displays historical benchmark claims. Full secret screening and final-revision recording remain open. Preserve the original video separately from this candidate. Ollama model setup requires the local model and applicable license terms. The candidate omits model weights for Ollama and large training checkpoints.

## Proposed Git grouping

- Stage API and permit tests for a concurrency fix.
- Stage prompt, query splitting and their tests for QA behavior after the outstanding regression is resolved.
- Stage closure scripts, evidence links and briefing docs for an evaluation update.
- Review UI and Compose changes separately. Review index, manifest and cohort artifacts together before staging generated data. Handle demo files separately.
