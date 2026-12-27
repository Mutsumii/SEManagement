"""Deterministic routing between ordinary research and recommendation."""

from __future__ import annotations

import re


RECOMMENDATION = "recommendation"
ENTITY_EXPLANATION = "entity_explanation"
ENTITY_COMPARISON = "entity_comparison"
GENERAL_RESEARCH = "general_research"

_EXPLANATION_MARKERS = (
    "为什么选择",
    "为什么选",
    "为什么推荐",
    "为何选择",
    "为何选",
    "为何推荐",
    "解释一下",
    "介绍一下",
    "什么优势",
    "有什么优势",
    "什么劣势",
    "有什么劣势",
    "适用场景",
    "适合什么",
    "优缺点",
)
_RECOMMENDATION_MARKERS = (
    "推荐",
    "帮我选",
    "帮我挑",
    "选一套",
    "选一个方案",
    "候选方案",
    "选型",
    "哪个更适合",
    "哪款更适合",
)
_COMPARISON_MARKERS = ("比较", "对比", "差异", "区别", "不同")
_CONSTRAINT_RE = re.compile(
    r"(?:显存|内存|功耗|预算|价格).{0,12}"
    r"(?:至少|不低于|不超过|不高于|控制在|低于|高于|优先|以内)",
    re.IGNORECASE,
)


def classify_research_intent(query: str) -> str:
    """Classify user intent without relying on an LLM."""

    text = " ".join(query.casefold().split())
    if any(marker in text for marker in _EXPLANATION_MARKERS):
        return ENTITY_EXPLANATION
    if any(marker in text for marker in _RECOMMENDATION_MARKERS) or _CONSTRAINT_RE.search(
        text
    ):
        return RECOMMENDATION
    if any(marker in text for marker in _COMPARISON_MARKERS):
        return ENTITY_COMPARISON
    return GENERAL_RESEARCH


def is_recommendation_intent(query: str) -> bool:
    return classify_research_intent(query) == RECOMMENDATION
