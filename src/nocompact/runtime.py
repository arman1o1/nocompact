"""Zero-compaction agent execution loop with verbatim tool-output retention and branching."""

from __future__ import annotations

from pathlib import Path

from .client import SubQSavantAgentClient
from .ledger import append_step, create_session, fork_session, save_session
from .models import SessionLedger
from .tools import TOOL_SCHEMAS, WorkspaceToolbox

AGENT_SYSTEM_PROMPT = """You are NoCompact, a lossless long-horizon software engineering agent running on SubQ Savant 1.4 (4M-token context).
Unlike standard agents, NONE of your prior turns, file reads, stack traces, or tool outputs are ever compacted, summarized, or evicted.
Always cross-reference exact early-turn constraints, error codes, and file contents verbatim from your full trajectory.
Use the provided workspace tools to inspect files or run commands when needed, then give a crisp, verified final answer."""


def run_agent_loop(
    ledger: SessionLedger,
    client: SubQSavantAgentClient,
    *,
    max_turns: int = 12,
    reasoning_effort: str = "low",
    use_tools: bool = True,
    mock: bool = False,
    store_dir: str | Path = ".nocompact/sessions",
) -> SessionLedger:
    """Execute the zero-compaction agent loop until completion or max_turns."""
    toolbox = WorkspaceToolbox(ledger.workspace)
    tools = TOOL_SCHEMAS if use_tools else None

    for _ in range(max_turns):
        messages = [s.to_message() for s in ledger.steps]
        content, tool_calls, reasoning, usage = client.complete(
            messages,
            cache_key=ledger.cache_key,
            tools=tools,
            reasoning_effort=reasoning_effort,
            mock=mock,
        )
        append_step(
            ledger,
            role="assistant",
            content=content,
            tool_calls=tool_calls,
            reasoning=reasoning,
            usage=usage,
        )
        save_session(ledger, store_dir=store_dir)

        if not tool_calls:
            break

        for tc in tool_calls:
            fn = tc.get("function") or {}
            tname = str(fn.get("name", ""))
            targs = str(fn.get("arguments", "{}"))
            output = toolbox.execute(tname, targs)
            append_step(
                ledger,
                role="tool",
                content=output,
                tool_call_id=str(tc.get("id", f"call_{len(ledger.steps)}")),
                tool_name=tname,
            )
        save_session(ledger, store_dir=store_dir)

    return ledger


def start_and_run(
    prompt: str,
    *,
    workspace: str = ".",
    client: SubQSavantAgentClient,
    max_turns: int = 12,
    reasoning_effort: str = "low",
    use_tools: bool = True,
    mock: bool = False,
    store_dir: str | Path = ".nocompact/sessions",
) -> SessionLedger:
    ledger = create_session(AGENT_SYSTEM_PROMPT, workspace=workspace, model=client.model)
    append_step(ledger, role="user", content=prompt)
    return run_agent_loop(
        ledger,
        client,
        max_turns=max_turns,
        reasoning_effort=reasoning_effort,
        use_tools=use_tools,
        mock=mock,
        store_dir=store_dir,
    )


def fork_and_run(
    parent: SessionLedger,
    *,
    at_step: int,
    inject_prompt: str,
    client: SubQSavantAgentClient,
    max_turns: int = 8,
    reasoning_effort: str = "low",
    use_tools: bool = True,
    mock: bool = False,
    store_dir: str | Path = ".nocompact/sessions",
) -> SessionLedger:
    branch = fork_session(parent, at_step=at_step, inject_user_prompt=inject_prompt)
    return run_agent_loop(
        branch,
        client,
        max_turns=max_turns,
        reasoning_effort=reasoning_effort,
        use_tools=use_tools,
        mock=mock,
        store_dir=store_dir,
    )
