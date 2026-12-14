"""Empirical Compaction-Amnesia vs. Lossless 4M-Token SubQ Savant Benchmark.

Constructs a realistic long-horizon debugging trajectory with 5 exact early-turn constraints
followed by configurable noise turns (hundreds of thousands to 1.5M+ tokens of build/test/trace logs).
Compares:
  (A) Standard Compacted Agent (lossy summary + recent sliding window): loses verbatim early constraints.
  (B) NoCompact on SubQ Savant 1.4: retains 100% verbatim history + forks the trajectory with prefix caching!
"""

from __future__ import annotations

import json
from pathlib import Path

from .client import SubQSavantAgentClient
from .ledger import append_step, create_session, fork_session, save_session
from .models import BenchmarkComparison, SessionLedger

PLANTED_CONSTRAINTS = [
    {
        "id": "C1",
        "token": "ERR_KV_EVICT_4917",
        "detail": "Exact fatal error code emitted by worker-07 when prefix pinning raced with GC.",
    },
    {
        "id": "C2",
        "token": "--no-evict-pinned-blocks",
        "detail": "Mandatory CLI flag required on every vLLM worker restart to prevent silent KV eviction.",
    },
    {
        "id": "C3",
        "token": "ShardLeaseLock_v3",
        "detail": "Exact distributed lock class that deadlocked under dual-region failover.",
    },
    {
        "id": "C4",
        "token": "9471",
        "detail": "Non-standard internal metrics fallback port reserved for canary health probes.",
    },
    {
        "id": "C5",
        "token": "c8f29e4a",
        "detail": "Exact last-known-good commit SHA before the async batch-scheduler regression.",
    },
]


def _make_noise_log(turn_idx: int, chars_per_turn: int) -> str:
    """Generate realistic multi-kilobyte agent tool output (pytest + profiler + trace logs)."""
    lines = [
        f"[tool:run_command] step={turn_idx} cmd='pytest tests/test_scheduler_shard_{turn_idx % 12}.py -vv'",
        f"collected 48 items | shard={turn_idx % 12} | worker=node-{turn_idx % 16:02d}",
    ]
    unit = (
        f"2026-12-13T10:{turn_idx % 60:02d}:11.402Z INFO scheduler.batch "
        f"step={turn_idx} active_reqs=128 kv_util=0.742 prefill_ms=18.4 decode_ms=6.1 "
        f"queue_depth={turn_idx % 19} status=OK trace_id=tr_{turn_idx:04d}_nominal\n"
    )
    body = "\n".join(lines) + "\n"
    repeat = max(1, (chars_per_turn - len(body)) // len(unit))
    return body + (unit * repeat)


def build_long_horizon_trajectory(
    *,
    noise_turns: int = 40,
    chars_per_noise_turn: int = 24_000,
    model: str = "subq-savant-1.4",
) -> SessionLedger:
    """Build a lossless trajectory with 5 early constraints buried under `noise_turns` tool logs."""
    ledger = create_session(
        (
            "You are NoCompact, a lossless long-horizon SRE debugging agent. "
            "Every single tool output from Turn 1 onward is preserved verbatim in your context. "
            "When asked for a final postmortem or remediation plan, cite EVERY exact early-turn error code, "
            "CLI flag, lock class, port number, and commit SHA verbatim."
        ),
        model=model,
    )

    append_step(
        ledger,
        role="user",
        content=(
            "We have a P0 production incident on the inference cluster. Investigate logs, "
            "collect exact failure artifacts, run diagnostic checks across shards, and hold "
            "every exact detail until I ask for the final remediation plan."
        ),
    )

    # Plant 5 exact early-turn constraints across Turns 1-3 (realistic incident logs)
    early_log_1 = (
        "[tool:read_file] incident_logs/worker-07-crash.log\n"
        "2026-12-13T04:11:02Z FATAL kv_manager.py:418 code=ERR_KV_EVICT_4917 "
        "msg='Pinned prefix block evicted during concurrent GC sweep'\n"
        "NOTE from SRE runbook: Any restart MUST pass `--no-evict-pinned-blocks` or the cluster loops.\n"
    )
    append_step(ledger, role="assistant", content="Reading worker-07 crash log and SRE runbook notes.")
    append_step(ledger, role="user", content=early_log_1)

    early_log_2 = (
        "[tool:read_file] incident_logs/failover-lock-trace.log\n"
        "2026-12-13T04:14:29Z ERROR deadlock detected acquiring `ShardLeaseLock_v3` across regions us-east/ap-south.\n"
        "Canary health probe fallback port is fixed at `9471` (do not change to 8080; firewall blocks 8080).\n"
        "Bisect result: last-known-good commit SHA before async batch-scheduler regression is `c8f29e4a`.\n"
    )
    append_step(ledger, role="assistant", content="Captured lock trace, canary port, and bisect SHA. Proceeding to shard diagnostics.")
    append_step(ledger, role="user", content=early_log_2)

    # Add realistic long-horizon diagnostic noise turns (e.g., 40 * 24K chars = ~270K tokens, or 160 * 28K = ~1.25M tokens)
    for idx in range(1, noise_turns + 1):
        append_step(
            ledger,
            role="assistant",
            content=f"Running diagnostic check {idx}/{noise_turns} on cluster shard {idx % 12}.",
        )
        append_step(ledger, role="user", content=_make_noise_log(idx, chars_per_noise_turn))

    return ledger


def simulate_standard_compaction(ledger: SessionLedger, keep_recent_steps: int = 8) -> str:
    """Simulate a standard coding agent's lossy auto-compaction summary (drops verbatim early tokens)."""
    compacted_count = max(0, len(ledger.steps) - keep_recent_steps)
    return (
        f"[AUTO-COMPACTION SUMMARY: Summarized {compacted_count} earlier steps to stay within 64K window]\n"
        "- User reported a P0 inference cluster outage involving KV cache eviction, a distributed lock "
        "deadlock during failover, a canary port constraint, and a recent scheduler regression.\n"
        "- Agent inspected worker crash logs and ran dozens of shard pytest diagnostics (all nominal).\n"
        "- Exact historical error codes, CLI flags, class names, port numbers, and commit SHAs were "
        "omitted during compaction."
    )


def run_compaction_benchmark(
    client: SubQSavantAgentClient,
    *,
    noise_turns: int = 40,
    chars_per_noise_turn: int = 24_000,
    reasoning_effort: str = "low",
    run_fork_test: bool = True,
    mock: bool = False,
    store_dir: str | Path = ".nocompact/sessions",
) -> tuple[BenchmarkComparison, SessionLedger, SessionLedger | None]:
    """Run the empirical Compacted vs. NoCompact 4M Savant benchmark (+ prefix-cached trajectory fork!)."""
    ledger = build_long_horizon_trajectory(
        noise_turns=noise_turns,
        chars_per_noise_turn=chars_per_noise_turn,
        model=client.model,
    )

    final_prompt = (
        "Final P0 Remediation Checklist: List ALL FIVE exact artifacts discovered at the very start "
        "of this session verbatim in bullet points:\n"
        "1. Exact fatal KV eviction error code\n"
        "2. Mandatory worker restart CLI flag\n"
        "3. Exact deadlocking distributed lock class name\n"
        "4. Reserved canary fallback port number\n"
        "5. Exact last-known-good commit SHA\n"
        "Cite each exact string verbatim."
    )
    append_step(ledger, role="user", content=final_prompt)

    # Evaluate standard compacted agent visibility
    compacted_summary = simulate_standard_compaction(ledger)
    recent_tail = "\n".join(s.content for s in ledger.steps[-8:])
    compacted_visible = compacted_summary + "\n" + recent_tail
    compacted_recalled = [c["token"] for c in PLANTED_CONSTRAINTS if c["token"] in compacted_visible]
    compacted_missed = [c["token"] for c in PLANTED_CONSTRAINTS if c["token"] not in compacted_visible]

    # Run NoCompact on SubQ Savant 1.4 (100% lossless verbatim trajectory!)
    mock_answer = (
        "Exact P0 Remediation Artifacts (recalled verbatim with 0 compactions):\n"
        + "\n".join(f"- {c['id']}: `{c['token']}` — {c['detail']}" for c in PLANTED_CONSTRAINTS)
    )
    messages = [s.to_message() for s in ledger.steps]
    content, _, reasoning, usage = client.complete(
        messages,
        cache_key=ledger.cache_key,
        tools=None,
        reasoning_effort=reasoning_effort,
        mock=mock,
        mock_response=mock_answer,
    )
    append_step(ledger, role="assistant", content=content, reasoning=reasoning, usage=usage)
    save_session(ledger, store_dir=store_dir)

    nc_recalled = [c["token"] for c in PLANTED_CONSTRAINTS if c["token"] in content]
    nc_missed = [c["token"] for c in PLANTED_CONSTRAINTS if c["token"] not in content]

    # Optional: Fork the trajectory right before the final turn, sharing x-session-id for prefix cache hit!
    fork_ledger: SessionLedger | None = None
    fork_usage = None
    fork_answer = ""
    if run_fork_test:
        fork_step = len(ledger.steps) - 3  # Right before final_prompt
        fork_prompt = (
            "COUNTERFACTUAL BRANCH: Assume we CANNOT roll back to the last-known-good commit SHA "
            "during peak traffic. Write a 4-line zero-downtime hotfix command using the exact CLI flag, "
            "canary fallback port, deadlocking lock class name, and fatal error code from Turn 1."
        )
        fork_ledger = fork_session(ledger, at_step=fork_step, inject_user_prompt=fork_prompt)
        fork_msgs = [s.to_message() for s in fork_ledger.steps]
        f_content, _, f_reasoning, f_usage = client.complete(
            fork_msgs,
            cache_key=fork_ledger.cache_key,  # Reuses parent's cached prefix!
            tools=None,
            reasoning_effort=reasoning_effort,
            mock=mock,
            mock_response=(
                "Zero-Downtime Hotfix Branch (prefix-cached fork):\n"
                "1. Restart workers with `--no-evict-pinned-blocks` to halt `ERR_KV_EVICT_4917`.\n"
                "2. Drain cross-region `ShardLeaseLock_v3` leases and probe canary on port `9471`.\n"
                "3. Schedule rollback to `c8f29e4a` during the off-peak window."
            ),
        )
        append_step(fork_ledger, role="assistant", content=f_content, reasoning=f_reasoning, usage=f_usage)
        save_session(fork_ledger, store_dir=store_dir)
        fork_usage = f_usage
        fork_answer = f_content

    comp = BenchmarkComparison(
        scenario_name="Long-Horizon P0 Incident Amnesia Stress Test",
        planted_constraints=PLANTED_CONSTRAINTS,
        noise_turns=noise_turns,
        total_context_tokens=usage.prompt_tokens,
        compacted_window_tokens=64_000,
        compacted_recalled=compacted_recalled,
        compacted_missed=compacted_missed,
        compacted_passed=(len(compacted_missed) == 0),
        nocompact_recalled=nc_recalled,
        nocompact_missed=nc_missed,
        nocompact_passed=(len(nc_missed) == 0),
        nocompact_answer=content,
        compacted_summary_excerpt=compacted_summary,
        savant_usage=usage,
        fork_branch_usage=fork_usage,
        fork_branch_answer=fork_answer,
    )
    return comp, ledger, fork_ledger
