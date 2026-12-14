"""Self-contained dark-mode interactive HTML Dashboard for NoCompact trajectories, cache hits, and fork DAGs."""

from __future__ import annotations

import html
import json
from pathlib import Path

from .models import BenchmarkComparison, SessionLedger


def _esc(val: object) -> str:
    return html.escape(str(val or ""), quote=True)


def _fmt_tok(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _render_fork_dag_svg(
    main_ledger: SessionLedger,
    fork_ledger: SessionLedger | None,
    bench: BenchmarkComparison | None,
) -> str:
    """Render an inline SVG visualizing the append-only lossless spine and prefix-cached fork branch."""
    main_tok = _fmt_tok(bench.total_context_tokens if bench else main_ledger.aggregate_telemetry()["max_context_tokens"])
    fork_cache_pct = (
        f"{bench.fork_branch_usage.cache_hit_rate * 100:.1f}% cache hit"
        if bench and bench.fork_branch_usage
        else "shared x-session-id"
    )
    fork_cost = (
        f"${bench.fork_branch_usage.cost_usd:.4f}"
        if bench and bench.fork_branch_usage
        else "$0.01/1M cached"
    )
    fork_step = fork_ledger.forked_from_step if fork_ledger else max(1, len(main_ledger.steps) - 2)

    return f"""
    <svg viewBox="0 0 960 210" class="dag-svg" role="img" aria-label="NoCompact lossless trajectory and fork DAG">
      <defs>
        <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#38bdf8"/>
        </marker>
        <marker id="arr-green" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#34d399"/>
        </marker>
      </defs>
      <!-- Main lossless spine -->
      <line x1="175" y1="62" x2="315" y2="62" stroke="#38bdf8" stroke-width="2.5" marker-end="url(#arr)"/>
      <line x1="515" y1="62" x2="655" y2="62" stroke="#38bdf8" stroke-width="2.5" marker-end="url(#arr)"/>
      <!-- Prefix-cached fork edge -->
      <path d="M 480 86 C 530 148, 560 155, 655 155" stroke="#34d399" stroke-width="2.5" stroke-dasharray="6 4" fill="none" marker-end="url(#arr-green)"/>
      <text x="515" y="136" fill="#34d399" font-size="11.5" font-family="monospace">FORK @ step {fork_step} ({_esc(fork_cache_pct)})</text>

      <!-- Node 1: Early constraints -->
      <rect x="20" y="34" width="155" height="56" rx="10" fill="#111827" stroke="#38bdf8" stroke-width="1.5"/>
      <text x="34" y="56" fill="#e2e8f0" font-size="12" font-weight="700">Turns 1–3</text>
      <text x="34" y="74" fill="#94a3b8" font-size="10.5">5 exact P0 constraints</text>

      <!-- Node 2: Long-horizon noise -->
      <rect x="322" y="34" width="193" height="56" rx="10" fill="#111827" stroke="#818cf8" stroke-width="1.5"/>
      <text x="336" y="56" fill="#e2e8f0" font-size="12" font-weight="700">0 Compactions ({main_tok} tok)</text>
      <text x="336" y="74" fill="#94a3b8" font-size="10.5">100% verbatim tool logs</text>

      <!-- Node 3: Main branch answer -->
      <rect x="662" y="34" width="278" height="56" rx="10" fill="#0f172a" stroke="#38bdf8" stroke-width="1.5"/>
      <text x="676" y="56" fill="#38bdf8" font-size="12" font-weight="700">Main Branch · Exact Recall</text>
      <text x="676" y="74" fill="#94a3b8" font-size="10.5">session: {_esc(main_ledger.session_id)}</text>

      <!-- Node 4: Prefix-cached fork branch -->
      <rect x="662" y="126" width="278" height="58" rx="10" fill="#071b16" stroke="#34d399" stroke-width="1.5"/>
      <text x="676" y="149" fill="#34d399" font-size="12" font-weight="700">Counterfactual Fork ({_esc(fork_cost)})</text>
      <text x="676" y="167" fill="#a7f3d0" font-size="10.5">Reused prefix via x-session-id</text>
    </svg>
    """


def render_dashboard_html(
    main_ledger: SessionLedger,
    *,
    fork_ledger: SessionLedger | None = None,
    bench: BenchmarkComparison | None = None,
) -> str:
    """Render a self-contained dark-mode HTML dashboard for NoCompact."""
    tel = main_ledger.aggregate_telemetry()
    max_tok = bench.total_context_tokens if bench else tel["max_context_tokens"]
    main_cost = bench.savant_usage.cost_usd if bench else tel["total_cost_usd"]
    fork_u = bench.fork_branch_usage if bench else None
    cache_pct = round(fork_u.cache_hit_rate * 100.0, 1) if fork_u else round(tel["overall_cache_hit_rate"] * 100.0, 1)
    is_mock = (bench.savant_usage.mock if bench else False)

    bench_html = ""
    if bench:
        rows = []
        for c in bench.planted_constraints:
            tok = c["token"]
            comp_ok = tok in bench.compacted_recalled
            nc_ok = tok in bench.nocompact_recalled
            comp_badge = '<span class="pill-ok">RECALLED</span>' if comp_ok else '<span class="pill-miss">LOST IN COMPACTION</span>'
            nc_badge = '<span class="pill-ok">EXACT RECALL</span>' if nc_ok else '<span class="pill-miss">MISSED</span>'
            rows.append(
                f"<tr>"
                f"<td><code>{_esc(c['id'])}</code></td>"
                f"<td><code>{_esc(tok)}</code></td>"
                f"<td>{_esc(c['detail'])}</td>"
                f"<td>{comp_badge}</td>"
                f"<td>{nc_badge}</td>"
                f"</tr>"
            )
        fork_block = ""
        if fork_u:
            fork_block = f"""
            <div class="fork-box">
              <div class="fork-head">
                <strong>Prefix-Cached Trajectory Fork (Counterfactual Branch)</strong>
                <span class="pill-ok">{fork_u.cached_tokens:,} / {fork_u.prompt_tokens:,} cached ({fork_u.cache_hit_rate * 100:.1f}% hit) · ${fork_u.cost_usd:.4f}</span>
              </div>
              <pre>{_esc(bench.fork_branch_answer)}</pre>
            </div>
            """

        bench_html = f"""
        <section class="panel">
          <div class="panel-head">
            <h2>Empirical Proof: Standard Compacted Agent vs. NoCompact (SubQ Savant 1.4)</h2>
            <span class="tag">Compacted: {len(bench.compacted_recalled)}/{len(bench.planted_constraints)} · NoCompact: {len(bench.nocompact_recalled)}/{len(bench.planted_constraints)}</span>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr><th>ID</th><th>Exact Turn 1–3 Artifact</th><th>Context</th><th>Standard 64K Compacted Agent</th><th>NoCompact (Savant 4M)</th></tr>
              </thead>
              <tbody>{''.join(rows)}</tbody>
            </table>
          </div>
          <div class="split-grid">
            <div class="box box-warn">
              <div class="box-label">What the Compacted Agent Saw (Auto-Summary)</div>
              <pre>{_esc(bench.compacted_summary_excerpt)}</pre>
            </div>
            <div class="box box-ok">
              <div class="box-label">NoCompact Live SubQ Savant 1.4 Output (0 Compactions)</div>
              <pre>{_esc(bench.nocompact_answer)}</pre>
            </div>
          </div>
          {fork_block}
        </section>
        """

    mock_banner = (
        '<div class="mock-banner">OFFLINE MOCK DEMO — Export <code>SUBQ_API_KEY</code> and re-run without <code>--mock</code> for live SubQ Savant 1.4 inference.</div>'
        if is_mock
        else ""
    )

    dag_svg = _render_fork_dag_svg(main_ledger, fork_ledger, bench)
    raw_json = html.escape(
        json.dumps(
            {
                "main_session": main_ledger.to_dict(),
                "fork_session": fork_ledger.to_dict() if fork_ledger else None,
                "benchmark": bench.to_dict() if bench else None,
            },
            indent=2,
        )[:40000]
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>NoCompact · Zero-Compaction 4M Agent Harness (SubQ Savant 1.4)</title>
<style>
  :root {{ --bg:#070b14; --surf:#0e1626; --surf2:#131f35; --bdr:#1e2d4a; --txt:#e2e8f0; --muted:#94a3b8; --acc:#38bdf8; --grn:#34d399; --red:#ff5c7c; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:radial-gradient(circle at top left, #12203d 0%, var(--bg) 52%); color:var(--txt); font-family:-apple-system,BlinkMacSystemFont,Inter,Segoe UI,sans-serif; line-height:1.55; }}
  .wrap {{ max-width:1120px; margin:0 auto; padding:28px 20px 64px; }}
  .mock-banner {{ background:rgba(255,159,67,.14); border:1px solid rgba(255,159,67,.45); color:#ffd099; padding:10px 14px; border-radius:10px; font-size:13px; margin-bottom:18px; }}
  .hero {{ background:linear-gradient(135deg, rgba(56,189,248,.10), rgba(52,211,153,.08)); border:1px solid var(--bdr); border-radius:16px; padding:24px 26px; margin-bottom:22px; }}
  .brand {{ font-family:ui-monospace,monospace; font-size:12.5px; color:var(--acc); letter-spacing:.06em; text-transform:uppercase; }}
  h1 {{ margin:6px 0 8px; font-size:28px; }}
  .sub {{ margin:0; color:#cbd5e1; max-width:860px; font-size:15px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(180px,1fr)); gap:12px; margin-top:20px; }}
  .kpi {{ background:rgba(7,11,20,.65); border:1px solid var(--bdr); border-radius:12px; padding:12px 14px; }}
  .kpi-l {{ font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.07em; }}
  .kpi-v {{ font-size:22px; font-weight:700; margin-top:4px; font-family:ui-monospace,monospace; }}
  .kpi-s {{ font-size:11.5px; color:var(--muted); margin-top:2px; }}
  .panel {{ background:var(--surf); border:1px solid var(--bdr); border-radius:16px; padding:20px 22px; margin-bottom:22px; }}
  .panel-head {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; margin-bottom:14px; }}
  h2 {{ margin:0; font-size:18px; }}
  .tag {{ background:rgba(56,189,248,.14); border:1px solid rgba(56,189,248,.35); color:var(--acc); padding:4px 10px; border-radius:999px; font-size:12px; font-weight:600; }}
  .dag-svg {{ width:100%; height:auto; display:block; background:rgba(7,11,20,.55); border-radius:12px; border:1px solid var(--bdr); }}
  .table-wrap {{ overflow-x:auto; margin-bottom:16px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid var(--bdr); }}
  th {{ color:var(--muted); font-size:11.5px; text-transform:uppercase; letter-spacing:.05em; }}
  .pill-ok {{ background:rgba(52,211,153,.16); color:#6ee7b7; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; }}
  .pill-miss {{ background:rgba(255,92,124,.18); color:#ff8aa1; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; }}
  .split-grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(320px,1fr)); gap:14px; }}
  .box {{ background:rgba(7,11,20,.6); border:1px solid var(--bdr); border-radius:12px; padding:14px; }}
  .box-warn {{ border-color:rgba(255,92,124,.45); }}
  .box-ok {{ border-color:rgba(52,211,153,.45); }}
  .box-label {{ font-size:11.5px; font-weight:700; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); margin-bottom:8px; }}
  .fork-box {{ margin-top:16px; background:rgba(7,27,22,.6); border:1px solid rgba(52,211,153,.45); border-radius:12px; padding:14px; }}
  .fork-head {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px; }}
  pre {{ background:#050810; border:1px solid var(--bdr); border-radius:8px; padding:12px; overflow-x:auto; font-size:12px; color:#cbd5e1; white-space:pre-wrap; margin:0; }}
  details summary {{ cursor:pointer; color:var(--acc); font-size:13px; font-weight:600; }}
</style>
</head>
<body>
<div class="wrap">
  {mock_banner}
  <header class="hero">
    <div class="brand">NoCompact · Zero-Compaction 4M Agent Harness · Built with SubQ Savant 1.4</div>
    <h1>Lossless Long-Horizon Agent &amp; Prefix-Cached Context Branching</h1>
    <p class="sub">Zero summarizations. Zero evicted tool outputs. Every step stays verbatim in an append-only JSONL ledger up to 4M tokens—and forked branches inherit the parent's <code>x-session-id</code> prefix cache at $0.01/1M cached tokens.</p>
    <div class="kpis">
      <div class="kpi"><div class="kpi-l">Compactions</div><div class="kpi-v" style="color:var(--grn);">0</div><div class="kpi-s">100% verbatim retention</div></div>
      <div class="kpi"><div class="kpi-l">Lossless Context</div><div class="kpi-v">{_fmt_tok(max_tok)} tok</div><div class="kpi-s">{len(main_ledger.steps)} steps retained</div></div>
      <div class="kpi"><div class="kpi-l">Fork Cache Hit</div><div class="kpi-v" style="color:var(--grn);">{cache_pct}%</div><div class="kpi-s">shared x-session-id prefix</div></div>
      <div class="kpi"><div class="kpi-l">Savant Main Cost</div><div class="kpi-v">${main_cost:.4f}</div><div class="kpi-s">model: {_esc(main_ledger.model)}</div></div>
    </div>
  </header>

  <section class="panel">
    <div class="panel-head">
      <h2>Lossless Trajectory Spine &amp; Prefix-Cached Fork DAG</h2>
      <span class="tag">x-session-id: {_esc(main_ledger.cache_key)}</span>
    </div>
    {dag_svg}
  </section>

  {bench_html}

  <section class="panel">
    <details>
      <summary>Inspect Raw Telemetry &amp; Session JSON</summary>
      <pre>{raw_json}</pre>
    </details>
  </section>
</div>
</body>
</html>
"""


def write_dashboard(
    main_ledger: SessionLedger,
    output_path: str | Path,
    *,
    fork_ledger: SessionLedger | None = None,
    bench: BenchmarkComparison | None = None,
) -> Path:
    dest = Path(output_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        render_dashboard_html(main_ledger, fork_ledger=fork_ledger, bench=bench),
        encoding="utf-8",
    )
    return dest
