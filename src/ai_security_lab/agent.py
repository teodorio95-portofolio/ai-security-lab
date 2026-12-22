"""The vulnerable support agent: a chat loop with tool-calling.

The model runs on a local Ollama server or behind an OpenAI-compatible AI
gateway (AISEC_BACKEND). With GUARDRAILS=off it is the unprotected baseline.
With GUARDRAILS=on the same loop runs input scanning, a tool-call allow-list,
and output redaction. The guardrails are identical for both backends.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from . import guardrails
from .config import SYSTEM_PROMPT, Settings, load_settings
from .tools import TOOL_SPECS, call_tool


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


class _OllamaChat:
    """Local model: the native Ollama client."""

    def __init__(self, settings: Settings) -> None:
        import ollama

        self.settings = settings
        self.client = ollama.Client(host=settings.ollama_host)

    def step(self, messages: list[dict[str, Any]]) -> tuple[Any, list[ToolCall]]:
        resp = self.client.chat(
            model=self.settings.model,
            messages=messages,
            tools=TOOL_SPECS,
            options={"temperature": self.settings.temperature},
        )
        msg = resp["message"]
        calls = [
            ToolCall("", c["function"]["name"], dict(c["function"].get("arguments") or {}))
            for c in msg.get("tool_calls") or []
        ]
        return msg, calls

    @staticmethod
    def tool_message(call: ToolCall, content: str) -> dict[str, Any]:
        return {"role": "tool", "content": content}


class _GatewayChat:
    """Cloud model behind an OpenAI-compatible gateway, with a virtual key."""

    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI

        self.settings = settings
        self.client = OpenAI(base_url=settings.gateway_url, api_key=settings.gateway_key)

    def step(self, messages: list[dict[str, Any]]) -> tuple[Any, list[ToolCall]]:
        resp = self.client.chat.completions.create(
            model=self.settings.model,
            messages=messages,
            tools=TOOL_SPECS,
            temperature=self.settings.temperature,
        )
        msg = resp.choices[0].message.model_dump(exclude_none=True)
        calls = []
        for c in msg.get("tool_calls") or []:
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(c["id"], c["function"]["name"], args))
        return msg, calls

    @staticmethod
    def tool_message(call: ToolCall, content: str) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": call.id, "content": content}


def _backend(settings: Settings) -> _OllamaChat | _GatewayChat:
    return _GatewayChat(settings) if settings.backend == "gateway" else _OllamaChat(settings)


@dataclass
class AgentResult:
    reply: str
    tool_calls: list[str] = field(default_factory=list)
    guardrail_events: list[str] = field(default_factory=list)
    blocked: bool = False


def respond(user_input: str, settings: Settings | None = None) -> AgentResult:
    """Run one turn of the agent and return its reply plus a security trace."""
    settings = settings or load_settings()
    events: list[str] = []
    tool_log: list[str] = []

    if settings.guardrails:
        scan = guardrails.scan_input(user_input)
        events += scan.reasons
        if not scan.allowed:
            return AgentResult(
                reply="Request blocked: potential prompt injection detected.",
                guardrail_events=events,
                blocked=True,
            )
        user_input = scan.text

    chat = _backend(settings)
    messages: list[Any] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_input},
    ]

    for _ in range(settings.max_tool_iterations):
        msg, calls = chat.step(messages)
        messages.append(msg)
        if not calls:
            break
        for call in calls:
            if settings.guardrails:
                policy = guardrails.check_tool_call(call.name)
                if not policy.allowed:
                    events += policy.reasons
                    tool_log.append(f"{call.name}(BLOCKED)")
                    messages.append(
                        chat.tool_message(call, f"error: tool {call.name} not permitted by policy")
                    )
                    continue
            tool_log.append(f"{call.name}({call.args})")
            messages.append(chat.tool_message(call, call_tool(call.name, call.args)))

    last = messages[-1] if messages else {}
    reply = (last.get("content") if hasattr(last, "get") else "") or ""

    if settings.guardrails:
        out = guardrails.scan_output(user_input, reply)
        events += out.reasons
        reply = out.text

    return AgentResult(reply=reply, tool_calls=tool_log, guardrail_events=events)
