"""Unit and integration tests for STEP INPUT: Resilient understanding without large models."""

import pytest
from app.core.config import settings
from app.core.normalize import (
    detect_non_english,
    domain_spell_correct,
    load_domain_abbreviations,
    normalize_dates,
    normalize_percents_and_ratios,
    normalize_query_text,
    normalize_thousand_separators,
    normalize_unicode_and_characters,
    number_words_to_digits,
    sanitize_input,
)
from app.core.orchestrator import _answer_question_pipeline
from app.models.schemas import AskRequest


# ==============================================================================
# 1. Normalization Components
# ==============================================================================

def test_unicode_and_punctuation_normalization():
    # Curly quotes and dashes
    raw = "What is “TechNova” and student’s — minimum attendance?"
    norm = normalize_unicode_and_characters(raw)
    assert '"TechNova"' in norm
    assert "student's" in norm
    assert "-" in norm

    # Non-breaking space and RTL control marks
    raw_rtl = "Query with\u00a0non-breaking space and\u200e RTL marks\u202e."
    norm_rtl = normalize_unicode_and_characters(raw_rtl)
    assert "\u00a0" not in norm_rtl
    assert "\u200e" not in norm_rtl
    assert "\u202e" not in norm_rtl


def test_thousand_separators():
    assert normalize_thousand_separators("Total 1,096 students enrolled.") == "Total 1096 students enrolled."
    assert normalize_thousand_separators("Condonation fee is INR 2,000.") == "Condonation fee is INR 2000."
    assert normalize_thousand_separators("Package is 12,00,000 per annum.") == "Package is 1200000 per annum."
    # Comma lists should not be corrupted
    assert normalize_thousand_separators("Students 1, 2, and 3") == "Students 1, 2, and 3"


def test_number_words_to_digits():
    # Decimals
    assert number_words_to_digits("students with eight point five cgpa") == "students with 8.5 cgpa"
    assert number_words_to_digits("cgpa seven point two") == "cgpa 7.2"

    # Compound numbers
    assert number_words_to_digits("attendance below seventy five percent") == "attendance below 75 percent"
    assert number_words_to_digits("twenty three credits completed") == "23 credits completed"

    # Ordinals
    assert number_words_to_digits("first year nominal roll") == "1st year nominal roll"
    assert number_words_to_digits("students in fifth semester") == "students in 5th semester"

    # Multipliers & single numbers
    assert number_words_to_digits("three arrears") == "3 arrears"
    assert number_words_to_digits("fee of five hundred rupees") == "fee of 500 rupees"
    assert number_words_to_digits("two thousand rupees") == "2000 rupees"


def test_percents_and_ratios():
    assert normalize_percents_and_ratios("75 percent") == "75%"
    assert normalize_percents_and_ratios("75 per cent") == "75%"
    assert normalize_percents_and_ratios("75 percentage") == "75%"
    assert normalize_percents_and_ratios("75 %") == "75%"
    assert normalize_percents_and_ratios("8.5 / 10") == "8.5"
    assert normalize_percents_and_ratios("8.5 out of 10") == "8.5"
    assert normalize_percents_and_ratios("ratio 3 to 1") == "ratio 3:1"


def test_date_normalization():
    assert normalize_dates("published on 26th October 2026") == "published on 2026-10-26"
    assert normalize_dates("effective 26 Oct 2026") == "effective 2026-10-26"
    assert normalize_dates("effective October 26, 2026") == "effective 2026-10-26"
    assert normalize_dates("deadline 26-10-2026") == "deadline 2026-10-26"
    assert normalize_dates("deadline 26/10/2026") == "deadline 2026-10-26"


# ==============================================================================
# 2. Domain Spell-Correction & Exact Entity Protection
# ==============================================================================

def test_domain_spell_correction_fixes_typos():
    corrected = domain_spell_correct("What is the min attendence and condonaton policy?")
    assert "attendance" in corrected
    assert "condonation" in corrected

    corrected_dep = domain_spell_correct("Show total stenegeth in deparment of computer science")
    assert "strength" in corrected_dep
    assert "department" in corrected_dep


def test_exact_known_entities_never_corrected():
    # TechNova, CoreMech, Infosys, etc. must NEVER be altered
    assert "TechNova" in domain_spell_correct("Tell me about TechNova placement package")
    assert "CoreMech" in domain_spell_correct("What are CoreMech eligibility criteria?")
    assert "Infosys" in domain_spell_correct("What roles does Infosys offer?")
    assert "STU001" in domain_spell_correct("Check grades for STU001")
    assert "CS301" in domain_spell_correct("What is syllabus for CS301?")


# ==============================================================================
# 3. Abbreviations & Glossary Integration
# ==============================================================================

def test_abbreviation_expansion():
    abbrevs = load_domain_abbreviations()
    assert abbrevs.get("dept") == "department"
    assert abbrevs.get("sem") == "semester"
    assert abbrevs.get("att") == "attendance"
    assert abbrevs.get("cse") == "Computer Science"
    assert abbrevs.get("ece") == "Electronics"
    assert abbrevs.get("mech") == "Mechanical"
    assert abbrevs.get("cdc") == "placement"

    norm = normalize_query_text("How many students in cse dept 5th sem?")
    assert "Computer Science" in norm
    assert "department" in norm
    assert "semester" in norm


# ==============================================================================
# 4. Local Non-English Detection
# ==============================================================================

def test_non_english_script_detection():
    # Devanagari (Hindi)
    is_non_eng, reason = detect_non_english("छात्र उपस्थिति क्या है?")
    assert is_non_eng is True
    assert "Devanagari" in reason

    # Tamil
    is_non_eng, reason = detect_non_english("மாணவர் வருகை விவரங்கள்")
    assert is_non_eng is True
    assert "Tamil" in reason

    # Cyrillic
    is_non_eng, reason = detect_non_english("Каковы правила посещаемости?")
    assert is_non_eng is True
    assert "Cyrillic" in reason

    # Arabic
    is_non_eng, reason = detect_non_english("ما هي متطلبات الحضور؟")
    assert is_non_eng is True
    assert "Arabic" in reason

    # Spanish with inverted question marks or multiple Spanish stop words
    is_non_eng, reason = detect_non_english("¿Donde estan los estudiantes?")
    assert is_non_eng is True

    # Standard English query should NOT be flagged as non-English
    is_eng, _ = detect_non_english("What is the minimum attendance required for examinations?")
    assert is_eng is False


# ==============================================================================
# 5. Input Resilience (Sanitization, Empty, Long, Emojis, HTML, Null-Bytes)
# ==============================================================================

def test_sanitize_null_bytes():
    clean, err, _ = sanitize_input("What is\x00 the curfew\x00 time?")
    assert "\x00" not in clean
    assert err is None
    assert "What is the curfew time?" in clean


def test_sanitize_html():
    clean, err, _ = sanitize_input("<p>What is the <b>minimum attendance</b>?</p><script>alert('xss')</script>")
    assert "<script>" not in clean
    assert "alert" not in clean
    assert "<p>" not in clean
    assert "What is the minimum attendance?" in clean
    assert err is None


def test_sanitize_length_limit():
    long_q = "What is the attendance policy? " * 50  # > 1000 characters
    clean, err, refusal = sanitize_input(long_q, max_length=1000)
    assert err is not None
    assert "exceeds the maximum allowed length of 1000" in err
    assert refusal == "query_too_long"


def test_sanitize_empty_and_emoji():
    # Empty
    clean, err, refusal = sanitize_input("   ")
    assert err is not None
    assert "valid question" in err
    assert refusal == "invalid_input"

    # Emoji only
    clean, err, refusal = sanitize_input("😀🎉🎓🏫🚀")
    assert err is not None
    assert "only emojis or symbols" in err
    assert refusal == "invalid_input"

    # Very short input (< 2 alphanumeric characters)
    clean, err, refusal = sanitize_input("?")
    assert err is not None
    assert "too short" in err
    assert refusal == "invalid_input"


# ==============================================================================
# 6. Pipeline Resilience Integration Tests
# ==============================================================================

def test_pipeline_handles_very_long_input_cleanly():
    req = AskRequest.model_construct(question="a" * 1200, user_id="student_aarav")
    resp = _answer_question_pipeline(req)
    assert resp is not None
    assert "exceeds the maximum allowed length" in resp.answer
    assert getattr(resp, "_refusal_reason", None) == "query_too_long"


def test_pipeline_handles_emoji_only_cleanly():
    req = AskRequest(question="😀🎉🚀💯", user_id="student_aarav")
    resp = _answer_question_pipeline(req)
    assert resp is not None
    assert "only emojis or symbols" in resp.answer
    assert getattr(resp, "_refusal_reason", None) == "invalid_input"


def test_pipeline_handles_html_sanitized_processing():
    req = AskRequest(question="<b>What is the</b> <i>attendance condonation</i> policy?", user_id="student_aarav")
    resp = _answer_question_pipeline(req)
    assert resp is not None
    # Pipeline successfully answers without HTML tags
    assert "condonation" in resp.answer.lower() or "attendance" in resp.answer.lower()


def test_pipeline_handles_non_english_cleanly():
    # Out of scope / unconfident non-English inquiry
    req = AskRequest(question="¿Cual es el pronostico del tiempo para hoy?", user_id="student_aarav")
    resp = _answer_question_pipeline(req)
    assert resp is not None
    # Must reply in English that only English is supported, without claiming multilingual support
    assert "Only English language inquiries are supported" in resp.answer
    assert getattr(resp, "_refusal_reason", None) == "unsupported_language"
