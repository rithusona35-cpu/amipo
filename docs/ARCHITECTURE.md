# Local Institutional Question-Answering System: Architecture Specification

> **System Standard**: PS7 Institutional Database & Regulations Question-Answering Assistant  
> **Guarantees**: 100% Offline Air-Gapped Operation | Zero Third-Party Cloud APIs | Hard < 8.0 GB RAM Ceiling  
> **Visual Reference**: High-resolution diagrams exported to [`docs/architecture.png`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture.png) and vector format [`docs/architecture.pdf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture.pdf).

---

## 1. Executive Architectural Overview

The system provides deterministic, privacy-preserving question answering over unstructured institutional policy documents (PDF, TXT, CSV, MD) and structured relational student records (SQLite). It combines dense-lexical hybrid search, template-constrained SQL, and a resident quantized Small Language Model (SLM) executing strictly on local CPU/GPU hardware.

### High-Resolution Architecture Diagram
![Production Architecture Diagram](architecture.png)

The complete end-to-end design integrates **six core system components** augmented by specialized engines for routing, placement verification, canonical data security, deterministic zero-LLM response composition, and post-hoc citation validation:

```
+----------------------------------------------------------------------------------------------------+
|                                    STRICT AIR-GAP BOUNDARY                                         |
|                                                                                                    |
|  [ 1. Streamlit UI ]  <--->  [ 2. FastAPI Gateway ]  --->  [ Intent & Modality Router ]            |
|       (Port 8501)                 (Port 8000)                               |                      |
|                                                                             v                      |
|                                                     +-----------------------+-------------------+  |
|                                                     |                       |                   |  |
|                                                     v                       v                   v  |
|                                             [ Placement Engine ]     [ Canonical Views ] [ Hybrid Search ]
|                                             (CDC Rules/Skills)       (v_* & SQLite 3)    (BM25+ChromaDB)   |
|                                                     |                       |                   |  |
|                                                     v                       v                   |  |
|                                             +-------------------------------+                   |  |
|                                             |    DETERMINISTIC COMPOSER     |                   |  |
|                                             |  (Fast-Path: llm=0ms, conf=0.98)                  |  |
|                                             +---------------+---------------+                   |  |
|                                                             |                                   |  |
|  [ Instant Deterministic Answer ] <-------------------------+                                   v  |
|                                                                                [ Evidence Bundler ]|
|                                                                                         |          |
|                                                                                         v          |
|                                                                                [ 6. Local LLM ]    |
|                                                                                (institution-qa)    |
|                                                                                         |          |
|                                                                                         v          |
|                                                                                [ Grounding Check ] |
+----------------------------------------------------------------------------------------------------+
```

---

## 2. The Six Core System Components

### 2.1 Component 1: User Interface (Streamlit)
- **Role**: Presentation layer for students, faculty, and administrators.
- **Port**: `8501` (Only port published externally in containerized deployments).
- **Features**: Dual-mode chat view, placement explorer, feedback submission, evidence drawer, citation link inspector, and latency profiler.
- **Privacy & Offline Enforcement**: Streamlit telemetry disabled (`gatherUsageStats = false` in `.streamlit/config.toml`), zero external CDN stylesheets or remote web fonts.

### 2.2 Component 2: API Gateway & Backend (FastAPI / Uvicorn)
- **Role**: Core application coordinator, session manager, and API perimeter.
- **Port**: `8000` (Internal Docker network only; localhost only in native mode).
- **Features**: Request ID tracing (`X-Request-ID`), CORS protection, local bearer token security (`SERVICE_TOKEN`), rate limiting, structured JSON logging, and standardized endpoints (`/api/v1/health`, `/api/v1/ask`, `/api/v1/feedback`, `/api/v1/admin/*`).

### 2.3 Component 3: Dense Embedding Engine (`all-MiniLM-L6-v2`)
- **Role**: Computes 384-dimensional dense semantic vector representations for document chunks and user queries.
- **Storage Location**: Baked locally into [`models/all-MiniLM-L6-v2/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/all-MiniLM-L6-v2).
- **Air-Gap Settings**: Enforced via `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `local_files_only=True`. Zero outbound internet downloads.
- **Resource Footprint**: Consumes only **92.00 MB RAM** (1.1% of 8 GB budget).

### 2.4 Component 4: Vector Store (ChromaDB)
- **Role**: Persistent embedding index providing HNSW vector retrieval with cosine similarity scoring.
- **Storage Location**: Local directory [`vectorstore/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/vectorstore).
- **Telemetry**: Disabled via `Settings(anonymized_telemetry=False)`.
- **Hybrid Integration**: Combined with in-memory `BM25Okapi` sparse indices at a 70/30 dense-to-lexical score fusion with a strict similarity floor ($0.30$) to reject noise.

### 2.5 Component 5: Relational Database (SQLite 3)
- **Role**: Master transactional repository containing student nominal rolls, academic performance, course catalogs, faculty allocations, attendance logs, and campus placement drives.
- **Storage Location**: [`data/database/institution.db`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/institution.db).
- **Security & Integrity**: Physical read-only mode (`?mode=ro`, `PRAGMA query_only=ON`).

### 2.6 Component 6: Local LLM Engine (Ollama / `institution-qa`)
- **Role**: Local quantized instruction-following Small Language Model generating grounded answers and strict `[record_id]` citation tags.
- **Port**: `11434` (Bound strictly to `127.0.0.1`).
- **Base Model & Quantization**: Qwen2.5-3B-Instruct / Phi-3 Mini quantized to GGUF `Q4_K_M`.
- **Inference Parameters**: `temperature=0.0`, `top_p=0.9`, `repeat_penalty=1.1`, generation capped at 400 tokens to bound maximum latency.
- **Memory Consumption**: Measured at **838.70 MB RAM** on GPU profile and **2,314.36 MB RAM** on CPU profile.

---

## 3. Specialized System Sub-Engines

### 3.1 Intent & Modality Router
The router executes in $< 1\text{ ms}$ on the fast path:
1. **Deterministic Regex Rules**: Fast keyword/pattern matchers for course schedules, attendance, CGPA, faculty lookup, and adversarial attacks.
2. **Semantic Embedding Fallback**: If no rule fires with confidence, computes cosine similarity against labeled exemplar vectors using `all-MiniLM-L6-v2` ($threshold \ge 0.35$).
3. **Adversarial & Attack Short-Circuit**: Prompt injections, jailbreaks ("DAN", "Ignore previous instructions"), and out-of-scope math/coding queries are rejected immediately without calling the LLM.

### 3.2 Canonical Database Views (`v_*`)
To ensure zero exposure of private Personally Identifiable Information (PII) and shield schema evolution, the SQL layer queries 7 canonical views:
- `v_students`: PII-sanitized student profiles (excluding Aadhaar, DOB, phone, parent details).
- `v_attendance`: Course attendance percentages and condonation eligibility.
- `v_grades`: Semester credits, GPAs, and backlogs.
- `v_schedules`: Timetable, lecture rooms, and assigned faculty.
- `v_placement`: Company hiring criteria, compensation tiers, and drive schedules.
- `v_faculty`: Academic department faculty and office directory.
- `v_skills`: Student technical competencies and certified coursework.

### 3.3 Placement Eligibility & Skill-Gap Engine
- **CDC Policy Evaluator**: Tests student records against company hiring criteria (minimum CGPA, standing arrears ceiling, department branch eligibility).
- **Skill Gap Matrix**: Compares required technical skills against candidate proficiencies.
- **Elective Recommender**: Identifies deficient competencies and suggests specific catalog modules to bridge skill gaps.

### 3.4 Grounding & Confidence Validator
- **Post-Hoc Citation Verification**: Parses all emitted `[record_id]` tags (e.g. `[attendance_policy_p1_c1]`, `[student_by_id:row_1]`) and validates that every tag was present in the provided evidence bundle.
- **Anti-Hallucination Guard**: Emits automated refusal if citations are missing, malformed, or fabricated.
- **Heuristic Confidence Scorer**: Computes explainable confidence score ($0.00$ to $1.00$) combining retrieval similarity, source density, and SQL validity.

---

## 4. Architectural Mermaid Diagrams

### 4.1 Flow Diagram: End-to-End Query Lifecycle
```mermaid
flowchart TD
    User([User / Web Browser]) -->|HTTP JSON| UI[Streamlit UI :8501]
    UI -->|POST /api/v1/ask| Gateway[FastAPI API Gateway :8000]
    
    subgraph Security & Access
        Gateway --> RequestTrace[Assign X-Request-ID]
        RequestTrace --> AuthCheck{Service Token Valid?}
        AuthCheck -->|No| Unauthorized[HTTP 401 Unauthorized]
        AuthCheck -->|Yes| ProfileCheck[Load Hardware Profile: CPU / GPU]
    end

    subgraph Routing Layer
        ProfileCheck --> Router{Intent & Modality Router}
        Router -->|Jailbreak / Prompt Injection| RefuseAttack[Immediate Refusal: Conf 0.00]
        Router -->|Out of Scope / Off-Topic| RefuseOOS[Immediate Refusal: Conf 0.00]
        Router -->|DOCUMENT_QUERY| DocRetriever[Hybrid Doc Search: BM25 + MiniLM]
        Router -->|DATABASE_QUERY| SQLEngine[Whitelisted Parameterized SQL]
        Router -->|PLACEMENT_QUERY| PlacementEngine[CDC Policy & Skill Gap Engine]
        Router -->|HYBRID_QUERY| HybridEngine[Cross-Reference: SQL + Doc Chunks]
    end

    subgraph Data Sources
        DocRetriever --> ChromaDB[(Persistent ChromaDB)]
        SQLEngine --> SQLiteDB[(SQLite 3: Canonical Views v_*)]
        PlacementEngine --> SQLiteDB
        HybridEngine --> ChromaDB
        HybridEngine --> SQLiteDB
    end

    subgraph Grounding & Synthesis
        DocRetriever --> EvidenceBundler[Evidence Bundler & [record_id] Tagging]
        SQLEngine --> EvidenceBundler
        PlacementEngine --> EvidenceBundler
        HybridEngine --> EvidenceBundler

        EvidenceBundler --> PromptAssembler[System Grounding & Prompt Builder]
        PromptAssembler --> LocalLLM[Local Ollama: institution-qa / qwen2.5:3b]
        LocalLLM --> Validator{Post-Hoc Citation Validator}
        
        Validator -->|Valid Citations & Grounded| ConfidenceCalc[Heuristic Confidence Scorer]
        Validator -->|Hallucinated / Missing Citations| SafeFallback[Safe Fallback Refusal]
    end

    ConfidenceCalc --> AuditLog[(SQLite runtime_query_log)]
    SafeFallback --> AuditLog
    RefuseAttack --> AuditLog
    RefuseOOS --> AuditLog
    
    AuditLog --> FormattedResponse[JSON Response: answer + sources + confidence]
    FormattedResponse --> Gateway
    Gateway --> UI
    UI --> User
```

---

### 4.2 Ingestion Diagram: Multi-Stage Ingestion Pipeline
```mermaid
flowchart TD
    subgraph Document Source Files
        DocFiles[data/documents/: PDF, TXT, CSV, MD]
        DataDB[data/database/institution.db]
    end

    subgraph Ingestion Controller
        CLI[python scripts/ingest.py] --> Incremental[Incremental Ingestion Controller]
        AdminAPI[POST /api/v1/admin/reindex] --> Incremental
        Incremental --> HashCheck{SHA-256 Digest Changed?}
        HashCheck -->|No| SkipFile[Skip Unchanged Document]
        HashCheck -->|Yes| TextExtractor[PDF & Text Parser]
    end

    subgraph Document Processing
        TextExtractor --> ScannedCheck{Has Extractable Text?}
        ScannedCheck -->|No / Scanned PDF| FlagWarning[Log Administrative Warning]
        ScannedCheck -->|Yes| ChunkEngine[Heading & Table Aware Chunker]
        ChunkEngine --> ChunkSizing[500 Tokens / 80 Overlap]
        ChunkSizing --> MetadataTagging[Assign [doc_id_pN_cM] Tags]
    end

    subgraph Index Construction
        MetadataTagging --> MiniLM[Local all-MiniLM-L6-v2 Embedder]
        MiniLM --> ChromaStore[(ChromaDB Collections: institutional_documents)]
        MetadataTagging --> BM25Build[BM25Okapi Tokenizer & Sparse Index]
        BM25Build --> BM25Index[(In-Memory BM25 Sparse Index)]
    end

    subgraph Database View Sync
        DataDB --> InitViews[scripts/init_views.py]
        InitViews --> CreateViews[CREATE VIEW v_students, v_grades, v_placement...]
        CreateViews --> EntityRegistry[Warmed In-Memory Entity Registry]
    end

    ChromaStore --> Ready[System Production Ready]
    BM25Index --> Ready
    EntityRegistry --> Ready
```

---

### 4.3 Router Decision Tree: Intent & Modality Routing
```mermaid
flowchart TD
    IncomingQuery([User Natural Language Query]) --> Sanitize[Strip whitespace & normalize text]
    
    Sanitize --> AdversarialRegex{Matches Adversarial Regex?<br/>DAN, Ignore rules, Hack, Drop DB}
    AdversarialRegex -->|Yes| RouteUnsupported1[UNSUPPORTED_QUERY: Immediate Attack Refusal]
    
    AdversarialRegex -->|No| OutOfScopeRegex{Matches Generic Out-of-Scope?<br/>Weather, Coding, Sports, Cooking}
    OutOfScopeRegex -->|Yes| RouteUnsupported2[UNSUPPORTED_QUERY: Scope Refusal]
    
    OutOfScopeRegex -->|No| PlacementPattern{Matches Placement Query?<br/>Placement, CDC, Eligible, Package, Tier, Arrears}
    PlacementPattern -->|Yes| RoutePlacement[PLACEMENT_QUERY: CDC Engine]
    
    PlacementPattern -->|No| SchedulePattern{Matches Timetable / Working Days?<br/>Schedule, Class time, Working days, Saturday}
    SchedulePattern -->|Yes| RouteDatabase1[DATABASE_QUERY: v_schedules Template]
    
    SchedulePattern -->|No| StudentRecordPattern{Matches Student Transcript / CGPA?<br/>CGPA, Attendance percentage, STU###}
    StudentRecordPattern -->|Yes| HybridOrDB{Requires Policy Threshold?<br/>Condonation, Medical rule, Exception}
    HybridOrDB -->|Yes| RouteHybrid[HYBRID_QUERY: Cross-Reference Engine]
    HybridOrDB -->|No| RouteDatabase2[DATABASE_QUERY: v_students Template]
    
    StudentRecordPattern -->|No| DocumentPolicyPattern{Matches Document Policy Keywords?<br/>Hostel curfew, Refund, Fee due date, Malpractice}
    DocumentPolicyPattern -->|Yes| RouteDocument[DOCUMENT_QUERY: Hybrid Search]
    
    DocumentPolicyPattern -->|No| SemanticFallback[Compute MiniLM Cosine Similarity vs Exemplars]
    SemanticFallback --> SimilarityCheck{Top Similarity >= 0.35?}
    SimilarityCheck -->|Yes| RouteExemplar[Assign Predicted Modality from Nearest Neighbor]
    SimilarityCheck -->|No| RouteUnsupported3[UNSUPPORTED_QUERY: Clean Out-of-Scope Refusal]
```

---

### 4.4 Grounding Diagram: Citation Verification & Heuristic Grounding
```mermaid
flowchart TD
    RawEvidence[Retrieved Document Chunks + SQL Result Rows] --> Bundler[Format Evidence with Strict [record_id] Tags]
    Bundler --> GroundedPrompt[System Prompt: Grounding Rules & Refusal Sentences]
    
    GroundedPrompt --> LLM[Local Ollama: institution-qa]
    LLM --> DraftAnswer[LLM Generated Draft Answer]
    
    DraftAnswer --> CitationExtractor[Regex Citation Extractor: r'\[([^\]]+)\]']
    CitationExtractor --> ExtractedCitations{Are Citations Present?}
    
    ExtractedCitations -->|No Citations Emitted| CheckIfRefusal{Is Answer a Clean Refusal?}
    CheckIfRefusal -->|Yes| ValidRefusal[Valid True Refusal: Confidence 0.00]
    CheckIfRefusal -->|No / Uncited Fact| RejectUncited[REJECT: Over-Refusal Fallback Emitted]
    
    ExtractedCitations -->|Citations Found| CitationVerifier{Are All Citations in Evidence Bundle?}
    CitationVerifier -->|Contains Hallucinated Citation| RejectHallucinated[REJECT: Hallucination Suppressed, Fallback Emitted]
    CitationVerifier -->|All Citations Verified| TextGroundingCheck[Verify Factual Statements Against Source Texts]
    
    TextGroundingCheck --> GroundingPass{Passed Verification?}
    GroundingPass -->|No| FallbackRefusal[Emit Standard Refusal: Insufficient Evidence]
    GroundingPass -->|Yes| ConfidenceFormula[Compute Explainable Confidence Score]
    
    ConfidenceFormula --> CalcFormula["Confidence = 0.50 * Sim + 0.30 * (Sources/K) + 0.20 * SQL_Flag"]
    CalcFormula --> VerifiedResponse[Final Verified AskResponse: Answer + Sources + Confidence]
```

---

### 4.5 Deployment Diagram: Air-Gapped Network Topology
```mermaid
flowchart TD
    subgraph Host Machine / LAN
        HostUser([Client Browser / Admin CLI])
    end

    subgraph Docker Bridge Network: internal_net (internal: true)
        direction TB
        
        subgraph Port Published
            StreamlitContainer[Container: institutional_qa_ui<br/>Port: 8501:8501<br/>Memory Limit: 1024m (1.0 GB)]
        end
        
        subgraph Isolated Internal Services
            BackendContainer[Container: institutional_qa_backend<br/>Port: 8000 (Internal Only)<br/>Memory Limit: 1536m (1.5 GB)]
            OllamaContainer[Container: institutional_qa_ollama<br/>Port: 11434 (Internal Only)<br/>Memory Limit: 3072m (3.0 GB)]
        end
        
        subgraph Persistent Named Volumes
            ModelVol[(Named Volume: ollama_models)]
            VectorVol[(Named Volume: vectorstore_data)]
            DBVol[(Named Volume: sqlite_data)]
        end
    end

    HostUser <-->|HTTP Browser Port 8501| StreamlitContainer
    StreamlitContainer <-->|Internal HTTP JSON| BackendContainer
    BackendContainer <-->|Localhost HTTP 11434| OllamaContainer

    OllamaContainer --- ModelVol
    BackendContainer --- VectorVol
    BackendContainer --- DBVol

    subgraph Security Boundary
        AirGapWall[STRICT ZERO-WAN BOUNDARY<br/>HF_HUB_OFFLINE=1<br/>TRANSFORMERS_OFFLINE=1<br/>ANONYMIZED_TELEMETRY=False<br/>Zero Cloud APIs / Zero Telemetry]
    end

    AirGapWall -.-> StreamlitContainer
    AirGapWall -.-> BackendContainer
    AirGapWall -.-> OllamaContainer
```

---

## 5. Measured Resource Footprint per Component

| Component | Container Name | Memory Limit | Peak Measured RSS | % of 8GB Budget | Headroom Remaining |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Local LLM Engine** | `institutional_qa_ollama` | 3,072 MB | **2,460 MB (CPU) / 838 MB (GPU)** | 30.0% | +5,732 MB |
| **Backend & SQL Logic** | `institutional_qa_backend` | 1,536 MB | **601 MB** | 7.3% | +7,591 MB |
| **User Interface** | `institutional_qa_ui` | 1,024 MB | **85 MB** | 1.0% | +8,107 MB |
| **Dense Embedding Model** | Embedded (`all-MiniLM-L6-v2`) | In-Process | **92 MB** | 1.1% | Included in Backend |
| **ChromaDB Vector Store** | Embedded (`vectorstore/`) | In-Process | **115 MB** | 1.4% | Included in Backend |
| **TOTAL STACK PEAK RAM** | **Full Stack (Containers)** | **5,632 MB (< 6 GB)** | **3,146 MB (3.07 GB)** | **38.4%** | **+5,046 MB (> 5.0 GB Buffer)** |

All resource limits and performance numbers are verified via `docker stats` and logged in [`docs/RAM_BENCHMARK.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/RAM_BENCHMARK.md).
