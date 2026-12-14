# NoCompact

**Zero-compaction 4M-token agent harness with prefix-cached context branching, powered by SubQ Savant 1.4.**

Every coding agent today (Claude Code, Codex, Devin, OpenCode) compacts or evicts older tool outputs once context grows past ~64Kâ€“200K tokensâ€”causing **compaction amnesia** where the agent forgets exact early-turn error codes, failed hypotheses, CLI flags, and commit SHAs.

**NoCompact** replaces lossy compaction with an **append-only verbatim JSONL trajectory ledger** backed by [SubQ Savant 1.4](https://subq.ai)'s 4M-token window and **\$0.01/1M prefix caching (`x-session-id`)**â€”plus **prefix-cached trajectory forking** so you can branch an agent at any past step and explore counterfactuals in seconds for pennies.

> Built for **The Contextmaxxing Competition** (`#BuiltWithSavant` `#contest` â€” **Best Agent Workflow**).

---

## Live Proof: 1.64M-Token Long-Horizon Stress Test + 100% Cache-Hit Fork

We ran `nocompact benchmark --noise-turns 140 --chars-per-turn 30000` live against `subq-savant-1.4` (`docs/live_nocompact_benchmark.html`):

| Run | Context Retained | Compactions | Exact Turn 1â€“3 Recall | Prefix Cache Hit | Cost | Latency |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Standard 64K Compacted Agent** | 64K sliding window + summary | Auto-compacted | **0 / 5 (FAIL)** | N/A | â€” | â€” |
| **NoCompact Main Branch (Savant 1.4)** | **1,642,602 tokens (100% verbatim)** | **0** | **5 / 5 (PASS)** | 0.0% (cold warm-up) | **\$0.1645** | 52.7s |
| **NoCompact Counterfactual Fork** | **1,642,587 tokens (branched)** | **0** | **5 / 5 (PASS)** | **100.0% (1,642,496 tok)** | **\$0.0168** | **13.8s** |

- **3.8Ã— faster** (52.7s â†’ **13.8s**) and **9.8Ã— cheaper** (\$0.1645 â†’ **\$0.0168**) on the forked counterfactual branch over a **1.64M-token** agent trajectory!
- Recalled all 5 exact early-turn artifacts buried under 140 turns of raw pytest/profiler tool logs: `ERR_KV_EVICT_4917`, `--no-evict-pinned-blocks`, `ShardLeaseLock_v3`, `9471`, and `c8f29e4a`.

Open [`docs/live_nocompact_benchmark.html`](https://arman1o1.github.io/nocompact/live_nocompact_benchmark.html) to inspect the interactive **Fork DAG SVG**, side-by-side **Compacted vs. Lossless** comparison, and full Savant telemetry.

---

## How We Used SubQ Savant 1.4

- **4,194,304-Token Verbatim Trajectory (`subq-savant-1.4`)**: `ledger.py` stores every system prompt, user turn, assistant reasoning step, function call, and raw tool output verbatim in append-only JSONLâ€”**0 compactions, 0 summarizations, 0 truncations**.
- **Prefix-Cached Trajectory Branching (`x-session-id` @ \$0.01/1M cached)**: `fork_session(parent, at_step=N, inject=...)` clones steps `0..N` byte-identically and **inherits the parent's `x-session-id` (`cache_key`)**, giving forked counterfactual branches a ~100% prefix cache hit on the entire multi-million-token history.
- **Native Tool Calling + SSE Streaming (`stream: true`, `include_usage: true`)**: Streams tool-call deltas, reasoning tokens, and exact `cached_tokens` telemetry continuously without idle-connection timeouts.
- **Zero External Runtime Dependencies**: Pure Python 3.10+ stdlib.

---

## Quickstart

```bash
git clone https://github.com/arman1o1/nocompact.git
cd nocompact
pip install -e ".[dev]"
pytest

export SUBQ_API_KEY="your_subq_api_key"

# 1. Run a zero-compaction tool-calling agent session on any workspace
nocompact run "Audit this repository for concurrency bugs and cite exact lines" --workspace .

# 2. Fork the saved session at step 4 to explore an alternative constraint (hits Savant prefix cache!)
nocompact fork <session_id> --at-step 4 --inject "Now assume we cannot add external dependencies."

# 3. Reproduce the 1.64M-token Compaction-Amnesia vs. NoCompact + Fork benchmark
nocompact benchmark \
  --noise-turns 140 \
  --chars-per-turn 30000 \
  --reasoning low \
  --html-out docs/live_nocompact_benchmark.html
```

### Offline Demo Mode (No API Key Required)

```bash
nocompact benchmark --noise-turns 10 --chars-per-turn 2000 --mock --html-out demo.html
```

---

## License

MIT
