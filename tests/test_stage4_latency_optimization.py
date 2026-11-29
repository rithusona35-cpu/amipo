"""Regression tests for Stage 4: EntityRegistry O(1) loading and cold-start normalization speed."""

import time

from app.core.entities import EntityType, get_entity_registry, reset_entity_registry
from app.core.normalize import normalize_query_text


def test_entity_registry_cold_load_avoids_quadratic_bottleneck():
    """Loading 8,600+ students from institution.db must take < 1.0s via O(1) set deduplication."""
    reset_entity_registry()
    t0 = time.perf_counter()
    reg = get_entity_registry(force_reload=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(reg.candidates_by_type[EntityType.STUDENT]) >= 16
    assert elapsed_ms < 1000.0, f"EntityRegistry cold load regressed to {elapsed_ms:.1f}ms"


def test_normalize_query_text_cold_timing_and_entity_preservation():
    """Cold normalization + spell correction completes quickly without mutating known entities."""
    reset_entity_registry()
    t0 = time.perf_counter()
    out_entity = normalize_query_text("What is the CGPA of Aarav Sharma (STU001) at TechNova Systems for CS301?")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 1000.0, f"Cold normalize_query_text took {elapsed_ms:.1f}ms"
    assert "STU001" in out_entity
    assert "Aarav Sharma" in out_entity
    assert "TechNova Systems" in out_entity
    assert "CS301" in out_entity

    # Domain typo & abbreviation normalization still works cleanly
    out_typo = normalize_query_text("Check attndnce for cse studnt")
    assert "attendance" in out_typo.lower()
    assert "computer science" in out_typo.lower()
    assert "student" in out_typo.lower()
