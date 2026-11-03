"""Query Text Normalization compatibility layer.

Re-exports all normalization, abbreviation, and spell-correction utilities
from app.core.normalize to maintain complete backward compatibility across all modules.
"""

from app.core.normalize import (
    CANONICAL_TARGETS,
    EXPLICIT_TYPO_MAP,
    VALID_WORDS,
    detect_non_english,
    domain_spell_correct,
    load_domain_abbreviations as load_glossary_abbreviations,
    normalize_dates,
    normalize_percents_and_ratios,
    normalize_query_text,
    normalize_thousand_separators,
    normalize_unicode_and_characters,
    number_words_to_digits,
    sanitize_input,
)

DEFAULT_ABBREVIATIONS = load_glossary_abbreviations()

__all__ = [
    "CANONICAL_TARGETS",
    "EXPLICIT_TYPO_MAP",
    "VALID_WORDS",
    "DEFAULT_ABBREVIATIONS",
    "load_glossary_abbreviations",
    "normalize_query_text",
    "detect_non_english",
    "domain_spell_correct",
    "sanitize_input",
    "normalize_thousand_separators",
    "number_words_to_digits",
    "normalize_percents_and_ratios",
    "normalize_dates",
]
