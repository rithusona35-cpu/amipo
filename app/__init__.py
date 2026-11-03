"""Local Database Question-Answering System Application Package."""

import sys

try:
    import pymupdf  # noqa: F401
except ImportError:
    try:
        import fitz  # type: ignore
        sys.modules["pymupdf"] = fitz
    except ImportError:
        pass
