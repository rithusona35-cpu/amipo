"""Query Text Normalization, Resilience, and Input Sanitization Module (STEP INPUT).

Provides comprehensive pre-processing for user queries:
1. Normalization: case, whitespace, unicode, punctuation, number words to digits,
   percent and ratio formats, dates, thousand separators.
2. Domain-vocabulary spell-correction (rapidfuzz, local only) using entity names
   and policy terms; never corrects an exact known entity.
3. Domain glossary (config/domain_glossary.yaml) and abbreviations (config/abbreviations.yaml)
   integration so answers and extraction use canonical institutional terminology.
4. Local offline non-English detection (heuristic and script-based; answers in English
   only if router is confident in an in-scope intent, otherwise polite refusal).
5. Input resilience: handles very short, very long (> configured limit), empty, emoji,
   RTL, HTML, and null-byte inputs safely with clean messages, never a crash.
"""

from functools import lru_cache
import html
import logging
from pathlib import Path
import re
import unicodedata
from typing import Any, Dict, List, Optional, Set, Tuple

from rapidfuzz import fuzz, process
import yaml

from app.core.config import settings

logger = logging.getLogger(__name__)

# ==============================================================================
# 1. Number Words and Formatting Mappings
# ==============================================================================

NUMBER_WORDS_MAP: Dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

ORDINALS_MAP: Dict[str, str] = {
    "first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th",
    "fifth": "5th", "sixth": "6th", "seventh": "7th", "eighth": "8th",
    "ninth": "9th", "tenth": "10th",
}

MONTH_MAP: Dict[str, str] = {
    "january": "01", "jan": "01", "february": "02", "feb": "02",
    "march": "03", "mar": "03", "april": "04", "apr": "04",
    "may": "05", "june": "06", "jun": "06", "july": "07", "jul": "07",
    "august": "08", "aug": "08", "september": "09", "sep": "09", "sept": "09",
    "october": "10", "oct": "10", "november": "11", "nov": "11",
    "december": "12", "dec": "12",
}

# Explicit dictionary of common typographical errors
EXPLICIT_TYPO_MAP: Dict[str, str] = {
    "sterength": "strength",
    "competeld": "completed",
    "complted": "completed",
    "completeld": "completed",
    "completd": "completed",
    "aplication": "application",
    "applicatn": "application",
    "applicaton": "application",
    "calender": "calendar",
    "timetabel": "timetable",
    "stength": "strength",
    "stenght": "strength",
    "stenegeth": "strength",
    "strenght": "strength",
    "strenth": "strength",
    "stregnth": "strength",
    "strengh": "strength",
    "stregth": "strength",
    "strenths": "strengths",
    "strenghts": "strengths",
    "smalest": "smallest",
    "fewst": "fewest",
    "avrage": "average",
    "attendence": "attendance",
    "attandance": "attendance",
    "atendance": "attendance",
    "attendece": "attendance",
    "attendace": "attendance",
    "deparment": "department",
    "departmnt": "department",
    "departement": "department",
    "admision": "admission",
    "admissoin": "admission",
    "admisson": "admission",
    "placment": "placement",
    "placemnt": "placement",
    "semister": "semester",
    "semster": "semester",
    "eligable": "eligible",
    "eligble": "eligible",
    "eligiblity": "eligibility",
    "curfiew": "curfew",
    "curfeww": "curfew",
    "hostal": "hostel",
    "hostle": "hostel",
    "syllubus": "syllabus",
    "syllbus": "syllabus",
    "shedule": "schedule",
    "schedual": "schedule",
    "scheduale": "schedule",
    "skedule": "schedule",
    "regulatn": "regulation",
    "regulaion": "regulation",
    "regualtion": "regulation",
    "regualtions": "regulations",
    "condonaton": "condonation",
    "condonashun": "condonation",
    "reevaluation": "re-evaluation",
    "reevaluatn": "re-evaluation",
    "re-eval": "re-evaluation",
    "reeval": "re-evaluation",
    "paprs": "papers",
    "papr": "paper",
    "studnt": "student",
    "jb": "job",
}

# Core institutional domain target words for spell correction
CANONICAL_TARGETS: List[str] = [
    "strength", "attendance", "department", "college", "university",
    "admission", "admissions", "placement", "placements", "semester",
    "eligible", "eligibility", "condonation", "schedule", "syllabus",
    "examination", "examinations", "hostel", "scholarship", "company",
    "companies", "arrear", "arrears", "curfew", "re-evaluation",
    "photocopy", "malpractice", "detention", "credits", "transcript",
    "criteria", "candidate", "candidates", "interview", "package",
    "completed", "pending", "application", "calendar",
]

# Words that should NEVER be replaced (valid vocabulary)
VALID_WORDS: Set[str] = {
    "student", "students", "course", "courses", "department", "departments",
    "strength", "strengths", "attendance", "college", "colleges", "university",
    "universities", "admission", "admissions", "placement", "placements",
    "semester", "semesters", "eligible", "eligibility", "condonation",
    "schedule", "schedules", "syllabus", "syllabi", "grade", "grades",
    "mark", "marks", "exam", "exams", "examination", "examinations",
    "rule", "rules", "regulation", "regulations", "policy", "policies",
    "hostel", "hostels", "fee", "fees", "tuition", "scholarship", "scholarships",
    "company", "companies", "package", "packages", "role", "roles",
    "cutoff", "cutoffs", "intake", "enrollment", "nominal", "roll",
    "branch", "branches", "curfew", "mess", "library", "arrear", "arrears",
    "scholar", "scholars", "day", "days", "night", "leave", "visit", "visitors",
    "cgpa", "gpa", "total", "count", "average", "highest", "lowest",
    "who", "what", "which", "where", "when", "why", "how", "many",
    "is", "are", "can", "does", "will", "show", "list", "give", "tell",
    "whole", "entire", "all", "each", "every", "per", "across",
    "code", "credit", "credits", "session", "class", "classes",
    "medical", "certificate", "detention", "detained", "tier", "offer",
    "completed", "pending", "application", "calendar",
}

# Regex to detect emoji / pictograph characters
EMOJI_PATTERN = re.compile(
    r"[\U00010000-\U0010ffff\u2600-\u27bf\u2300-\u23ff\u2b50\u2b55\u200d\ufe0f]",
    flags=re.UNICODE,
)

# Regex to detect RTL directional format controls
RTL_MARKS_PATTERN = re.compile(r"[\u200e\u200f\u202a-\u202e\u061c]")

# ==============================================================================
# 2. Configuration Loaders (Glossary & Abbreviations)
# ==============================================================================

@lru_cache(maxsize=1)
def load_domain_abbreviations() -> Dict[str, str]:
    """Loads domain abbreviations from config/abbreviations.yaml or config/domain_glossary.yaml."""
    abbrevs: Dict[str, str] = {
        "dept": "department",
        "depts": "departments",
        "sem": "semester",
        "sems": "semesters",
        "colg": "college",
        "clg": "college",
        "colege": "college",
        "collegue": "college",
        "cdc": "placement",
        "sde": "software development engineer",
        "ctc": "package",
        "lpa": "lpa",
        "hod": "head of department",
        "cgpa": "cgpa",
        "gpa": "cgpa",
        "sgpa": "sgpa",
        "sec": "section",
        "reg": "registration",
        "att": "attendance",
        "attnd": "attendance",
        "cond": "condonation",
        "arrear": "arrears",
        "eval": "evaluation",
        "reeval": "re-evaluation",
        "reval": "re-evaluation",
        "lib": "library",
        "supp": "supplementary",
        "supple": "supplementary",
        "med": "medical",
        "cert": "certificate",
        "cse": "Computer Science",
        "cs": "Computer Science",
        "compsci": "Computer Science",
        "it": "Information Technology",
        "infotech": "Information Technology",
        "ece": "Electronics",
        "ee": "Electronics",
        "mech": "Mechanical",
        "me": "Mechanical",
    }

    # 1. Try config/abbreviations.yaml
    for cand_path in [Path("config/abbreviations.yaml"), Path("config/abbreviations"), Path("../config/abbreviations.yaml")]:
        if cand_path.is_file():
            try:
                with open(cand_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                raw_abbrevs = data.get("abbreviations", data)
                if isinstance(raw_abbrevs, dict):
                    for k, v in raw_abbrevs.items():
                        if isinstance(k, str) and isinstance(v, str):
                            abbrevs[k.lower()] = v
            except Exception as exc:
                logger.debug("Failed reading abbreviations from %s: %s", cand_path, exc)
            break

    # 2. Merge any abbreviations defined in domain_glossary.yaml
    glossary_path = Path("config/domain_glossary.yaml")
    if glossary_path.exists():
        try:
            with open(glossary_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            custom = data.get("abbreviations", {})
            if isinstance(custom, dict):
                abbrevs.update({k.lower(): str(v) for k, v in custom.items()})
        except Exception as exc:
            logger.debug("Failed reading abbreviations from domain_glossary.yaml: %s", exc)

    return abbrevs


@lru_cache(maxsize=1)
def load_glossary_synonyms() -> Dict[str, str]:
    """Loads multi-word synonym phrases and canonical domain replacements."""
    synonyms: Dict[str, str] = {
        r"\bclass\s+timetable\b": "schedule",
        r"\blecture\s+schedule\b": "schedule",
        r"\bcurfew\s+timings?\b": "curfew",
        r"\bnight\s+curfew\b": "curfew",
        r"\bstanding\s+arrears?\b": "arrears",
        r"\bgrade\s+point\s+average\b": "cgpa",
        r"\bcumulative\s+grade\s+point\s+average\b": "cgpa",
        r"\bpassing\s+criteria\b": "passing rules",
        r"\bvisiting\s+companies\b": "recruiting companies",
        r"\bplacement\s+drive\b": "placements",
        r"\b(?:first[- ]year|1st[- ]year)\s+(?:ug\s+)?(?:admitted\s+)?nominal\s+rolls?\b": "1st-year admitted students",
        r"\bcaution\s+money\b": "caution deposit",
        r"\bchill\s+(?:inside|in)\b": "visit",
        r"\bhostel\s+bedrooms?\b": "hostel rooms",
    }
    return synonyms


# ==============================================================================
# 3. Unicode, Whitespace, and Sanitization
# ==============================================================================

def normalize_unicode_and_characters(text: str) -> str:
    """Normalizes unicode characters, typographic quotes, dashes, and directional marks."""
    if not text:
        return ""

    # NFKD decomposition + normalization
    text = unicodedata.normalize("NFKD", text)

    # Straighten curly quotes and apostrophes
    text = text.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'").replace("`", "'")

    # Normalize dashes and hyphens
    text = text.replace("—", "-").replace("–", "-")

    # Replace non-breaking and unusual spaces with standard space
    text = text.replace("\u00a0", " ").replace("\u200b", "")

    # Strip RTL formatting control characters
    text = RTL_MARKS_PATTERN.sub("", text)

    return text


def sanitize_input(raw_text: str, max_length: Optional[int] = None) -> Tuple[str, Optional[str], Optional[str]]:
    """Sanitizes user input safely against null-bytes, extreme length, HTML tags, and emojis.

    Returns:
        (sanitized_text, error_message, refusal_reason)
        If valid, error_message and refusal_reason are None.
    """
    if raw_text is None:
        return ("", "Please provide a valid question about student records, course attendance, grades, placement drives, or institutional policies.", "invalid_input")

    # 1. Null-byte removal
    text = raw_text.replace("\x00", "")

    # 2. Configured length check (reject over limit)
    limit = max_length or getattr(settings, "max_question_length", 1000)
    if len(text) > limit:
        return (
            text[:limit],
            f"Your inquiry exceeds the maximum allowed length of {limit} characters. Please shorten your question and try again.",
            "query_too_long",
        )

    # 3. HTML tag sanitization
    if "<" in text and ">" in text:
        # Strip script and style contents
        text = re.sub(r"(?is)<(script|style).*?>.*?(</\1>)", " ", text)
        # Strip HTML tags
        text = re.sub(r"<[^>]+>", " ", text)
        # Unescape HTML entities
        text = html.unescape(text)
        # Clean space before punctuation introduced by tag stripping
        text = re.sub(r"\s+([,\.!\?])", r"\1", text)

    # 4. Unicode & Character normalization
    text = normalize_unicode_and_characters(text)

    # 5. Check emoji-only input
    has_emojis = bool(EMOJI_PATTERN.search(text))
    text_no_emojis = EMOJI_PATTERN.sub(" ", text)

    # 6. Whitespace cleanup
    cleaned = re.sub(r"\s+", " ", text_no_emojis).strip()
    cleaned = re.sub(r"\s+([,\.!\?])", r"\1", cleaned)

    alphanumeric_chars = re.sub(r"[^\w]", "", cleaned)

    # Empty or punctuation-only check
    if not cleaned or not alphanumeric_chars:
        if has_emojis:
            return (
                cleaned,
                "Your inquiry contains only emojis or symbols. Please ask a question in English using words.",
                "invalid_input",
            )
        if len(cleaned) < 2 and cleaned:
            return (
                cleaned,
                "Your inquiry is too short to understand. Please provide a more detailed question.",
                "invalid_input",
            )
        return (
            cleaned,
            "Please provide a valid question about student records, course attendance, grades, placement drives, or institutional policies.",
            "invalid_input",
        )

    # 7. Very short input check (< 2 alphanumeric characters, e.g. "?", "a", "x")
    if len(alphanumeric_chars) < 2 and cleaned.lower() not in {"hi", "ok", "cs"}:
        return (
            cleaned,
            "Your inquiry is too short to understand. Please provide a more detailed question.",
            "invalid_input",
        )

    return (cleaned, None, None)


# ==============================================================================
# 4. Number Words, Percents, Ratios, Dates, and Thousand Separators
# ==============================================================================

def normalize_thousand_separators(text: str) -> str:
    """Removes commas used as thousand separators in numbers (e.g. '1,096' -> '1096', 'INR 2,000' -> 'INR 2000')."""
    # Matches commas between digits where followed by 2 or 3 digits (supports Western and Indian systems)
    return re.sub(r"(?<=\d),(?=\d{2,3}(?:[,\s\.\?!]|$))", "", text)


def number_words_to_digits(text: str) -> str:
    """Converts number words to standard digits (e.g., 'eight point five' -> '8.5', 'seventy five' -> '75')."""
    if not text:
        return ""

    result = text

    # Phase A: Decimal number words: "eight point five", "seven point two five"
    num_digits_regex = r"(zero|one|two|three|four|five|six|seven|eight|nine)"
    def replace_decimal(m: re.Match) -> str:
        w1 = str(NUMBER_WORDS_MAP[m.group(1).lower()])
        w2 = str(NUMBER_WORDS_MAP[m.group(2).lower()])
        w3 = str(NUMBER_WORDS_MAP[m.group(3).lower()]) if m.group(3) else ""
        return f"{w1}.{w2}{w3}"

    dec_pat = re.compile(rf"\b{num_digits_regex}\s+point\s+{num_digits_regex}(?:\s+{num_digits_regex})?\b", re.IGNORECASE)
    result = dec_pat.sub(replace_decimal, result)

    # Phase B: Compound number words: "seventy five", "seventy-five", "twenty three"
    tens_regex = r"(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    ones_regex = r"(one|two|three|four|five|six|seven|eight|nine)"
    def replace_compound(m: re.Match) -> str:
        t = NUMBER_WORDS_MAP[m.group(1).lower()]
        o = NUMBER_WORDS_MAP[m.group(2).lower()]
        return str(t + o)

    comp_pat = re.compile(rf"\b{tens_regex}[-\s]+{ones_regex}\b", re.IGNORECASE)
    result = comp_pat.sub(replace_compound, result)

    # Phase C: Ordinals: "first" -> "1st", "fifth" -> "5th"
    for ord_word, ord_num in ORDINALS_MAP.items():
        result = re.sub(rf"\b{ord_word}\b", ord_num, result, flags=re.IGNORECASE)

    # Phase D: Multipliers like 'two thousand', 'five hundred'
    result = re.sub(
        r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\s+thousand\b",
        lambda m: str(NUMBER_WORDS_MAP[m.group(1).lower()] * 1000),
        result,
        flags=re.IGNORECASE,
    )
    result = re.sub(
        r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\s+hundred\b",
        lambda m: str(NUMBER_WORDS_MAP[m.group(1).lower()] * 100),
        result,
        flags=re.IGNORECASE,
    )

    # Phase E: Standalone number words
    for w, val in NUMBER_WORDS_MAP.items():
        result = re.sub(rf"\b{w}\b", str(val), result, flags=re.IGNORECASE)

    return result


def normalize_percents_and_ratios(text: str) -> str:
    """Normalizes percentage expressions ('75 percent' -> '75%') and ratios ('8.5/10' -> '8.5')."""
    if not text:
        return ""

    # Percentages: "75 percent", "75 per cent", "75 percentage", "75 %" -> "75%"
    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:%|percent\b|per\s+cent\b|percentage\b)", r"\1%", text, flags=re.IGNORECASE)

    # Ratio / Out of 10 for CGPA: "8.5 / 10", "8.5 out of 10" -> "8.5"
    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:/|out\s+of)\s*10(?:\.0)?\b", r"\1", text, flags=re.IGNORECASE)

    # Ratio notation: "3 to 1" -> "3:1"
    text = re.sub(r"\b(\d+)\s+to\s+(\d+)\b", r"\1:\2", text)

    return text


def normalize_dates(text: str) -> str:
    """Normalizes various institutional calendar date representations into standard YYYY-MM-DD format."""
    if not text:
        return ""

    # Format 1: "26th October 2026", "26 Oct 2026", "26 October 2026"
    def repl_day_month_yr(m: re.Match) -> str:
        d = int(m.group(1))
        m_str = m.group(2).lower()
        yr = m.group(3)
        mm = MONTH_MAP.get(m_str, "01")
        return f"{yr}-{mm}-{d:02d}"

    text = re.sub(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)[,\s]+(202\d)\b",
        repl_day_month_yr,
        text,
    )

    # Format 2: "October 26th, 2026", "Oct 26, 2026"
    def repl_month_day_yr(m: re.Match) -> str:
        m_str = m.group(1).lower()
        d = int(m.group(2))
        yr = m.group(3)
        mm = MONTH_MAP.get(m_str, "01")
        return f"{yr}-{mm}-{d:02d}"

    text = re.sub(
        r"\b([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?[,\s]+(202\d)\b",
        repl_month_day_yr,
        text,
    )

    # Format 3: "26-10-2026" or "26/10/2026" -> "2026-10-26"
    def repl_dd_mm_yyyy(m: re.Match) -> str:
        d = int(m.group(1))
        m_val = int(m.group(2))
        yr = m.group(3)
        if 1 <= d <= 31 and 1 <= m_val <= 12:
            return f"{yr}-{m_val:02d}-{d:02d}"
        return m.group(0)

    text = re.sub(r"\b(\d{1,2})[-/](\d{1,2})[-/](202\d)\b", repl_dd_mm_yyyy, text)

    return text


# ==============================================================================
# 5. Domain Spell-Correction with RapidFuzz
# ==============================================================================

@lru_cache(maxsize=1)
def get_exact_known_entities() -> Set[str]:
    """Retrieves all exact known entity identifiers, canonical names, and aliases.
    CRITICAL RULE: Any word/phrase matching an exact known entity MUST NEVER BE MODIFIED.
    """
    exact: Set[str] = set()

    # Load from config/aliases.yaml
    for p in [Path("config/aliases.yaml"), Path("../config/aliases.yaml")]:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                for category, mapping in data.items():
                    if isinstance(mapping, dict):
                        for alias_k, canonical_v in mapping.items():
                            exact.add(str(alias_k).strip().lower())
                            exact.add(str(canonical_v).strip().lower())
            except Exception as exc:
                logger.debug("Failed loading aliases for exact entities: %s", exc)
            break

    # Known canonical entities & companies
    default_known = [
        "technova", "technova systems", "coremech", "coremech dynamics",
        "quantfin", "quantfin analytics", "apex", "apex innovations",
        "cloudscale", "cloudscale networks", "innotech", "innotech labs",
        "infosys", "novadynamics", "ai dynamics",
        "sde", "de", "get", "swe",
        "cse", "ece", "mech", "it", "cs",
        "computer science", "mechanical", "electronics", "information technology",
        "dbms", "os", "dsa", "cn", "web tech", "oops",
    ]
    for k in default_known:
        exact.add(k.lower())

    # Try entity registry if available
    try:
        from app.core.entities import get_entity_registry, EntityType
        registry = get_entity_registry()
        for et in EntityType:
            for entity_id in registry.id_indices.get(et, {}):
                exact.add(str(entity_id).strip().lower())
            for c_name in registry.name_indices.get(et, {}):
                exact.add(str(c_name).strip().lower())
    except Exception:
        pass

    return exact


def domain_spell_correct(text: str) -> str:
    """Performs domain-vocabulary spell correction using RapidFuzz.
    CRITICAL RULE: Never corrects an exact known entity or valid domain term.
    """
    if not text:
        return ""

    exact_entities = get_exact_known_entities()
    abbrevs = load_domain_abbreviations()
    tokens = text.split()
    corrected_tokens: List[str] = []

    for token in tokens:
        # Separate punctuation
        m = re.match(r"^([^\w]*)([\w-]+)([^\w]*)$", token)
        if not m:
            corrected_tokens.append(token)
            continue

        prefix, word, suffix = m.group(1), m.group(2), m.group(3)
        lower_word = word.lower()

        # 1. Exact entity IDs (STU001, CS101, COMP001, etc.) -> NEVER TOUCH
        if re.match(r"^stu(?:_\d{4}_\d+|\d+)$", lower_word) or re.match(r"^[a-z]{2,4}\d{2,4}$", lower_word):
            corrected_tokens.append(token)
            continue

        # 2. Known abbreviation -> Expand via abbreviations dictionary
        if lower_word in abbrevs:
            # Protect common English pronouns "it" and "me" unless uppercase or in department context
            if lower_word in ("it", "me") and not (
                word.isupper()
                or any(k in text.lower() for k in ["dept", "department", "branch", "engineering", "b.tech", "btech"])
            ):
                corrected_tokens.append(token)
                continue

            replacement = abbrevs[lower_word]
            if word.isupper():
                replacement = replacement.upper()
            elif word.istitle():
                replacement = replacement.title()
            corrected_tokens.append(f"{prefix}{replacement}{suffix}")
            continue

        # 3. Exact known entity match -> NEVER TOUCH
        if lower_word in exact_entities:
            corrected_tokens.append(token)
            continue

        # 4. Explicit typo dictionary match
        if lower_word in EXPLICIT_TYPO_MAP:
            replacement = EXPLICIT_TYPO_MAP[lower_word]
            if word.isupper():
                replacement = replacement.upper()
            elif word.istitle():
                replacement = replacement.title()
            corrected_tokens.append(f"{prefix}{replacement}{suffix}")
            continue

        # 5. Valid domain word or short token (< 5 chars) or numbers -> keep unchanged
        if lower_word in VALID_WORDS or len(lower_word) < 5 or lower_word.isdigit():
            corrected_tokens.append(token)
            continue

        # 6. RapidFuzz spell-correction against canonical domain targets
        matches = process.extract(
            lower_word,
            CANONICAL_TARGETS,
            scorer=fuzz.ratio,
            limit=2,
        )
        if matches:
            best_candidate, best_score, _ = matches[0]
            second_score = matches[1][1] if len(matches) > 1 else 0.0

            # Must meet score threshold (>= 82) AND margin over 2nd best (>= 8)
            if best_score >= 82 and (best_score - second_score >= 8):
                replacement = best_candidate
                if word.isupper():
                    replacement = replacement.upper()
                elif word.istitle():
                    replacement = replacement.title()
                corrected_tokens.append(f"{prefix}{replacement}{suffix}")
                continue

        # Fallback: keep original token
        corrected_tokens.append(token)

    return " ".join(corrected_tokens)


# ==============================================================================
# 6. Local Non-English Input Detection
# ==============================================================================

# Common non-English Latin-script vocabulary (Hinglish, Spanish, French, German)
NON_ENGLISH_WORDS: Set[str] = {
    # Hindi / Hinglish
    "kya", "hai", "kaise", "kitna", "batao", "mujhe", "bataiye", "mera", "meri",
    "kab", "kaha", "kaun", "kyon", "nhi", "nahin", "chahiye", "karo", "btao",
    # Spanish
    "hola", "donde", "como", "estudiantes", "profesores", "cuando", "por", "favor",
    "gracias", "cuantos", "asistencia", "reglas",
    # French
    "bonjour", "comment", "pourquoi", "quelles", "merci",
    # German
    "bitte", "danke", "guten",
}

NON_LATIN_SCRIPT_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("Devanagari", re.compile(r"[\u0900-\u097f]")),
    ("Tamil", re.compile(r"[\u0b80-\u0bff]")),
    ("Telugu", re.compile(r"[\u0c00-\u0c7f]")),
    ("Kannada", re.compile(r"[\u0c80-\u0cff]")),
    ("Malayalam", re.compile(r"[\u0d00-\u0d7f]")),
    ("Bengali", re.compile(r"[\u0980-\u09ff]")),
    ("Arabic", re.compile(r"[\u0600-\u06ff]")),
    ("Cyrillic", re.compile(r"[\u0400-\u04ff]")),
    ("CJK", re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")),
]


def detect_non_english(text: str) -> Tuple[bool, str]:
    """Detects non-English input locally without external APIs.

    Returns:
        (is_non_english: bool, description: str)
    """
    if not text:
        return (False, "")

    # 1. Check non-Latin Unicode scripts
    for script_name, pat in NON_LATIN_SCRIPT_PATTERNS:
        if pat.search(text):
            return (True, f"Non-Latin script detected: {script_name}")

    # 2. Check accented Latin characters (¿, ¡, é, è, à, ç, ñ, etc.)
    if re.search(r"[¿¡áéíóúàèìòùâêîôûäëïöüñçß]", text, re.IGNORECASE):
        return (True, "Accented non-English characters detected")

    # 3. Check frequency of non-English Latin words (e.g. Hinglish or Spanish)
    words = re.findall(r"\b[a-zA-Z]+\b", text.lower())
    non_eng_count = sum(1 for w in words if w in NON_ENGLISH_WORDS)
    if non_eng_count >= 2:
        return (True, "Non-English vocabulary detected")

    return (False, "")


# ==============================================================================
# 7. Master Normalization Function
# ==============================================================================

def normalize_query_text(text: str, apply_spell_correction: bool = True) -> str:
    """Master normalization function executing the complete preprocessing pipeline:
    1. Unicode & whitespace normalization
    2. Thousand separator stripping
    3. Number words to digits ('eight point five' -> '8.5')
    4. Percent & ratio formatting ('75 percent' -> '75%')
    5. Calendar date normalization ('26th Oct 2026' -> '2026-10-26')
    6. Multi-word phrase synonym expansions
    7. RapidFuzz domain spell-correction with exact-entity protection
    """
    if not text:
        return ""

    # Step 1: Unicode and whitespace
    normalized = normalize_unicode_and_characters(text)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    # Step 2: Thousand separators
    normalized = normalize_thousand_separators(normalized)

    # Step 3: Number words to digits
    normalized = number_words_to_digits(normalized)

    # Step 4: Percents and ratios
    normalized = normalize_percents_and_ratios(normalized)

    # Step 5: Calendar dates
    normalized = normalize_dates(normalized)

    # Step 6: Multi-word phrase synonym expansions
    synonyms = load_glossary_synonyms()
    for pat, repl in synonyms.items():
        normalized = re.sub(pat, repl, normalized, flags=re.IGNORECASE)

    # Step 7: Domain abbreviations and spell-correction
    if apply_spell_correction:
        normalized = domain_spell_correct(normalized)

    # Step 8: Clean punctuation
    normalized = re.sub(r"\?+", "?", normalized)
    normalized = re.sub(r"!+", "!", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    if normalized != text:
        logger.debug("Query normalized: '%s' -> '%s'", text, normalized)

    return normalized
