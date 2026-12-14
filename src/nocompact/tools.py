"""Sandboxed workspace tools with OpenAI/SubQ Savant function-calling schemas."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files in the workspace directory (recursively, skipping .git and caches).",
            "parameters": {
                "type": "object",
                "properties": {
                    "subdir": {"type": "string", "description": "Optional relative subdirectory"},
                    "limit": {"type": "integer", "description": "Max files to return (default 200)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file verbatim with line numbers (zero truncation for full-context reasoning).",
            "parameters": {
                "type": "object",
                "required": ["path"],
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside workspace"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_code",
            "description": "Search for a literal substring across workspace files.",
            "parameters": {
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string", "description": "Substring to search for"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a read-only shell command (e.g., pytest, git log, python3) inside workspace.",
            "parameters": {
                "type": "object",
                "required": ["command"],
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute"},
                },
            },
        },
    },
]

SKIP_DIRS = frozenset({".git", "__pycache__", "node_modules", ".venv", ".pytest_cache", ".nocompact"})


class WorkspaceToolbox:
    """Executes tool calls safely inside a workspace directory and returns verbatim raw output."""

    def __init__(self, workspace: str | Path) -> None:
        self.root = Path(workspace).resolve()

    def _safe_path(self, rel: str) -> Path:
        target = (self.root / rel).resolve()
        if target != self.root and self.root not in target.parents:
            raise ValueError(f"Path escapes workspace: {rel}")
        return target

    def execute(self, name: str, raw_arguments: str) -> str:
        try:
            args = json.loads(raw_arguments) if raw_arguments else {}
        except json.JSONDecodeError:
            return f"Error: invalid JSON arguments: {raw_arguments}"

        try:
            if name == "list_files":
                return self._list_files(args.get("subdir", ""), int(args.get("limit", 200)))
            if name == "read_file":
                return self._read_file(str(args["path"]))
            if name == "search_code":
                return self._search_code(str(args["query"]))
            if name == "run_command":
                return self._run_command(str(args["command"]))
            return f"Error: unknown tool '{name}'"
        except Exception as exc:
            return f"Tool error ({name}): {exc}"

    def _list_files(self, subdir: str, limit: int) -> str:
        base = self._safe_path(subdir) if subdir else self.root
        if not base.exists():
            return f"Directory not found: {subdir}"
        out: list[str] = []
        for p in sorted(base.rglob("*")):
            if p.is_dir():
                continue
            rel = p.relative_to(self.root)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            out.append(str(rel))
            if len(out) >= limit:
                break
        return "\n".join(out) or "(no files)"

    def _read_file(self, path: str) -> str:
        target = self._safe_path(path)
        if not target.is_file():
            return f"File not found: {path}"
        text = target.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        return "\n".join(f"{i:4d} | {line}" for i, line in enumerate(lines, start=1))

    def _search_code(self, query: str) -> str:
        hits: list[str] = []
        for p in sorted(self.root.rglob("*")):
            if p.is_dir():
                continue
            rel = p.relative_to(self.root)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for idx, line in enumerate(text.splitlines(), start=1):
                if query in line:
                    hits.append(f"{rel}:{idx}: {line.strip()}")
                    if len(hits) >= 100:
                        return "\n".join(hits)
        return "\n".join(hits) or f"No matches for '{query}'"

    def _run_command(self, command: str) -> str:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(self.root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        return f"exit_code={proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
