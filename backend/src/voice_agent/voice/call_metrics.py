import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from livekit.agents.metrics import ModelUsage

from .cost import PRICES_AS_OF

TURN_KEYS = (
    "transcription_delay",
    "end_of_turn_delay",
    "on_user_turn_completed_delay",
    "llm_node_ttft",
    "llm_node_tps",
    "llm_node_ttfs",
    "tts_node_ttfb",
    "playback_latency",
    "e2e_latency",
)

SUMMARY_KEYS = ("e2e_latency", "end_of_turn_delay", "llm_node_ttft", "tts_node_ttfb")


def turn_metrics(role: str, metrics: Mapping[str, Any]) -> dict[str, Any] | None:
    numbers: dict[str, float] = {}
    for key in TURN_KEYS:
        value = metrics.get(key)
        if isinstance(value, (int, float)) and math.isfinite(value):
            numbers[key] = round(value, 3)
    if not numbers:
        return None
    return {"role": role, **numbers}


def summarize(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "median": None, "max": None}
    return {
        "n": len(values),
        "median": round(statistics.median(values), 3),
        "max": max(values),
    }


def latency_summary(turns: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        key: summarize([turn[key] for turn in turns if key in turn]) for key in SUMMARY_KEYS
    }


def build_metrics(
    turns: Sequence[Mapping[str, Any]],
    model_usage: Sequence[ModelUsage],
) -> dict[str, Any]:
    return {
        "prices_as_of": PRICES_AS_OF.isoformat(),
        "usage": [usage.model_dump(mode="json") for usage in model_usage],
        "latency": latency_summary(turns),
        "turns": [dict(turn) for turn in turns],
    }
