"""LLM provider abstraction and agent tool-use loops.

Providers
- ``anthropic``: Claude via the official Anthropic SDK (default model claude-opus-5-5).
- ``openai_compatible``: any OpenAI-style chat-completions endpoint, e.g. an
  on-premise vLLM / Ollama deployment for institutions that cannot send data
  to a cloud provider.
- ``offline``: no LLM; agents use their deterministic analysis path.

The loop is a manual tool-use loop (not a hosted agent) on purpose: every tool
call is executed inside the bank's perimeter against bank data, logged to the
agent-run trace for audit, and bounded by an iteration limit.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.services.settings_service import get_integration

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    pass


class LLMRefusal(LLMError):
    pass


@dataclass
class ToolDef:
    name: str
    description: str
    input_schema: dict[str, Any]
    strict: bool = False


@dataclass
class AgentOutcome:
    final_input: dict[str, Any] | None = None
    text: str = ""
    trace: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    provider: str = ""


def _short(value: Any, limit: int = 1500) -> Any:
    s = value if isinstance(value, str) else json.dumps(value, default=str)
    return s if len(s) <= limit else s[:limit] + f"... [{len(s) - limit} more chars]"


Executor = Callable[[str, dict[str, Any]], Any]


def _run_tool(executor: Executor, name: str, args: dict[str, Any], trace: list) -> tuple[str, bool]:
    started = time.perf_counter()
    try:
        result = executor(name, args or {})
        text = result if isinstance(result, str) else json.dumps(result, default=str)
        ok = True
    except Exception as exc:  # noqa: BLE001 - errors go back to the model as tool errors
        log.warning("Tool %s failed: %s", name, exc)
        text, ok = f"Error: {exc}", False
    trace.append({"type": "tool_call", "tool": name, "input": args, "ok": ok, "output": _short(text),
                  "ms": int((time.perf_counter() - started) * 1000)})
    return text, ok


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, base_url: str | None = None, timeout: float = 300):
        import anthropic

        self._anthropic = anthropic
        kwargs: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": 3}
        if base_url:
            kwargs["base_url"] = base_url
        self.client = anthropic.Anthropic(**kwargs)

    def _create(self, use_fallbacks: bool, **kwargs):
        if use_fallbacks:
            return self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        return self.client.messages.create(**kwargs)

    def run_agent(self, *, system: str, user_message: str, tools: list[ToolDef], executor: Executor,
                  final_tool: str | None, model: str, effort: str | None = "medium", max_tokens: int = 16000,
                  max_iterations: int = 10, use_fallbacks: bool = True) -> AgentOutcome:
        out = AgentOutcome(model=model, provider=self.name)
        tool_defs = []
        for t in tools:
            d = {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            if t.strict:
                d["strict"] = True
            tool_defs.append(d)
        messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]
        nudged = False
        for iteration in range(max_iterations):
            kwargs: dict[str, Any] = {
                "model": model, "max_tokens": max_tokens, "messages": messages,
                # Stable prefix (tools + system) is cached across iterations and applications.
                "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            }
            if tool_defs:
                kwargs["tools"] = tool_defs
            if effort and effort != "default":
                kwargs["output_config"] = {"effort": effort}
            try:
                resp = self._create(use_fallbacks, **kwargs)
            except self._anthropic.BadRequestError as exc:
                if use_fallbacks and "fallback" in str(exc).lower():
                    use_fallbacks = False  # endpoint without server-side fallbacks (proxy / gateway)
                    resp = self._create(False, **kwargs)
                else:
                    raise LLMError(f"Claude rejected the request: {exc}") from exc
            except self._anthropic.AuthenticationError as exc:
                raise LLMError("Claude authentication failed - check the API key in Admin > Integrations") from exc
            except self._anthropic.RateLimitError as exc:
                raise LLMError("Claude rate limit reached - retry later") from exc
            except self._anthropic.APIStatusError as exc:
                raise LLMError(f"Claude API error {exc.status_code}: {exc.message}") from exc
            except self._anthropic.APIConnectionError as exc:
                raise LLMError(f"Cannot reach Claude API: {exc}") from exc

            usage = resp.usage
            out.input_tokens += (usage.input_tokens or 0) + (getattr(usage, "cache_read_input_tokens", 0) or 0) + \
                (getattr(usage, "cache_creation_input_tokens", 0) or 0)
            out.output_tokens += usage.output_tokens or 0
            out.model = resp.model or model
            if resp.stop_reason == "refusal":
                details = getattr(resp, "stop_details", None)
                raise LLMRefusal(f"Model declined the request ({getattr(details, 'category', None) or 'unspecified'})")
            if resp.stop_reason == "max_tokens":
                raise LLMError("Model output hit max_tokens; raise the agent's max_tokens setting")

            text = "".join(b.text for b in resp.content if b.type == "text")
            if text.strip():
                out.text = text
                out.trace.append({"type": "assistant_text", "iteration": iteration, "text": _short(text, 3000)})
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "pause_turn":
                continue
            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            if not tool_uses:
                if final_tool and out.final_input is None and not nudged:
                    nudged = True
                    messages.append({"role": "user", "content": f"Please finish by calling the {final_tool} tool."})
                    continue
                break
            results = []
            for tu in tool_uses:
                if tu.name == final_tool:
                    out.final_input = dict(tu.input)
                    out.trace.append({"type": "final", "tool": tu.name, "input": _short(tu.input, 4000)})
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "content": "Recorded."})
                else:
                    text_result, ok = _run_tool(executor, tu.name, dict(tu.input), out.trace)
                    results.append({"type": "tool_result", "tool_use_id": tu.id, "content": text_result,
                                    **({} if ok else {"is_error": True})})
            messages.append({"role": "user", "content": results})
            if out.final_input is not None:
                break
        return out

    def test(self, model: str) -> str:
        resp = self.client.messages.create(model=model, max_tokens=256, output_config={"effort": "low"},
                                           messages=[{"role": "user", "content": "Reply with the single word: OK"}])
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return f"Connected to {resp.model}: {text[:60]}"


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str = "", timeout: float = 300):
        if not base_url:
            raise LLMError("Base URL is required for the OpenAI-compatible provider")
        self.base_url = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.timeout = timeout

    def _post(self, body: dict) -> dict:
        try:
            resp = httpx.post(f"{self.base_url}/chat/completions", json=body, headers=self.headers, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM endpoint error: {exc}") from exc

    def run_agent(self, *, system: str, user_message: str, tools: list[ToolDef], executor: Executor,
                  final_tool: str | None, model: str, effort: str | None = None, max_tokens: int = 8000,
                  max_iterations: int = 10, use_fallbacks: bool = False) -> AgentOutcome:
        out = AgentOutcome(model=model, provider=self.name)
        fn_tools = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                      "parameters": t.input_schema}} for t in tools]
        messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": user_message}]
        for _ in range(max_iterations):
            body: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens}
            if fn_tools:
                body["tools"] = fn_tools
            data = self._post(body)
            usage = data.get("usage") or {}
            out.input_tokens += usage.get("prompt_tokens", 0)
            out.output_tokens += usage.get("completion_tokens", 0)
            msg = data["choices"][0]["message"]
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            if msg.get("content"):
                out.text = msg["content"]
            calls = msg.get("tool_calls") or []
            if not calls:
                break
            for call in calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                if name == final_tool:
                    out.final_input = args
                    content = "Recorded."
                else:
                    content, _ = _run_tool(executor, name, args, out.trace)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
            if out.final_input is not None:
                break
        return out

    def test(self, model: str) -> str:
        data = self._post({"model": model, "max_tokens": 16,
                           "messages": [{"role": "user", "content": "Reply with the single word: OK"}]})
        return f"Connected: {data['choices'][0]['message'].get('content', '')[:60]}"


def get_provider(db: Session):
    """Returns (provider | None, default_model). None means deterministic mode."""
    integ = get_integration(db, "llm")
    cfg, secrets = integ["config"], integ["secrets"]
    provider = cfg.get("provider", "offline")
    if not integ["enabled"] or provider == "offline":
        return None, cfg.get("default_model")
    timeout = float(cfg.get("timeout_seconds") or 300)
    if provider == "anthropic":
        if not secrets.get("api_key"):
            return None, cfg.get("default_model")
        return AnthropicProvider(secrets["api_key"], cfg.get("base_url") or None, timeout), cfg.get("default_model")
    if provider == "openai_compatible":
        return OpenAICompatibleProvider(cfg.get("base_url", ""), secrets.get("api_key", ""), timeout), \
            cfg.get("default_model")
    return None, cfg.get("default_model")
