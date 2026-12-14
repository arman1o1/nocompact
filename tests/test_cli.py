"""End-to-end CLI tests for run, fork, inspect, and benchmark commands."""

from __future__ import annotations

import json
from pathlib import Path

from nocompact.cli import main


def test_cli_run_fork_inspect_and_benchmark(tmp_path: Path, capsys) -> None:
    store = tmp_path / "sessions"
    dash_run = tmp_path / "run.html"
    rc = main(
        [
            "run",
            "Inspect this workspace",
            "--workspace",
            str(tmp_path),
            "--store-dir",
            str(store),
            "--html-out",
            str(dash_run),
            "--mock",
        ]
    )
    assert rc == 0
    assert dash_run.exists()
    sessions = list(store.glob("*.jsonl"))
    assert len(sessions) == 1
    parent_id = sessions[0].stem

    # inspect
    capsys.readouterr()
    rc = main(["inspect", parent_id, "--store-dir", str(store)])
    assert rc == 0
    tel = json.loads(capsys.readouterr().out)
    assert tel["compactions_performed"] == 0

    # fork
    dash_fork = tmp_path / "fork.html"
    rc = main(
        [
            "fork",
            parent_id,
            "--at-step",
            "1",
            "--inject",
            "Try a different branch",
            "--store-dir",
            str(store),
            "--html-out",
            str(dash_fork),
            "--mock",
        ]
    )
    assert rc == 0
    assert dash_fork.exists()

    # benchmark
    dash_bench = tmp_path / "bench.html"
    json_bench = tmp_path / "bench.json"
    rc = main(
        [
            "benchmark",
            "--noise-turns",
            "6",
            "--chars-per-turn",
            "1000",
            "--store-dir",
            str(store),
            "--html-out",
            str(dash_bench),
            "--json-out",
            str(json_bench),
            "--mock",
        ]
    )
    assert rc == 0
    assert dash_bench.exists()
    data = json.loads(json_bench.read_text(encoding="utf-8"))
    assert data["nocompact_passed"] is True
    assert data["compacted_passed"] is False
