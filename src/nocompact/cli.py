"""Command-line interface for nocompact."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from .benchmark import run_compaction_benchmark
from .client import DEFAULT_BASE_URL, DEFAULT_MODEL, SubQSavantAgentClient
from .dashboard import write_dashboard
from .ledger import DEFAULT_STORE_DIR, load_session
from .runtime import fork_and_run, start_and_run


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="nocompact",
        description="Zero-compaction 4M-token agent harness with prefix-cached context branching (SubQ Savant 1.4).",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    # run
    p_run = sub.add_parser("run", help="Run a zero-compaction tool-calling agent session on a workspace")
    p_run.add_argument("prompt", help="Task prompt for the lossless agent")
    p_run.add_argument("--workspace", default=".", help="Workspace root directory")
    p_run.add_argument("--max-turns", type=int, default=12)
    p_run.add_argument("--reasoning", choices=["low", "medium", "high", "max"], default="low")
    p_run.add_argument("--no-tools", action="store_true")
    p_run.add_argument("--model", default=DEFAULT_MODEL)
    p_run.add_argument("--base-url", default=DEFAULT_BASE_URL)
    p_run.add_argument("--store-dir", default=DEFAULT_STORE_DIR)
    p_run.add_argument("--html-out", default="nocompact_dashboard.html")
    p_run.add_argument("--mock", action="store_true")

    # fork
    p_fork = sub.add_parser("fork", help="Fork an existing lossless session at a past step, reusing Savant prefix cache")
    p_fork.add_argument("session", help="Parent session ID or path to .jsonl ledger")
    p_fork.add_argument("--at-step", type=int, required=True, help="Step index to branch from (inclusive)")
    p_fork.add_argument("--inject", required=True, help="New prompt/constraint to inject into the forked branch")
    p_fork.add_argument("--max-turns", type=int, default=8)
    p_fork.add_argument("--reasoning", choices=["low", "medium", "high", "max"], default="low")
    p_fork.add_argument("--no-tools", action="store_true")
    p_fork.add_argument("--model", default=DEFAULT_MODEL)
    p_fork.add_argument("--base-url", default=DEFAULT_BASE_URL)
    p_fork.add_argument("--store-dir", default=DEFAULT_STORE_DIR)
    p_fork.add_argument("--html-out", default="nocompact_fork_dashboard.html")
    p_fork.add_argument("--mock", action="store_true")

    # benchmark
    p_bench = sub.add_parser("benchmark", help="Run Compaction-Amnesia vs. NoCompact 4M Savant benchmark + fork test")
    p_bench.add_argument("--noise-turns", type=int, default=40, help="Number of intermediate diagnostic noise turns")
    p_bench.add_argument("--chars-per-turn", type=int, default=24_000, help="Characters per noise turn")
    p_bench.add_argument("--reasoning", choices=["low", "medium", "high", "max"], default="low")
    p_bench.add_argument("--no-fork", action="store_true", help="Skip the prefix-cached counterfactual fork test")
    p_bench.add_argument("--model", default=DEFAULT_MODEL)
    p_bench.add_argument("--base-url", default=DEFAULT_BASE_URL)
    p_bench.add_argument("--store-dir", default=DEFAULT_STORE_DIR)
    p_bench.add_argument("--html-out", default="nocompact_benchmark.html")
    p_bench.add_argument("--json-out", default=None)
    p_bench.add_argument("--mock", action="store_true")

    # inspect
    p_ins = sub.add_parser("inspect", help="Print telemetry summary for a saved session ledger")
    p_ins.add_argument("session", help="Session ID or path to .jsonl ledger")
    p_ins.add_argument("--store-dir", default=DEFAULT_STORE_DIR)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "inspect":
        ledger = load_session(args.session, store_dir=args.store_dir)
        print(json.dumps(ledger.to_dict()["telemetry"], indent=2))
        return 0

    if args.command == "run":
        client = SubQSavantAgentClient(base_url=args.base_url, model=args.model)
        ledger = start_and_run(
            args.prompt,
            workspace=args.workspace,
            client=client,
            max_turns=args.max_turns,
            reasoning_effort=args.reasoning,
            use_tools=not args.no_tools,
            mock=args.mock,
            store_dir=args.store_dir,
        )
        out_html = write_dashboard(ledger, args.html_out)
        print(f"Session: {ledger.session_id} | x-session-id: {ledger.cache_key}")
        print(json.dumps(ledger.aggregate_telemetry(), indent=2))
        print(f"\nFinal Assistant Response:\n{ledger.steps[-1].content}")
        print(f"\nDashboard written to: {out_html}")
        return 0

    if args.command == "fork":
        parent = load_session(args.session, store_dir=args.store_dir)
        client = SubQSavantAgentClient(base_url=args.base_url, model=args.model)
        branch = fork_and_run(
            parent,
            at_step=args.at_step,
            inject_prompt=args.inject,
            client=client,
            max_turns=args.max_turns,
            reasoning_effort=args.reasoning,
            use_tools=not args.no_tools,
            mock=args.mock,
            store_dir=args.store_dir,
        )
        out_html = write_dashboard(parent, args.html_out, fork_ledger=branch)
        print(f"Forked {parent.session_id} @ step {args.at_step} -> {branch.session_id} (shared cache_key={branch.cache_key})")
        print(json.dumps(branch.aggregate_telemetry(), indent=2))
        print(f"\nBranch Response:\n{branch.steps[-1].content}")
        print(f"\nDashboard written to: {out_html}")
        return 0

    if args.command == "benchmark":
        client = SubQSavantAgentClient(base_url=args.base_url, model=args.model)
        comp, main_ledger, fork_ledger = run_compaction_benchmark(
            client,
            noise_turns=args.noise_turns,
            chars_per_noise_turn=args.chars_per_turn,
            reasoning_effort=args.reasoning,
            run_fork_test=not args.no_fork,
            mock=args.mock,
            store_dir=args.store_dir,
        )
        out_html = write_dashboard(main_ledger, args.html_out, fork_ledger=fork_ledger, bench=comp)
        if args.json_out:
            p_out = Path(args.json_out).resolve()
            p_out.parent.mkdir(parents=True, exist_ok=True)
            p_out.write_text(json.dumps(comp.to_dict(), indent=2), encoding="utf-8")

        u = comp.savant_usage
        print("=" * 72)
        print(f"NoCompact Benchmark · {comp.total_context_tokens:,} prompt tokens · 0 compactions")
        print(
            f"Standard 64K Compacted Agent: {len(comp.compacted_recalled)}/{len(comp.planted_constraints)} recalled "
            f"(PASS={comp.compacted_passed})"
        )
        print(
            f"NoCompact SubQ Savant 1.4:    {len(comp.nocompact_recalled)}/{len(comp.planted_constraints)} recalled "
            f"(PASS={comp.nocompact_passed}) | ${u.cost_usd:.4f} | {u.latency_seconds:.1f}s"
        )
        if comp.fork_branch_usage:
            fu = comp.fork_branch_usage
            print(
                f"Prefix-Cached Fork Branch:    {fu.cached_tokens:,}/{fu.prompt_tokens:,} cached "
                f"({fu.cache_hit_rate * 100:.1f}% hit) | ${fu.cost_usd:.4f} | {fu.latency_seconds:.1f}s"
            )
        print("=" * 72)
        print(f"Dashboard written to: {out_html}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
