"""How a chat request looks at each provider.

The app speaks the format of Chat Completions. OpenAI (Responses API) and Anthropic (Messages API)
have formats of their own, so requests and answers are translated here. What such a provider
returned is kept in the message as `native`, and goes back to it unchanged: it holds the thoughts of
the model, which the provider wants to see again together with the tool calls.
"""

from __future__ import annotations

import json
from typing import Any

ANTHROPIC_VERSION = "2026-10-21"
# Has to be sent. The thoughts of the model count as well.
_ANTHROPIC_MAX_TOKENS = 16000

# These accept no other values than their own.
_FIXED_SAMPLING = frozenset({"anthropic", "kimi"})

PATHS = {"openai": "/responses", "anthropic": "/messages"}


class ProtocolError(ValueError):
    """The provider answered, but without a usable message."""


class RefusedError(ProtocolError):
    """The model does not want to work with this text."""


def auth_headers(provider: str, api_key: str | None) -> dict[str, str]:
    if provider == "anthropic":
        headers = {"anthropic-version": ANTHROPIC_VERSION}
        return headers | {"x-api-key": api_key} if api_key else headers
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def request_body(
    provider: str,
    model: str,
    messages: list[dict[str, Any]],
    *,
    json_mode: bool,
    temperature: float | None,
    top_p: float | None,
    max_tokens: int | None,
    tools: list[dict[str, Any]] | None,
    tool_choice: str | None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"model": model}
    if provider not in _FIXED_SAMPLING:
        body |= {"temperature": temperature, "top_p": top_p}
    if provider == "openai":
        # Notes are not to be stored there.
        body |= {"input": _responses_input(messages), "store": False}
        body["max_output_tokens"] = max_tokens
        if json_mode:
            body["text"] = {"format": {"type": "json_object"}}
        if tools:
            body |= {"tools": [_responses_tool(tool) for tool in tools], "tool_choice": tool_choice}
    elif provider == "anthropic":
        # There is no JSON mode. The prompts ask for JSON themselves.
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        body |= {"system": system or None, "messages": _anthropic_messages(messages)}
        body["max_tokens"] = max_tokens or _ANTHROPIC_MAX_TOKENS
        if tools:
            body["tools"] = [_anthropic_tool(tool) for tool in tools]
            body["tool_choice"] = {"type": tool_choice} if tool_choice else None
    else:
        body["messages"] = [
            {k: v for k, v in m.items() if k not in ("native", "cut")} for m in messages
        ]
        body["max_completion_tokens" if provider == "kimi" else "max_tokens"] = max_tokens
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if provider == "openrouter":
            # It would leave out the middle of a long prompt for small models, without saying so.
            body["plugins"] = [{"id": "context-compression", "enabled": False}]
        if tools:
            # Zhipu knows no other choice than "auto".
            choice = None if provider == "zhipu" else tool_choice
            body |= {"tools": tools, "tool_choice": choice}
    return {key: value for key, value in body.items() if value is not None}


def without_json_mode(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key not in ("response_format", "text")}


def read_message(provider: str, data: dict[str, Any]) -> dict[str, Any]:
    """The answer as a message of Chat Completions. `cut` tells that the model could not finish it."""
    if provider == "openai":
        return _read_responses(data)
    if provider == "anthropic":
        return _read_anthropic(data)
    choice = data["choices"][0]
    message = choice["message"]
    if not isinstance(message, dict):
        raise TypeError("message is not an object")
    if choice.get("finish_reason") in ("content_filter", "sensitive"):
        raise RefusedError("模型出于安全策略拒绝回答")
    return message | {"cut": True} if choice.get("finish_reason") == "length" else message


def _native(provider: str, message: dict[str, Any]) -> list[dict[str, Any]] | None:
    """What this provider returned. The model in use may have changed since."""
    native = message.get("native") or {}
    return native.get("items") if native.get("provider") == provider else None


def _citation(url: Any, title: Any, excerpt: Any = "") -> dict[str, Any]:
    found = {"url": url, "title": title, "content": excerpt}
    return {"type": "url_citation", "url_citation": found}


def _call(call_id: Any, name: Any, arguments: Any) -> dict[str, Any]:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


# --- OpenAI: Responses API ---------------------------------------------------


def _responses_tool(tool: dict[str, Any]) -> dict[str, Any]:
    if tool.get("type") != "function":
        return tool
    # Strict is the default there, and would need every parameter to be required.
    return {"type": "function", "strict": False, **tool["function"]}


def _responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for message in messages:
        if message["role"] == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": message["tool_call_id"],
                    "output": message["content"],
                }
            )
        elif native := _native("openai", message):
            items.extend(native)
        else:
            if message.get("content"):
                items.append({"role": message["role"], "content": message["content"]})
            for call in message.get("tool_calls") or []:
                items.append({"type": "function_call", "call_id": call["id"], **call["function"]})
    return items


def _read_responses(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("status") == "failed":
        raise ProtocolError(str((data.get("error") or {}).get("message") or "failed"))
    if (data.get("incomplete_details") or {}).get("reason") == "content_filter":
        raise RefusedError("模型出于安全策略拒绝回答")
    text: list[str] = []
    calls: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    items = data["output"]
    for item in items:
        if item.get("type") == "function_call":
            calls.append(_call(item.get("call_id"), item.get("name"), item.get("arguments")))
        elif item.get("type") == "message":
            for part in item.get("content") or []:
                text.append(part.get("text") or part.get("refusal") or "")
                for note in part.get("annotations") or []:
                    if note.get("type") == "url_citation":
                        citations.append(_citation(note.get("url"), note.get("title")))
    return {
        "role": "assistant",
        "content": "".join(text),
        "tool_calls": calls,
        "annotations": citations,
        "native": {"provider": "openai", "items": items},
        "cut": data.get("status") == "incomplete",
    }


# --- Anthropic: Messages API -------------------------------------------------


def _anthropic_tool(tool: dict[str, Any]) -> dict[str, Any]:
    if tool.get("type") != "function":
        return tool
    function = tool["function"]
    return {
        "name": function["name"],
        "description": function.get("description", ""),
        "input_schema": function["parameters"],
    }


def _anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    turns: list[dict[str, Any]] = []
    for message in messages:
        role = message["role"]
        blocks: list[dict[str, Any]] = []
        if role == "system":
            continue
        if role == "tool":
            role = "user"
            blocks.append(
                {
                    "type": "tool_result",
                    "tool_use_id": message["tool_call_id"],
                    "content": message["content"],
                }
            )
        elif native := _native("anthropic", message):
            blocks.extend(native)
        else:
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            for call in message.get("tool_calls") or []:
                function = call["function"]
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": function["name"],
                        "input": json.loads(function["arguments"]),
                    }
                )
        # The results of all calls of a turn have to come in one message.
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"].extend(blocks)
        elif blocks:
            turns.append({"role": role, "content": blocks})
    return turns


def _read_anthropic(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("stop_reason") == "refusal":
        raise RefusedError("模型出于安全策略拒绝回答")
    text: list[str] = []
    calls: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    blocks = data["content"]
    for block in blocks:
        kind = block.get("type")
        if kind == "text":
            text.append(block.get("text") or "")
            for note in block.get("citations") or []:
                citations.append(
                    _citation(note.get("url"), note.get("title"), note.get("cited_text"))
                )
        # A call that was cut off is not complete.
        elif kind == "tool_use" and data.get("stop_reason") == "tool_use":
            calls.append(_call(block.get("id"), block.get("name"), block.get("input")))
        # An error is an object in place of the list.
        elif kind == "web_search_tool_result" and isinstance(block.get("content"), list):
            results += [_citation(page.get("url"), page.get("title")) for page in block["content"]]
    return {
        "role": "assistant",
        "content": "".join(text),
        "tool_calls": calls,
        "annotations": citations or results,
        "native": {"provider": "anthropic", "items": blocks},
        "cut": data.get("stop_reason") in ("max_tokens", "model_context_window_exceeded"),
    }
