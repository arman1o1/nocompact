"""Zero-dependency SubQ Savant 1.4 SSE streaming + function-calling client for NoCompact."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from .models import TurnUsage

DEFAULT_BASE_URL = "https://api.subq.ai/v1"
DEFAULT_MODEL = "subq-savant-1.4"


class SubQSavantAgentClient:
    """Streams Chat Completions + tool calls from SubQ Savant 1.4 with x-session-id prefix caching."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout_seconds: float = 600.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("SUBQ_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def build_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        reasoning_effort: str = "low",
        stream: bool = True,
    ) -> dict[str, Any]:
        if reasoning_effort not in {"low", "medium", "high", "max"}:
            raise ValueError("reasoning_effort must be one of: low, medium, high, max")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "reasoning_effort": reasoning_effort,
            "stream": stream,
        }
        if stream:
            payload["stream_options"] = {"include_usage": True}
        if tools:
            payload["tools"] = tools
        return payload

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        cache_key: str,
        tools: list[dict[str, Any]] | None = None,
        reasoning_effort: str = "low",
        stream: bool = True,
        mock: bool = False,
        mock_response: str | None = None,
    ) -> tuple[str, list[dict[str, Any]], str, TurnUsage]:
        """Call SubQ Savant 1.4 and return (content, tool_calls, reasoning, usage)."""
        if mock:
            est_prompt = max(200, sum(len(json.dumps(m)) for m in messages) // 4)
            is_followup = len(messages) > 3
            cached = int(est_prompt * 0.96) if is_followup else 0
            text = mock_response or (
                "[OFFLINE MOCK] Retained 100% of verbatim trajectory with 0 compactions. "
                "Export SUBQ_API_KEY for live SubQ Savant 1.4 inference."
            )
            usage = TurnUsage(
                prompt_tokens=est_prompt,
                cached_tokens=cached,
                completion_tokens=420,
                reasoning_tokens=260,
                latency_seconds=1.1 if is_followup else 2.8,
                mock=True,
            )
            return text, [], "Verified full append-only trajectory verbatim without compaction.", usage

        if not self.api_key:
            raise RuntimeError("SUBQ_API_KEY is not set. Export SUBQ_API_KEY or pass --mock.")

        payload = self.build_payload(
            messages,
            tools=tools,
            reasoning_effort=reasoning_effort,
            stream=stream,
        )
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "x-session-id": cache_key,
                "User-Agent": os.environ.get("SUBQ_USER_AGENT", "nocompact/0.1.0"),
            },
        )

        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                if stream:
                    content, tool_calls, reasoning, usage_raw = _read_sse_agent_stream(resp)
                else:
                    data = json.loads(resp.read().decode("utf-8"))
                    msg = (data.get("choices") or [{}])[0].get("message") or {}
                    content = msg.get("content") or ""
                    tool_calls = msg.get("tool_calls") or []
                    reasoning = msg.get("reasoning") or msg.get("reasoning_content") or ""
                    usage_raw = data.get("usage") or {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"SubQ API error (HTTP {exc.code}): {body[:500]}") from exc
        elapsed = time.monotonic() - start

        p_det = usage_raw.get("prompt_tokens_details") or {}
        c_det = usage_raw.get("completion_tokens_details") or {}
        usage = TurnUsage(
            prompt_tokens=int(usage_raw.get("prompt_tokens") or 0),
            cached_tokens=int(p_det.get("cached_tokens") or 0),
            completion_tokens=int(usage_raw.get("completion_tokens") or 0),
            reasoning_tokens=int(c_det.get("reasoning_tokens") or 0),
            latency_seconds=elapsed,
            mock=False,
        )
        return content, tool_calls, reasoning, usage


def _read_sse_agent_stream(resp: Any) -> tuple[str, list[dict[str, Any]], str, dict[str, Any]]:
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage_raw: dict[str, Any] = {}
    tc_map: dict[int, dict[str, Any]] = {}

    for raw_line in resp:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line or not line.startswith("data:"):
            continue
        payload_str = line[5:].strip()
        if payload_str == "[DONE]":
            break
        try:
            ev = json.loads(payload_str)
        except json.JSONDecodeError:
            continue
        if ev.get("usage"):
            usage_raw = ev["usage"]
        for choice in ev.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                content_parts.append(str(delta["content"]))
            if delta.get("reasoning"):
                reasoning_parts.append(str(delta["reasoning"]))
            elif delta.get("reasoning_content"):
                reasoning_parts.append(str(delta["reasoning_content"]))
            for tc in delta.get("tool_calls") or []:
                idx = int(tc.get("index", 0))
                entry = tc_map.setdefault(
                    idx,
                    {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                )
                if tc.get("id"):
                    entry["id"] = str(tc["id"])
                fn = tc.get("function") or {}
                if fn.get("name"):
                    entry["function"]["name"] += str(fn["name"])
                if fn.get("arguments"):
                    entry["function"]["arguments"] += str(fn["arguments"])

    tool_calls = [tc_map[k] for k in sorted(tc_map.keys())]
    return "".join(content_parts), tool_calls, "".join(reasoning_parts), usage_raw
