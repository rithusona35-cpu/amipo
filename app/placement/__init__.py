"""Placement Engine Package (STEP PLACEMENT-ENGINE).

Provides core placement matching, suitability scoring, skill gap analysis,
and curriculum learning path recommendations.
"""

from app.placement.matcher import check_eligibility, EligibilityReport, CriterionEvaluation
from app.placement.scoring import rank_candidates, CandidateRankingReport, CandidateSuitability
from app.placement.recommendations import (
    skill_gap,
    recommend_learning,
    SkillGapReport,
    SkillGapItem,
    LearningRecommendationReport,
    LearningModuleRecommendation,
)

__all__ = [
    "check_eligibility",
    "EligibilityReport",
    "CriterionEvaluation",
    "rank_candidates",
    "CandidateRankingReport",
    "CandidateSuitability",
    "skill_gap",
    "SkillGapReport",
    "SkillGapItem",
    "recommend_learning",
    "LearningRecommendationReport",
    "LearningModuleRecommendation",
]
