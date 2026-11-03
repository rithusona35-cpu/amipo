"""Generate Production Architecture Diagram in PNG and PDF (Step C10).

Renders a publication-grade architecture diagram showing:
1. Six official components (UI, FastAPI Backend, Embedding Engine, ChromaDB Vector Store, SQLite Relational DB, Local LLM/Ollama).
2. Intent & Modality Router.
3. Placement Eligibility & Skill-Gap Engine.
4. Canonical Database Views (v_*).
5. Grounding & Confidence Validator.
Exports to:
- docs/architecture_diagram.png (High-res 300 DPI)
- docs/architecture_diagram.pdf (Vector format)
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
        ax.text(x + w / 2, y + h * 0.65, title, color=title_color, fontsize=11, fontweight="bold", ha="center", va="center", zorder=3)
        ax.text(x + w / 2, y + h * 0.35, subtitle, color=sub_color, fontsize=8.5, ha="center", va="center", zorder=3)

    # Helper to draw arrow
    def draw_arrow(x1, y1, x2, y2, label="", color="#38bdf8", style="->"):
        ax.annotate(
            label,
            xy=(x2, y2), xycoords="data",
            xytext=(x1, y1), textcoords="data",
            arrowprops=dict(arrowstyle=style, color=color, lw=1.8, shrinkA=5, shrinkB=5),
            color="#cbd5e1", fontsize=7.5, fontweight="bold", ha="center", va="center", zorder=4
        )

    # Title Block
    ax.text(8.0, 10.4, "LOCAL INSTITUTIONAL QUESTION-ANSWERING SYSTEM (PS7)", color="#f8fafc", fontsize=16, fontweight="bold", ha="center", va="center")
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
    draw_box(0.8, 5.8, 4.2, 1.6, "PLACEMENT & SKILL-GAP ENGINE", "CDC Policy Rule Engine | Company Tier Filtering\nSkill Gap Matrix & Catalog Module Recommender", "#1e293b", "#10b981")

    # B. Canonical Database Views & Relational Engine
    draw_box(5.8, 5.8, 4.4, 1.6, "CANONICAL VIEWS (v_*) & SQLITE 3", "7 PII-Stripped Views (v_students, v_attendance...)\nParametrized SQL Templates + AST-Guarded NL-to-SQL", "#1e293b", "#3b82f6")

    # C. Hybrid Retrieval Engine (ChromaDB + BM25)
    draw_box(11.0, 5.8, 4.2, 1.6, "HYBRID RETRIEVAL (ChromaDB + BM25)", "Dense MiniLM-L6-v2 + Lexical BM25Okapi Fusion (70/30)\nFloor 0.30 Filter | Heading/Table-Aware Chunks", "#1e293b", "#f59e0b")

    # Router Fan-out Arrows
    draw_arrow(12.0, 8.4, 2.9, 7.4, "Placement / Skill Intent", color="#10b981")
    draw_arrow(12.7, 8.4, 8.0, 7.4, "Relational Data Intent", color="#3b82f6")
    draw_arrow(13.5, 8.4, 13.1, 7.4, "Document Policy Intent", color="#f59e0b")

    # Cross links between Placement and Canonical DB
    draw_arrow(4.2, 6.6, 5.8, 6.6, "v_students / v_skills", color="#10b981", style="<->")

    # Layer 5: Evidence Aggregator & Context Builder
    draw_box(5.8, 3.6, 4.4, 1.3, "EVIDENCE BUNDLER & CONTEXT BUILDER", "Synthesizes [record_id] Tokens | Zero-Knowledge Fallback\nMandatory Citation Instruction Injection", "#1e293b", "#6366f1")

    draw_arrow(2.9, 5.8, 6.5, 4.9, "Eligibility Records", color="#10b981")
    draw_arrow(8.0, 5.8, 8.0, 4.9, "Relational Rows", color="#3b82f6")
    draw_arrow(13.1, 5.8, 9.5, 4.9, "Document Chunks", color="#f59e0b")

    # Layer 6: Local LLM Engine
    draw_box(0.8, 1.4, 4.4, 1.5, "LOCAL LLM INFERENCE (Ollama)", "Model: institution-qa (Quantized GGUF Q4_K_M)\nBase: Phi-3 Mini / Llama 3.2 / Qwen 2.5 | 100% Offline\nSingle Resident Model (OLLAMA_MAX_LOADED_MODELS=1)", "#1e1e38", "#ec4899")

    # Arrow from Context Builder to LLM
    draw_arrow(5.8, 4.1, 3.8, 2.9, "Grounded Prompt + Evidence", color="#ec4899")

    # Layer 7: Grounding & Confidence Validator
    draw_box(6.0, 1.4, 4.4, 1.5, "GROUNDING & CONFIDENCE VALIDATOR", "Strict [record_id] Citation Parser & Anti-Hallucination Guard\nHeuristic Confidence Scoring Formula (0.00 - 1.00)\nAutomated Refusal on Missing / Partial Evidence", "#1e293b", "#14b8a6")

    # LLM Draft to Validator
    draw_arrow(5.2, 2.1, 6.0, 2.1, "Raw Draft Answer", color="#ec4899")

    # Final Verified Response to Client / Gateway
    draw_arrow(8.2, 2.9, 8.2, 3.6, "Verified Response", color="#14b8a6")
    draw_arrow(7.8, 4.9, 7.8, 8.4, "Contract: Answer + Sources + Confidence", color="#14b8a6")

    # Air-Gap / Security Boundary Box
    boundary = patches.FancyBboxPatch(
        (0.4, 0.8), 15.2, 8.9,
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
    ax.text(8.0, 0.4, "Engineered for Smart India Hackathon (PS7) | Verified Deterministic Retrieval & Grounded Inferences", color="#64748b", fontsize=8.5, ha="center", va="center")

    ax.set_xlim(0, 16)
    ax.set_ylim(0, 11)
    ax.axis("off")

    png_path = DOCS_DIR / "architecture_diagram.png"
    pdf_path = DOCS_DIR / "architecture_diagram.pdf"

    plt.tight_layout()
    plt.savefig(png_path, format="png", bbox_inches="tight", dpi=300)
    plt.savefig(pdf_path, format="pdf", bbox_inches="tight")
    plt.close()

    print(f"Exported architecture diagram to:")
    print(f"  - PNG: {png_path} ({png_path.stat().st_size / 1024:.1f} KB)")
    print(f"  - PDF: {pdf_path} ({pdf_path.stat().st_size / 1024:.1f} KB)")

if __name__ == "__main__":
    generate_diagram()
