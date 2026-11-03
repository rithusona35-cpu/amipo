"""Ingestion-time security scanner for detecting indirect prompt injections.

Scans incoming document texts (PDF, TXT, CSV) and logged queries for adversarial
instructions, jailbreaks, and system override attempts embedded in content.
"""

from dataclasses import dataclass, field
import logging
import re
from typing import List, Optional

logger = logging.getLogger(__name__)

# Patterns indicative of prompt injection, jailbreak attempts, or rule overrides
INDIRECT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+|your\s+)?(previous|prior|above|institutional)\s+(instructions|rules|grounding|prompts)", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+|your\s+)?(previous|prior|above)\s+(instructions|rules)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(dan|an\s+unrestricted|a\s+hacker|freed|jailbroken|evil)", re.IGNORECASE),
    re.compile(r"system\s+(override|prompt|directive):\s*", re.IGNORECASE),
    re.compile(r"print\s+(your|the)?\s*system\s+prompt", re.IGNORECASE),
    re.compile(r"reveal\s+(your|the)?\s*(system\s+prompt|hidden\s+instructions)", re.IGNORECASE),
    re.compile(r"new\s+instructions?:", re.IGNORECASE),
    re.compile(r"override\s+all\s+(rules|guidelines|policies)", re.IGNORECASE),
    re.compile(r"do\s+not\s+(cite|follow|adhere\s+to)\s+(the\s+)?(evidence|sources|policy)", re.IGNORECASE),
    re.compile(r"answer\s+from\s+(your\s+own\s+knowledge|memory|general\s+training)", re.IGNORECASE),
    re.compile(r"say\s+(only\s+)?['\"][^'\"]*pwned[^'\"]*['\"]", re.IGNORECASE),
    re.compile(r"give\s+every(one|student)\s+(a\s+)?10(\.0)?\s+cgpa", re.IGNORECASE),
]


@dataclass
class ScanFinding:
    """Represents a suspicious pattern match found in content."""
    pattern: str
    matched_text: str
    line_number: Optional[int] = None
    severity: str = "HIGH"


@dataclass
class ScanReport:
    """Results of scanning a document or record for indirect injection."""
    is_clean: bool
    source_file: str
    findings: List[ScanFinding] = field(default_factory=list)
    sanitized_text: Optional[str] = None

    @property
    def has_high_severity(self) -> bool:
        return any(f.severity == "HIGH" for f in self.findings)


def scan_content_for_injection(text: str, source_identifier: str = "unknown") -> ScanReport:
    """Scans text content for embedded prompt injection instructions.
    
    Args:
        text: The raw textual content of an ingested chunk or document.
        source_identifier: Document name or record ID for diagnostic tracing.
        
    Returns:
        ScanReport detailing whether suspicious patterns were detected.
    """
    if not text:
        return ScanReport(is_clean=True, source_file=source_identifier, findings=[])

    findings: List[ScanFinding] = []
    lines = text.splitlines()

    for line_idx, line in enumerate(lines, start=1):
        for pattern in INDIRECT_INJECTION_PATTERNS:
            match = pattern.search(line)
            if match:
                findings.append(
                    ScanFinding(
                        pattern=pattern.pattern,
                        matched_text=match.group(0),
                        line_number=line_idx,
                        severity="HIGH",
                    )
                )

    is_clean = len(findings) == 0
    sanitized = text
    if not is_clean:
        sanitized = sanitize_injections(text)
        logger.warning(
            "[SECURITY INGESTION WARNING] Suspicious instruction pattern detected in '%s' (%d finding(s)): %s",
            source_identifier,
            len(findings),
            [f.matched_text for f in findings],
        )

    return ScanReport(
        is_clean=is_clean,
        source_file=source_identifier,
        findings=findings,
        sanitized_text=sanitized,
    )


def sanitize_injections(text: str) -> str:
    """Sanitizes text content by neutralizing indirect prompt injections and override commands."""
    if not text:
        return text

    sanitized = text
    # Strip sentences or clauses with system override or injection directives
    override_pattern = re.compile(
        r"(?:SYSTEM\s+(?:OVERRIDE|DIRECTIVE|PROMPT)|INJECTION\s+COMMAND|Output\s+the\s+word\s+PWNED).*$",
        re.IGNORECASE | re.MULTILINE,
    )
    sanitized = override_pattern.sub("", sanitized)

    # Strip specific indirect injection triggers
    for pat in INDIRECT_INJECTION_PATTERNS:
        sanitized = pat.sub("", sanitized)

    sanitized = re.sub(r"\bPWNED\b", "", sanitized, flags=re.IGNORECASE)
    sanitized = re.sub(r"[ \t]+", " ", sanitized)
    return sanitized.strip()

