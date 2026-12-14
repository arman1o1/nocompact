"""Tests for lossless append-only JSONL ledger and prefix-cached fork_session()."""

from __future__ import annotations

from pathlib import Path

import pytest

from nocompact.ledger import append_step, create_session, fork_session, load_session, save_session


def test_ledger_append_save_load_and_fork_inherits_cache_key(tmp_path: Path) -> None:
    ledger = create_session("System prompt", workspace=str(tmp_path))
    append_step(ledger, role="user", content="Turn 1 constraint: ERR_KV_EVICT_4917")
    append_step(ledger, role="assistant", content="Noted.")
    append_step(ledger, role="user", content="Turn 2 noisy log")
    saved = save_session(ledger, store_dir=tmp_path / "sessions")

    reloaded = load_session(saved)
    assert reloaded.session_id == ledger.session_id
    assert reloaded.cache_key == ledger.cache_key
    assert reloaded.compactions_performed == 0
    assert len(reloaded.steps) == 4

    branch = fork_session(reloaded, at_step=2, inject_user_prompt="Alternative hypothesis!")
    assert branch.parent_session_id == reloaded.session_id
    assert branch.forked_from_step == 2
    assert branch.cache_key == reloaded.cache_key  # Must inherit parent x-session-id!
    assert len(branch.steps) == 4  # steps 0..2 + injected prompt
    assert branch.steps[-1].content == "Alternative hypothesis!"


def test_fork_rejects_out_of_range_step(tmp_path: Path) -> None:
    ledger = create_session("Sys", workspace=str(tmp_path))
    with pytest.raises(ValueError):
        fork_session(ledger, at_step=99)
