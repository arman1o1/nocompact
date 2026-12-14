"""Append-only lossless JSONL trajectory ledger with prefix-cached context branching."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .models import SessionLedger, TrajectoryStep

DEFAULT_STORE_DIR = ".nocompact/sessions"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_session_id(seed: str) -> str:
    return "nc-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def create_session(
    system_prompt: str,
    *,
    workspace: str = ".",
    model: str = "subq-savant-1.4",
    session_id: str | None = None,
    cache_key: str | None = None,
) -> SessionLedger:
    """Create a fresh zero-compaction session ledger."""
    sid = session_id or make_session_id(f"{workspace}:{model}:{_utc_now()}:{len(system_prompt)}")
    ckey = cache_key or f"nocompact-{sid}"
    ledger = SessionLedger(
        session_id=sid,
        cache_key=ckey,
        model=model,
        workspace=str(Path(workspace).resolve()),
        compactions_performed=0,
        steps=[],
    )
    append_step(ledger, role="system", content=system_prompt)
    return ledger


def append_step(
    ledger: SessionLedger,
    *,
    role: str,
    content: str,
    tool_calls: list[dict] | None = None,
    tool_call_id: str | None = None,
    tool_name: str | None = None,
    reasoning: str = "",
    usage=None,
) -> TrajectoryStep:
    """Append a step verbatim to the trajectory ledger (never mutating or compacting earlier steps)."""
    step = TrajectoryStep(
        step_index=len(ledger.steps),
        role=role,
        content=content,
        tool_calls=list(tool_calls or []),
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        reasoning=reasoning,
        usage=usage,
        timestamp=_utc_now(),
    )
    ledger.steps.append(step)
    return step


def fork_session(
    parent: SessionLedger,
    *,
    at_step: int,
    inject_user_prompt: str | None = None,
    new_session_id: str | None = None,
) -> SessionLedger:
    """Fork a lossless trajectory at `at_step` (inclusive), preserving the parent's `cache_key`.

    Because steps 0..at_step are byte-identical and `x-session-id` (cache_key) is inherited,
    SubQ Savant serves the entire shared trajectory prefix from cache at $0.01 / 1M tokens.
    """
    if at_step < 0 or at_step >= len(parent.steps):
        raise ValueError(f"at_step must be between 0 and {len(parent.steps) - 1}, got {at_step}")

    sid = new_session_id or make_session_id(f"fork:{parent.session_id}:{at_step}:{_utc_now()}")
    cloned_steps = [
        TrajectoryStep.from_dict(s.to_dict()) for s in parent.steps[: at_step + 1]
    ]
    branch = SessionLedger(
        session_id=sid,
        cache_key=parent.cache_key,  # Critical: reuse parent's Savant prefix cache!
        parent_session_id=parent.session_id,
        forked_from_step=at_step,
        model=parent.model,
        workspace=parent.workspace,
        compactions_performed=0,
        steps=cloned_steps,
    )
    if inject_user_prompt:
        append_step(branch, role="user", content=inject_user_prompt)
    return branch


def save_session(ledger: SessionLedger, store_dir: str | Path = DEFAULT_STORE_DIR) -> Path:
    """Persist session metadata + lossless steps to a JSONL file."""
    root = Path(store_dir)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{ledger.session_id}.jsonl"
    meta = {
        "_type": "session_meta",
        "session_id": ledger.session_id,
        "cache_key": ledger.cache_key,
        "parent_session_id": ledger.parent_session_id,
        "forked_from_step": ledger.forked_from_step,
        "model": ledger.model,
        "workspace": ledger.workspace,
        "compactions_performed": ledger.compactions_performed,
    }
    lines = [json.dumps(meta, ensure_ascii=False)]
    for step in ledger.steps:
        lines.append(json.dumps({"_type": "step", **step.to_dict()}, ensure_ascii=False))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def load_session(path_or_id: str | Path, store_dir: str | Path = DEFAULT_STORE_DIR) -> SessionLedger:
    """Load a persisted lossless session ledger by file path or session ID."""
    candidate = Path(path_or_id)
    if not candidate.exists():
        candidate = Path(store_dir) / f"{path_or_id}.jsonl"
    if not candidate.exists():
        raise FileNotFoundError(f"Session ledger not found: {path_or_id}")

    meta: dict = {}
    steps: list[TrajectoryStep] = []
    for line in candidate.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get("_type") == "session_meta":
            meta = obj
        elif obj.get("_type") == "step":
            steps.append(TrajectoryStep.from_dict(obj))

    return SessionLedger(
        session_id=str(meta.get("session_id", candidate.stem)),
        cache_key=str(meta.get("cache_key", f"nocompact-{candidate.stem}")),
        parent_session_id=meta.get("parent_session_id"),
        forked_from_step=meta.get("forked_from_step"),
        model=str(meta.get("model", "subq-savant-1.4")),
        workspace=str(meta.get("workspace", ".")),
        compactions_performed=int(meta.get("compactions_performed", 0)),
        steps=steps,
    )
