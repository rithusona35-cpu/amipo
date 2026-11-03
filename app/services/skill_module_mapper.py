"""Skill to Module Mapping Service (STEP PLACEMENT-DATA).

Builds and resolves skill_module_map from the official module catalog (v_module_catalog):
1. Normalizes skill names in ONE place via app.core.skills (JS -> JavaScript).
2. Hierarchy of matching:
   - Phase 1: Exact matching against module skills_covered.
   - Phase 2: Synonym matching using config/skill_synonyms.yaml.
   - Phase 3: Local embedding similarity (all-MiniLM-L6-v2) with documented threshold.
3. Strict Catalog Invariant: NEVER map to a module that is not in the catalog.
   If similarity is below threshold, returns None (no false mappings).
"""

from dataclasses import dataclass
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from app.core.skills import (
    get_skill_synonyms,
    get_skill_taxonomy,
    normalize_skill_name,
)
from app.database.init_db import get_db_connection
from app.ingestion.embed_and_store import get_embedding_model

logger = logging.getLogger(__name__)

# Documented cosine similarity threshold for semantic embedding fallback.
# Matches scoring >= 0.55 are verified as semantically related to the module's
# curriculum; scores below 0.55 are strictly rejected to prevent out-of-domain false mappings.
DEFAULT_EMBEDDING_THRESHOLD = 0.55


@dataclass
class ModuleRecord:
    module_id: str
    module_code: str
    title: str
    description: str
    department: str
    credits: int
    skills_covered: List[str]
    duration_hours: int

    @property
    def embedding_text(self) -> str:
        skills_str = ", ".join(self.skills_covered)
        return f"{self.title}: {self.description}. Skills covered: {skills_str}."


@dataclass
class SkillMappingResult:
    skill: str
    normalized_skill: str
    module_code: Optional[str]
    module_title: Optional[str]
    match_type: str  # 'exact', 'synonym', 'embedding_similarity', 'unmapped'
    similarity_score: float
    is_in_catalog: bool


class SkillModuleMapper:
    """Resolves skills to official institutional modules with strict catalog confinement."""

    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        similarity_threshold: float = DEFAULT_EMBEDDING_THRESHOLD,
    ):
        self.db_path = db_path
        self.similarity_threshold = similarity_threshold
        self.modules: Dict[str, ModuleRecord] = {}  # module_code -> ModuleRecord
        self.catalog_module_codes: Set[str] = set()
        self._module_embeddings: Optional[np.ndarray] = None
        self._module_code_order: List[str] = []
        self._load_catalog()

    def _load_catalog(self) -> None:
        """Loads valid modules strictly from v_module_catalog."""
        conn = get_db_connection(self.db_path)
        try:
            cur = conn.execute(
                """
                SELECT module_id, module_code, title, description, department, credits, skills_covered, duration_hours
                FROM v_module_catalog;
                """
            )
            rows = cur.fetchall()
            for r in rows:
                raw_skills = str(r[6]).split(",") if r[6] else []
                clean_skills = [s.strip() for s in raw_skills if s.strip()]
                mod = ModuleRecord(
                    module_id=r[0],
                    module_code=r[1],
                    title=r[2],
                    description=r[3],
                    department=r[4],
                    credits=r[5],
                    skills_covered=clean_skills,
                    duration_hours=r[7],
                )
                self.modules[mod.module_code] = mod
                self.catalog_module_codes.add(mod.module_code)
        finally:
            conn.close()

        self._module_code_order = list(self.modules.keys())
        logger.info("Loaded %d catalog modules into SkillModuleMapper", len(self.modules))

    def _warm_module_embeddings(self) -> None:
        """Computes and caches module representations for offline local similarity search."""
        if self._module_embeddings is not None or not self._module_code_order:
            return

        embedder = get_embedding_model()
        texts = [self.modules[code].embedding_text for code in self._module_code_order]
        embs = embedder.encode(texts, normalize_embeddings=True)
        self._module_embeddings = np.array(embs)

    def match_skill(self, raw_skill: str) -> SkillMappingResult:
        """Maps a skill to the best catalog module.
        
        Strict constraint: Never returns a module outside v_module_catalog.
        If no exact, synonym, or embedding match meeting threshold is found, returns None for module_code.
        """
        normalized = normalize_skill_name(raw_skill)
        clean_raw = raw_skill.strip()
        lower_raw = clean_raw.lower()
        lower_norm = normalized.lower()

        # Step 1: Exact match against skills_covered or title
        for code in self._module_code_order:
            mod = self.modules[code]
            for s in mod.skills_covered:
                norm_mod_skill = normalize_skill_name(s).lower()
                if lower_raw == norm_mod_skill or lower_norm == norm_mod_skill or lower_raw == s.lower():
                    return SkillMappingResult(
                        skill=raw_skill,
                        normalized_skill=normalized,
                        module_code=mod.module_code,
                        module_title=mod.title,
                        match_type="exact",
                        similarity_score=1.0,
                        is_in_catalog=True,
                    )

        # Step 2: Synonym matching using config/skill_synonyms.yaml
        synonyms = get_skill_synonyms(normalized)
        synonyms.add(lower_norm)
        synonyms.add(lower_raw)

        for code in self._module_code_order:
            mod = self.modules[code]
            for s in mod.skills_covered:
                mod_syns = get_skill_synonyms(s)
                mod_syns.add(s.lower())
                mod_syns.add(normalize_skill_name(s).lower())
                if synonyms.intersection(mod_syns):
                    return SkillMappingResult(
                        skill=raw_skill,
                        normalized_skill=normalized,
                        module_code=mod.module_code,
                        module_title=mod.title,
                        match_type="synonym",
                        similarity_score=0.95,
                        is_in_catalog=True,
                    )

            # Check if synonym occurs in module title as word boundary
            for syn in synonyms:
                pattern = rf"\b{re.escape(syn)}\b"
                if re.search(pattern, mod.title, re.IGNORECASE):
                    return SkillMappingResult(
                        skill=raw_skill,
                        normalized_skill=normalized,
                        module_code=mod.module_code,
                        module_title=mod.title,
                        match_type="synonym",
                        similarity_score=0.90,
                        is_in_catalog=True,
                    )

        # Step 3: Local embedding similarity restricted to catalog modules
        self._warm_module_embeddings()
        if self._module_embeddings is not None and len(self._module_embeddings) > 0:
            embedder = get_embedding_model()
            skill_text = f"Skill: {normalized} ({raw_skill}). Proficiency in {normalized} concepts and tools."
            q_emb = embedder.encode([skill_text], normalize_embeddings=True)[0]
            scores = np.dot(self._module_embeddings, q_emb)

            best_idx = int(np.argmax(scores))
            best_score = float(scores[best_idx])
            best_code = self._module_code_order[best_idx]

            if best_score >= self.similarity_threshold:
                mod = self.modules[best_code]
                # Enforce catalog restriction
                assert best_code in self.catalog_module_codes, "Invariant violation: mapped to non-catalog module"
                return SkillMappingResult(
                    skill=raw_skill,
                    normalized_skill=normalized,
                    module_code=best_code,
                    module_title=mod.title,
                    match_type="embedding_similarity",
                    similarity_score=round(best_score, 4),
                    is_in_catalog=True,
                )

        # If below threshold or unmapped, strictly return unmapped
        return SkillMappingResult(
            skill=raw_skill,
            normalized_skill=normalized,
            module_code=None,
            module_title=None,
            match_type="unmapped",
            similarity_score=0.0,
            is_in_catalog=False,
        )

    def build_skill_module_map(self, candidate_skills: Optional[List[str]] = None) -> Dict[str, str]:
        """Builds a complete mapping dictionary from skills to catalog module codes.
        
        Guarantees:
        - Only maps to modules present in the catalog.
        - Skips skills that cannot be mapped above threshold.
        """
        if candidate_skills is None:
            # Aggregate skills from taxonomy and catalog
            skills_set = set(get_skill_taxonomy().canonical_map.values())
            for mod in self.modules.values():
                for s in mod.skills_covered:
                    skills_set.add(normalize_skill_name(s))
            candidate_skills = sorted(list(skills_set))

        mapping: Dict[str, str] = {}
        for s in candidate_skills:
            res = self.match_skill(s)
            if res.module_code:
                # Invariant check: never map to a module not in catalog
                if res.module_code in self.catalog_module_codes:
                    mapping[res.normalized_skill] = res.module_code

        return mapping

    def resolve_skills_to_modules(self, skills: List[str]) -> List[str]:
        """Resolves a list of skills to formatted catalog module recommendation strings.
        
        Example: ['Docker', 'AWS'] -> ['CS-MOD-01 (Container Fundamentals and Docker)', 'IT-MOD-02 (Cloud Infrastructure on AWS and Terraform)']
        """
        seen_codes: Set[str] = set()
        recommendations: List[str] = []

        for s in skills:
            res = self.match_skill(s)
            if res.module_code and res.module_code not in seen_codes:
                seen_codes.add(res.module_code)
                mod = self.modules.get(res.module_code)
                title = mod.title if mod else res.module_code
                recommendations.append(f"{res.module_code} ({title})")

        return recommendations


# Singleton instance
_GLOBAL_MAPPER: Optional[SkillModuleMapper] = None


def get_skill_module_mapper(reload: bool = False) -> SkillModuleMapper:
    """Returns singleton SkillModuleMapper."""
    global _GLOBAL_MAPPER
    if _GLOBAL_MAPPER is None or reload:
        _GLOBAL_MAPPER = SkillModuleMapper()
    return _GLOBAL_MAPPER


def build_skill_module_map(candidate_skills: Optional[List[str]] = None) -> Dict[str, str]:
    """Helper function to build skill module map."""
    return get_skill_module_mapper().build_skill_module_map(candidate_skills)
