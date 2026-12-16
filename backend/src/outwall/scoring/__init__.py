"""Pluggable LLM Flare scoring registry and deterministic hard-rule engine."""

from outwall.scoring.base import (
    BaseFlareScorer,
    ScorerConfigError,
    ScorerError,
    ScorerTransientError,
    ScorerValidationError,
    ScoringDossierInput,
    ScoringJobInput,
)
from outwall.scoring.hard_rules import HardRuleResult, apply_hard_rules
from outwall.scoring.providers import (
    SCORER_REGISTRY,
    AnthropicScorer,
    GeminiScorer,
    ManualBatchScorer,
    OllamaScorer,
    OpenAIScorer,
    get_scorer,
    supported_scorer_providers,
)

__all__ = [
    "AnthropicScorer",
    "BaseFlareScorer",
    "GeminiScorer",
    "HardRuleResult",
    "ManualBatchScorer",
    "OllamaScorer",
    "OpenAIScorer",
    "SCORER_REGISTRY",
    "ScorerConfigError",
    "ScorerError",
    "ScorerTransientError",
    "ScorerValidationError",
    "ScoringDossierInput",
    "ScoringJobInput",
    "apply_hard_rules",
    "get_scorer",
    "supported_scorer_providers",
]
