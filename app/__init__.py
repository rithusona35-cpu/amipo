"""Local Database Question-Answering System Application Package."""

import sys
import types

try:
    import pymupdf  # noqa: F401
except ImportError:
    try:
        import fitz  # type: ignore
        sys.modules["pymupdf"] = fitz
    except ImportError:
        pass

# Compatibility bridge across SentenceTransformers 2.x and 3.x+ internal module hierarchies
try:
    import sentence_transformers
    import sentence_transformers.models

    if "sentence_transformers.base" not in sys.modules:
        base_mod = types.ModuleType("sentence_transformers.base")
        base_modules_mod = types.ModuleType("sentence_transformers.base.modules")
        sys.modules["sentence_transformers.base"] = base_mod
        sys.modules["sentence_transformers.base.modules"] = base_modules_mod
        sys.modules["sentence_transformers.base.modules.transformer"] = sentence_transformers.models
        sys.modules["sentence_transformers.base.modules.normalize"] = sentence_transformers.models

    if "sentence_transformers.sentence_transformer" not in sys.modules:
        st_mod = types.ModuleType("sentence_transformers.sentence_transformer")
        st_modules_mod = types.ModuleType("sentence_transformers.sentence_transformer.modules")
        sys.modules["sentence_transformers.sentence_transformer"] = st_mod
        sys.modules["sentence_transformers.sentence_transformer.modules"] = st_modules_mod
        sys.modules["sentence_transformers.sentence_transformer.modules.pooling"] = sentence_transformers.models
except Exception:
    pass
