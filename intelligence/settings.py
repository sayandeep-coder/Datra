"""Application (Datra) AI configuration. Separate from .claude/settings.json (coding agent).

Budgets are per request. The model is pinned to an allowlist so a config edit
cannot silently switch to a more expensive model.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "ai_engine.json"
ALLOWED_MODELS = frozenset({"claude-haiku-5-5"})
ALLOWED_EFFORT = frozenset({"low", "medium", "high"})


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelConfig:
    provider: str = "anthropic"
    model: str = "claude-haiku-5-5"
    effort: str = "medium"
    enabled: bool = False
    api_key_env_var: str = "ANTHROPIC_API_KEY"

    def validate(self) -> "ModelConfig":
        if self.provider != "anthropic":
            raise ConfigError("Only the anthropic provider is supported")
        if self.model not in ALLOWED_MODELS:
            raise ConfigError(f"Model '{self.model}' is not allowlisted; refusing to substitute models silently")
        if self.effort not in ALLOWED_EFFORT:
            raise ConfigError(f"Unsupported effort '{self.effort}'")
        return self


@dataclass(frozen=True)
class Budget:
    """Per-request limits. Initial values follow the Phase 2 brief."""
    max_llm_calls: int = 6
    max_repairs: int = 1
    max_graph_steps: int = 25
    max_output_tokens: int = 3500
    query_timeout_ms: int = 10_000
    max_rows: int = 200
    max_plan_cost: float = 250_000.0  # planner total-cost ceiling (EXPLAIN), not a time estimate
    retrieval_top_k: int = 6
    max_context_chars: int = 6_000
    max_question_chars: int = 600
    max_sql_chars: int = 4_000


def load_model_config(path: Path = CONFIG_PATH) -> ModelConfig:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cfg = ModelConfig(
        provider=data.get("provider", "anthropic"),
        model=data.get("model", "claude-haiku-5-5"),
        effort=data.get("effort", "medium"),
        enabled=bool(data.get("enabled", False)),
        api_key_env_var=data.get("api_key_env_var", "ANTHROPIC_API_KEY"),
    )
    return cfg.validate()
