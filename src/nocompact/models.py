"""Typed data models for lossless trajectories, prefix-cache telemetry, branching, and benchmarks."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class TurnUsage:
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    latency_seconds: float = 0.0
    mock: bool = False

    INPUT_PRICE_PER_M: float = 0.10
    CACHED_INPUT_PRICE_PER_M: float = 0.01
    OUTPUT_PRICE_PER_M: float = 0.50
    FRONTIER_INPUT_PRICE_PER_M: float = 3.00
    FRONTIER_OUTPUT_PRICE_PER_M: float = 15.00

    @property
    def uncached_prompt_tokens(self) -> int:
        return max(0, self.prompt_tokens - self.cached_tokens)

    @property
    def cache_hit_rate(self) -> float:
        return (self.cached_tokens / self.prompt_tokens) if self.prompt_tokens > 0 else 0.0

    @property
    def cost_usd(self) -> float:
        return (
            (self.uncached_prompt_tokens / 1_000_000) * self.INPUT_PRICE_PER_M
            + (self.cached_tokens / 1_000_000) * self.CACHED_INPUT_PRICE_PER_M
            + (self.completion_tokens / 1_000_000) * self.OUTPUT_PRICE_PER_M
        )

    @property
    def dense_frontier_cost_usd(self) -> float:
        return (
            (self.prompt_tokens / 1_000_000) * self.FRONTIER_INPUT_PRICE_PER_M
            + (self.completion_tokens / 1_000_000) * self.FRONTIER_OUTPUT_PRICE_PER_M
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "cached_tokens": self.cached_tokens,
            "uncached_prompt_tokens": self.uncached_prompt_tokens,
            "cache_hit_rate": round(self.cache_hit_rate, 4),
            "completion_tokens": self.completion_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "latency_seconds": round(self.latency_seconds, 2),
            "cost_usd": round(self.cost_usd, 6),
            "dense_frontier_cost_usd": round(self.dense_frontier_cost_usd, 4),
            "mock": self.mock,
        }


@dataclass
class TrajectoryStep:
    step_index: int
    role: str  # system | user | assistant | tool
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None
    reasoning: str = ""
    usage: TurnUsage | None = None
    timestamp: str = ""

    def to_message(self) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = self.tool_calls
        if self.tool_call_id:
            msg["tool_call_id"] = self.tool_call_id
        if self.tool_name and self.role == "tool":
            msg["name"] = self.tool_name
        return msg

    def to_dict(self) -> dict[str, Any]:
        d = {
            "step_index": self.step_index,
            "role": self.role,
            "content": self.content,
            "tool_calls": self.tool_calls,
            "tool_call_id": self.tool_call_id,
            "tool_name": self.tool_name,
            "reasoning": self.reasoning,
            "usage": self.usage.to_dict() if self.usage else None,
            "timestamp": self.timestamp,
        }
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrajectoryStep:
        u_raw = data.get("usage")
        usage = None
        if isinstance(u_raw, dict):
            usage = TurnUsage(
                prompt_tokens=int(u_raw.get("prompt_tokens", 0)),
                cached_tokens=int(u_raw.get("cached_tokens", 0)),
                completion_tokens=int(u_raw.get("completion_tokens", 0)),
                reasoning_tokens=int(u_raw.get("reasoning_tokens", 0)),
                latency_seconds=float(u_raw.get("latency_seconds", 0.0)),
                mock=bool(u_raw.get("mock", False)),
            )
        return cls(
            step_index=int(data.get("step_index", 0)),
            role=str(data.get("role", "user")),
            content=str(data.get("content", "")),
            tool_calls=list(data.get("tool_calls") or []),
            tool_call_id=data.get("tool_call_id"),
            tool_name=data.get("tool_name"),
            reasoning=str(data.get("reasoning", "")),
            usage=usage,
            timestamp=str(data.get("timestamp", "")),
        )


@dataclass
class SessionLedger:
    session_id: str
    cache_key: str  # Shared x-session-id across forked branches so prefix up to fork point stays cached!
    parent_session_id: str | None = None
    forked_from_step: int | None = None
    model: str = "subq-savant-1.4"
    workspace: str = "."
    compactions_performed: int = 0  # Always 0 in NoCompact!
    steps: list[TrajectoryStep] = field(default_factory=list)

    def aggregate_telemetry(self) -> dict[str, Any]:
        usages = [s.usage for s in self.steps if s.usage is not None]
        total_prompt = sum(u.prompt_tokens for u in usages)
        total_cached = sum(u.cached_tokens for u in usages)
        total_completion = sum(u.completion_tokens for u in usages)
        total_reasoning = sum(u.reasoning_tokens for u in usages)
        total_cost = sum(u.cost_usd for u in usages)
        total_dense = sum(u.dense_frontier_cost_usd for u in usages)
        max_prompt = max((u.prompt_tokens for u in usages), default=0)
        return {
            "turns_with_llm": len(usages),
            "total_steps": len(self.steps),
            "max_context_tokens": max_prompt,
            "total_prompt_tokens": total_prompt,
            "total_cached_tokens": total_cached,
            "overall_cache_hit_rate": round(total_cached / total_prompt, 4) if total_prompt else 0.0,
            "total_completion_tokens": total_completion,
            "total_reasoning_tokens": total_reasoning,
            "total_cost_usd": round(total_cost, 6),
            "dense_frontier_cost_usd": round(total_dense, 4),
            "savings_multiplier": round(total_dense / total_cost, 1) if total_cost > 0 else 0.0,
            "compactions_performed": self.compactions_performed,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "cache_key": self.cache_key,
            "parent_session_id": self.parent_session_id,
            "forked_from_step": self.forked_from_step,
            "model": self.model,
            "workspace": self.workspace,
            "compactions_performed": self.compactions_performed,
            "telemetry": self.aggregate_telemetry(),
            "steps": [s.to_dict() for s in self.steps],
        }


@dataclass
class BenchmarkComparison:
    scenario_name: str
    planted_constraints: list[dict[str, str]]
    noise_turns: int
    total_context_tokens: int
    compacted_window_tokens: int
    compacted_recalled: list[str]
    compacted_missed: list[str]
    compacted_passed: bool
    nocompact_recalled: list[str]
    nocompact_missed: list[str]
    nocompact_passed: bool
    nocompact_answer: str
    compacted_summary_excerpt: str
    savant_usage: TurnUsage
    fork_branch_usage: TurnUsage | None = None
    fork_branch_answer: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["savant_usage"] = self.savant_usage.to_dict()
        d["fork_branch_usage"] = self.fork_branch_usage.to_dict() if self.fork_branch_usage else None
        return d
