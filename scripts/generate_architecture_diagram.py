"""Generate Production Architecture Diagram in PNG and PDF.

Renders a publication-grade architecture diagram showing:
1. Six official components (UI, FastAPI Backend, Embedding Engine, ChromaDB Vector Store, SQLite Relational DB, Local LLM/Ollama).
2. Intent & Modality Router.
3. Deterministic Composer for Database & Placement answers (bypassing LLM with 0.0ms model latency).
4. Placement Eligibility & Skill-Gap Engine.
5. Canonical Database Views (v_*).
6. Evidence Bundler, Local Ollama LLM, and Grounding & Confidence Validator for Document Policy queries.
Exports to:
- docs/architecture.png and docs/architecture.pdf (Primary)
- docs/architecture_diagram.png and docs/architecture_diagram.pdf (Compatibility)
"""

from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.patches as patches

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = PROJECT_ROOT / "docs"
DOCS_DIR.mkdir(parents=True, exist_ok=True)

def generate_diagram():
    fig, ax = plt.subplots(figsize=(16, 11), dpi=300)
    ax.set_facecolor("#0b0f19")
    fig.patch.set_facecolor("#0b0f19")

    # Helper to draw rounded box
    def draw_box(x, y, w, h, title, subtitle, bg_color, border_color="#38bdf8", title_color="#ffffff", sub_color="#94a3b8"):
        rect = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.02,rounding_size=0.03",
            facecolor=bg_color,
            edgecolor=border_color,
            linewidth=2,
            zorder=2
        )
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h * 0.65, title, color=title_color, fontsize=10.5, fontweight="bold", ha="center", va="center", zorder=3)
        ax.text(x + w / 2, y + h * 0.35, subtitle, color=sub_color, fontsize=8.0, ha="center", va="center", zorder=3)

    # Helper to draw arrow
    def draw_arrow(x1, y1, x2, y2, label="", color="#38bdf8", style="->", rad=0.0):
        connectionstyle = f"arc3,rad={rad}" if rad else "arc3,rad=0"
        ax.annotate(
            label,
            xy=(x2, y2), xycoords="data",
            xytext=(x1, y1), textcoords="data",
            arrowprops=dict(
                arrowstyle=style,
                color=color,
                lw=1.8,
                shrinkA=5,
                shrinkB=5,
                connectionstyle=connectionstyle,
            ),
            color="#cbd5e1", fontsize=7.5, fontweight="bold", ha="center", va="center", zorder=4
        )

    # Title Block
    ax.text(8.0, 10.4, "AMYPO — LOCAL INSTITUTIONAL QUESTION-ANSWERING SYSTEM (PS7)", color="#f8fafc", fontsize=16, fontweight="bold", ha="center", va="center")
    ax.text(8.0, 10.05, "Production Architecture: 100% Offline, Zero Third-Party API, Guarded Grounding, Under 8 GB RAM", color="#38bdf8", fontsize=10.5, ha="center", va="center")

    # Layer 1: Client & Presentation
    draw_box(0.8, 8.4, 4.0, 1.2, "1. USER INTERFACE (Streamlit)", "Port 8501 (Published) | Strict Offline CSS | Chat & Placement Explorer", "#1e293b", "#38bdf8")
    
    # Layer 2: API Gateway
    draw_box(6.0, 8.4, 4.0, 1.2, "2. API GATEWAY (FastAPI / Uvicorn)", "Port 8000 (Internal Only) | Rate Limiter | Auth & Access Mode (Open/Strict)", "#1e293b", "#06b6d4")

    # Layer 3: Router
    draw_box(11.2, 8.4, 4.0, 1.2, "INTENT & MODALITY ROUTER", "Deterministic Regex Rules + MiniLM Semantic Fallback Classifier", "#1e1e38", "#a855f7")

    # Draw arrows Layer 1 -> 2 -> 3
    draw_arrow(4.8, 9.0, 6.0, 9.0, "HTTP / JSON")
    draw_arrow(10.0, 9.0, 11.2, 9.0, "Dispatched Query")

    # Layer 4: Parallel Engines
    # A. Placement Engine
    draw_box(0.8, 6.0, 4.2, 1.5, "PLACEMENT & SKILL-GAP ENGINE", "CDC Policy Rule Engine | Company Tier Filtering\nSkill Gap Matrix & Catalog Module Recommender", "#1e293b", "#10b981")

    # B. Canonical Database Views & Relational Engine
    draw_box(5.8, 6.0, 4.4, 1.5, "CANONICAL VIEWS (v_*) & SQLITE 3", "7 PII-Stripped Views (v_students, v_attendance...)\nParametrized SQL Templates + AST-Guarded NL-to-SQL", "#1e293b", "#3b82f6")

    # C. Hybrid Retrieval Engine (ChromaDB + BM25)
    draw_box(11.0, 6.0, 4.2, 1.5, "HYBRID RETRIEVAL (ChromaDB + BM25)", "Dense MiniLM-L6-v2 + Lexical BM25Okapi Fusion (70/30)\nFloor 0.30 Filter | Heading/Table-Aware Chunks", "#1e293b", "#f59e0b")

    # Router Fan-out Arrows
    draw_arrow(12.0, 8.4, 2.9, 7.5, "Placement / Skill Intent", color="#10b981")
    draw_arrow(12.7, 8.4, 8.0, 7.5, "Relational Data Intent", color="#3b82f6")
    draw_arrow(13.5, 8.4, 13.1, 7.5, "Document Policy Intent", color="#f59e0b")

    # Cross links between Placement and Canonical DB
    draw_arrow(4.2, 6.75, 5.8, 6.75, "v_students / v_skills", color="#10b981", style="<->")

    # Layer 5A: DETERMINISTIC COMPOSER (Fast-Path for Database & Placement)
    draw_box(1.0, 3.4, 5.8, 1.6, "DETERMINISTIC COMPOSER (Zero-LLM Fast-Path)", "Template-Constrained Response Builder | llm=0.0ms | 100% Precision\nCanonical [table:id] Sources | Zero-Hallucination for DB & Placement", "#064e3b", "#34d399", title_color="#6ee7b7", sub_color="#a7f3d0")

    # Layer 5B: Evidence Aggregator & Context Builder (for Document RAG)
    draw_box(8.5, 3.4, 6.7, 1.6, "EVIDENCE BUNDLER & RAG CONTEXT BUILDER", "Synthesizes [doc_id_pX_cY] Tokens | Window Expansion\nMandatory Citation Instruction Injection for Document Inquiries", "#1e293b", "#f59e0b")

    # Arrows into Deterministic Composer
    draw_arrow(2.9, 6.0, 2.9, 5.0, "Eligibility Records", color="#10b981")
    draw_arrow(6.5, 6.0, 5.0, 5.0, "Relational Rows", color="#3b82f6")

    # Arrow from Deterministic Composer directly back to API Gateway (fast-path)
    draw_arrow(2.0, 5.0, 6.2, 8.4, "Instant Deterministic Answer (llm=0ms, conf=0.98)", color="#34d399", rad=-0.2)

    # Arrow into Evidence Bundler from Hybrid Retrieval
    draw_arrow(13.1, 6.0, 12.0, 5.0, "Document Chunks", color="#f59e0b")

    # Layer 6: Local LLM Engine (Only for Document & Un-templated queries)
    draw_box(7.5, 1.2, 4.2, 1.4, "LOCAL LLM INFERENCE (Ollama)", "Model: institution-qa (GGUF Q4_K_M)\nBase: Qwen 2.5 3B / Phi-3 Mini | 100% Offline\nSingle Resident Model (Max Load=1)", "#1e1e38", "#ec4899")

    # Arrow from Context Builder to LLM
    draw_arrow(10.5, 3.4, 9.6, 2.6, "Grounded Prompt + Evidence", color="#ec4899")

    # Layer 7: Grounding & Confidence Validator
    draw_box(12.0, 1.2, 3.4, 1.4, "GROUNDING VALIDATOR", "Strict [record_id] Substring Check\nConfidence Formula (0.00 - 1.00)\nRefusal on Missing Evidence", "#1e293b", "#14b8a6")

    # LLM Draft to Validator
    draw_arrow(11.7, 1.9, 12.0, 1.9, "Draft Answer", color="#ec4899")

    # Validator to Gateway
    draw_arrow(13.5, 2.6, 8.5, 8.4, "Validated RAG Response (Sources + Confidence)", color="#14b8a6", rad=0.25)

    # Air-Gap / Security Boundary Box
    boundary = patches.FancyBboxPatch(
        (0.4, 0.6), 15.2, 9.1,
        boxstyle="round,pad=0.03,rounding_size=0.04",
        facecolor="none",
        edgecolor="#ef4444",
        linestyle="--",
        linewidth=1.8,
        zorder=1
    )
    ax.add_patch(boundary)
    ax.text(1.2, 9.55, "STRICT AIR-GAP BOUNDARY (HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1, ZERO WAN ACCESS)", color="#ef4444", fontsize=8.5, fontweight="bold", zorder=3)

    # Footer note
    ax.text(8.0, 0.3, "Engineered for Smart India Hackathon (PS7) | Verified Deterministic Retrieval & Grounded Inferences", color="#64748b", fontsize=8.5, ha="center", va="center")

    ax.set_xlim(0, 16)
    ax.set_ylim(0, 11)
    ax.axis("off")

    png_primary = DOCS_DIR / "architecture.png"
    pdf_primary = DOCS_DIR / "architecture.pdf"
    png_compat = DOCS_DIR / "architecture_diagram.png"
    pdf_compat = DOCS_DIR / "architecture_diagram.pdf"

    plt.tight_layout()
    plt.savefig(png_primary, format="png", bbox_inches="tight", dpi=300)
    plt.savefig(pdf_primary, format="pdf", bbox_inches="tight")
    plt.savefig(png_compat, format="png", bbox_inches="tight", dpi=300)
    plt.savefig(pdf_compat, format="pdf", bbox_inches="tight")
    plt.close()

    print(f"Exported architecture diagrams to:")
    print(f"  - PNG Primary: {png_primary} ({png_primary.stat().st_size / 1024:.1f} KB)")
    print(f"  - PDF Primary: {pdf_primary} ({pdf_primary.stat().st_size / 1024:.1f} KB)")
    print(f"  - PNG Compatibility: {png_compat} ({png_compat.stat().st_size / 1024:.1f} KB)")
    print(f"  - PDF Compatibility: {pdf_compat} ({pdf_compat.stat().st_size / 1024:.1f} KB)")

if __name__ == "__main__":
    generate_diagram()
