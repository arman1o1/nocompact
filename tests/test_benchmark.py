"""Tests for Compaction-Amnesia vs. NoCompact benchmark and HTML dashboard generation."""

from __future__ import annotations

from pathlib import Path

from nocompact.benchmark import run_compaction_benchmark
from nocompact.client import SubQSavantAgentClient
from nocompact.dashboard import write_dashboard


def test_compaction_benchmark_offline_mock_proves_amnesia_vs_lossless(tmp_path: Path) -> None:
    client = SubQSavantAgentClient()
    comp, main_ledger, fork_ledger = run_compaction_benchmark(
        client,
        noise_turns=10,
        chars_per_noise_turn=2000,
        run_fork_test=True,
        mock=True,
        store_dir=tmp_path / "sessions",
    )
    assert comp.compacted_passed is False
    assert len(comp.compacted_missed) == 5
    assert comp.nocompact_passed is True
    assert len(comp.nocompact_recalled) == 5
    assert fork_ledger is not None
    assert fork_ledger.cache_key == main_ledger.cache_key
    assert comp.fork_branch_usage is not None
    assert comp.fork_branch_usage.cached_tokens > 0

    out_html = write_dashboard(main_ledger, tmp_path / "dash.html", fork_ledger=fork_ledger, bench=comp)
    html_text = out_html.read_text(encoding="utf-8")
    assert "SubQ Savant 1.4" in html_text
    assert "<svg" in html_text
    assert "ERR_KV_EVICT_4917" in html_text
    assert "LOST IN COMPACTION" in html_text
