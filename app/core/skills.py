"""Centralized Skill Normalization and Taxonomy Service (STEP PLACEMENT-DATA).

Single source of truth for normalizing skill names across the system:
1. Normalizes colloquial abbreviations, aliases, and typos (e.g., 'JS' -> 'JavaScript',
   'k8s' -> 'Kubernetes', 'postgres' -> 'PostgreSQL', 'py' -> 'Python').
2. Classifies skills into canonical skill_type categories:
   'language', 'framework', 'tool', 'soft'.
3. Loads synonyms dynamically from config/skill_synonyms.yaml with resilient in-memory fallback.
"""

from functools import lru_cache
import logging
from pathlib import Path
import re
from typing import Dict, List, Optional, Set, Tuple
import yaml

logger = logging.getLogger(__name__)

# Fallback synonym mapping if YAML file is unavailable
_FALLBACK_SYNONYMS: Dict[str, Dict[str, object]] = {
    "JavaScript": {"type": "language", "synonyms": ["javascript", "js", "ecmascript", "es6"]},
    "TypeScript": {"type": "language", "synonyms": ["typescript", "ts"]},
    "Python": {"type": "language", "synonyms": ["python", "py", "python3"]},
    "Java": {"type": "language", "synonyms": ["java", "core java"]},
    "C++": {"type": "language", "synonyms": ["c++", "cpp", "cplusplus"]},
    "C#": {"type": "language", "synonyms": ["c#", "csharp"]},
    "Go": {"type": "language", "synonyms": ["go", "golang"]},
    "Rust": {"type": "language", "synonyms": ["rust", "rustlang"]},
    "SQL": {"type": "language", "synonyms": ["sql", "ansi sql"]},
    "HTML/CSS": {"type": "language", "synonyms": ["html", "css", "html5", "css3"]},
    "React": {"type": "framework", "synonyms": ["react", "reactjs", "react.js"]},
    "Node.js": {"type": "framework", "synonyms": ["node", "nodejs", "node.js"]},
    "Spring Boot": {"type": "framework", "synonyms": ["spring", "spring boot", "springboot"]},
    "PyTorch": {"type": "framework", "synonyms": ["pytorch", "torch"]},
    "TensorFlow": {"type": "framework", "synonyms": ["tensorflow", "tf", "keras"]},
    "FastAPI": {"type": "framework", "synonyms": ["fastapi"]},
    "Django": {"type": "framework", "synonyms": ["django"]},
    "Docker": {"type": "tool", "synonyms": ["docker", "container", "containers", "containerization"]},
    "Kubernetes": {"type": "tool", "synonyms": ["kubernetes", "k8s", "kube", "k8"]},
    "PostgreSQL": {"type": "tool", "synonyms": ["postgresql", "postgres", "psql"]},
    "Git": {"type": "tool", "synonyms": ["git", "github", "gitlab"]},
    "AWS": {"type": "tool", "synonyms": ["aws", "amazon web services"]},
    "Machine Learning": {"type": "tool", "synonyms": ["machine learning", "ml", "data science"]},
    "Deep Learning": {"type": "tool", "synonyms": ["deep learning", "dl", "neural networks"]},
    "Artificial Intelligence": {"type": "tool", "synonyms": ["artificial intelligence", "ai"]},
    "Communication": {"type": "soft", "synonyms": ["communication", "verbal communication", "comm", "soft skills"]},
    "Presentation": {"type": "soft", "synonyms": ["presentation", "presentation skills", "public speaking"]},
    "Leadership": {"type": "soft", "synonyms": ["leadership", "team leadership"]},
    "Teamwork": {"type": "soft", "synonyms": ["teamwork", "collaboration"]},
    "Problem Solving": {"type": "soft", "synonyms": ["problem solving", "analytical thinking"]},
}


class SkillTaxonomy:
    """Manages skill taxonomy, alias resolution, and category classifications."""

    def __init__(self, config_path: Optional[Path | str] = None):
        self.config_path = self._resolve_config_path(config_path)
        self.canonical_map: Dict[str, str] = {}  # alias_lower -> canonical_name
        self.skill_types: Dict[str, str] = {}    # canonical_name -> 'language'|'framework'|'tool'|'soft'
        self.synonyms_by_canonical: Dict[str, Set[str]] = {}
        self._load_config()

    def _resolve_config_path(self, config_path: Optional[Path | str]) -> Path:
        if config_path:
            return Path(config_path)
        candidates = [
            Path("config/skill_synonyms.yaml"),
            Path(__file__).resolve().parent.parent.parent / "config" / "skill_synonyms.yaml",
        ]
        for c in candidates:
            if c.exists():
                return c
        return Path("config/skill_synonyms.yaml")

    def _load_config(self) -> None:
        """Loads canonical skills and synonym dictionaries."""
        raw_data = None
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    raw_data = yaml.safe_load(f)
            except Exception as exc:
                logger.warning("Failed loading skill_synonyms.yaml from %s: %s; using fallback", self.config_path, exc)

        data = raw_data.get("canonical_skills", {}) if (raw_data and isinstance(raw_data, dict)) else _FALLBACK_SYNONYMS

        for canonical_name, meta in data.items():
            stype = meta.get("type", "tool") if isinstance(meta, dict) else "tool"
            self.skill_types[canonical_name] = stype
            synonyms = meta.get("synonyms", []) if isinstance(meta, dict) else []

            # Register canonical name itself
            clean_canon = canonical_name.strip()
            self.canonical_map[clean_canon.lower()] = clean_canon
            self.synonyms_by_canonical[clean_canon] = {clean_canon.lower()}

            for syn in synonyms:
                clean_syn = str(syn).strip().lower()
                if clean_syn:
                    self.canonical_map[clean_syn] = clean_canon
                    self.synonyms_by_canonical[clean_canon].add(clean_syn)

    def normalize(self, raw_skill: str) -> str:
        """Normalizes any skill variant or abbreviation to its canonical institutional form.
        
        Examples:
            'js' -> 'JavaScript'
            'JS' -> 'JavaScript'
            'k8s' -> 'Kubernetes'
            'Postgres' -> 'PostgreSQL'
            'ML' -> 'Machine Learning'
        """
        if not raw_skill or not isinstance(raw_skill, str):
            return ""

        clean = raw_skill.strip()
        # Direct lookup (case-insensitive)
        lower_clean = clean.lower()
        if lower_clean in self.canonical_map:
            return self.canonical_map[lower_clean]

        # Normalized punctuation strip (e.g., 'react.js' -> 'reactjs' -> 'React')
        compact = re.sub(r"[\s\.\-_]+", "", lower_clean)
        if compact in self.canonical_map:
            return self.canonical_map[compact]

        # Return stripped title-cased fallback if unknown
        return clean

    def get_skill_type(self, raw_skill: str) -> str:
        """Returns the skill category: 'language', 'framework', 'tool', or 'soft'."""
        canonical = self.normalize(raw_skill)
        return self.skill_types.get(canonical, "tool")

    def get_synonyms(self, raw_skill: str) -> Set[str]:
        """Returns all recognized synonyms (in lowercase) for the given skill."""
        canonical = self.normalize(raw_skill)
        return self.synonyms_by_canonical.get(canonical, {canonical.lower()})


# Singleton instance
_GLOBAL_TAXONOMY: Optional[SkillTaxonomy] = None


def get_skill_taxonomy(reload: bool = False) -> SkillTaxonomy:
    """Returns the singleton SkillTaxonomy instance."""
    global _GLOBAL_TAXONOMY
    if _GLOBAL_TAXONOMY is None or reload:
        _GLOBAL_TAXONOMY = SkillTaxonomy()
    return _GLOBAL_TAXONOMY


def normalize_skill_name(raw_skill: str) -> str:
    """Normalizes skill name in ONE place across the entire system."""
    return get_skill_taxonomy().normalize(raw_skill)


def get_skill_type(raw_skill: str) -> str:
    """Returns canonical skill_type ('language', 'framework', 'tool', 'soft')."""
    return get_skill_taxonomy().get_skill_type(raw_skill)


def get_skill_synonyms(raw_skill: str) -> Set[str]:
    """Returns synonym set for the given skill."""
    return get_skill_taxonomy().get_synonyms(raw_skill)
