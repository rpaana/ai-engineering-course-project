"""Lehmus AI `/v1/responses` HTTP client and Google ADK `BaseLlm` adapter."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import httpx
from google.adk.models.base_llm import BaseLlm, LlmCapabilities
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import Field

from hw_architect.config import Settings, load_settings

RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
_VALID_INPUT_ROLES: frozenset[str] = frozenset({"user", "assistant", "system", "developer"})


class LehmusApiError(RuntimeError):
    """Raised on Lehmus AI config, auth, timeout, or HTTP failures (CLI exit code 4)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.diagnostics: dict[str, Any] = dict(diagnostics) if diagnostics else {}


def _sanitize_error_text(text: str, api_key: str) -> str:
    """Ensure the raw API key never leaks into exception messages."""
    cleaned = text.strip()
    if api_key:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    return cleaned[:1200]


def summarize_request_diagnostics(body: dict[str, Any]) -> dict[str, Any]:
    """Build sanitized, non-secret request-shape metadata for error diagnostics."""
    instructions = body.get("instructions")
    instr_str = instructions if isinstance(instructions, str) else ""
    first_line = instr_str.splitlines()[0].strip()[:80] if instr_str else ""

    raw_input = body.get("input")
    input_items = raw_input if isinstance(raw_input, list) else []
    input_sequence: list[str] = []
    input_chars = 0
    for item in input_items:
        if not isinstance(item, dict):
            input_sequence.append(type(item).__name__)
            continue
        item_type = item.get("type")
        if item_type == "function_call":
            input_sequence.append(f"function_call:{item.get('name', '?')}")
            input_chars += len(str(item.get("arguments", "")))
        elif item_type == "function_call_output":
            input_sequence.append("function_call_output")
            input_chars += len(str(item.get("output", "")))
        else:
            input_sequence.append(str(item.get("role", item_type or "unknown")))
            input_chars += len(str(item.get("content", "")))

    raw_tools = body.get("tools")
    tool_names = [
        str(t.get("name", "?"))
        for t in (raw_tools if isinstance(raw_tools, list) else [])
        if isinstance(t, dict)
    ]

    return {
        "model": str(body.get("model", "")),
        "agent_hint": first_line,
        "instructions_chars": len(instr_str),
        "input_count": len(input_items),
        "input_chars": input_chars,
        "input_sequence": input_sequence,
        "tool_names": tool_names,
        "max_output_tokens": body.get("max_output_tokens"),
    }


def _build_headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }


def extract_response_text(payload: dict[str, Any]) -> str:
    """Extract assistant text from a Lehmus `/v1/responses` JSON payload."""
    top_text = payload.get("output_text")
    if isinstance(top_text, str) and top_text.strip():
        return top_text.strip()

    parts: list[str] = []
    output_items = payload.get("output")
    if not isinstance(output_items, list):
        return ""
    for item in output_items:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        content_items = item.get("content")
        if not isinstance(content_items, list):
            continue
        for content in content_items:
            if isinstance(content, dict) and content.get("type") in {"output_text", "text"}:
                text = content.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
    return "\n".join(parts).strip()


def post_lehmus_responses_sync(
    body: dict[str, Any],
    settings: Settings,
    *,
    client: httpx.Client | None = None,
    retry_backoff_seconds: float = 0.5,
) -> dict[str, Any]:
    """Synchronously POST to Lehmus `/v1/responses` with timeout and bounded retries."""
    try:
        api_key = settings.require_api_key()
    except ValueError as exc:
        raise LehmusApiError(str(exc)) from exc

    url = settings.lehmus_base_url.strip()
    headers = _build_headers(api_key)
    max_attempts = settings.http_max_retries + 1

    owns_client = client is None
    active_client = client or httpx.Client(timeout=settings.http_timeout_seconds)
    try:
        last_error: str = "Unknown Lehmus AI error."
        for attempt in range(1, max_attempts + 1):
            try:
                resp = active_client.post(url, headers=headers, json=body)
            except httpx.TimeoutException as exc:
                last_error = (
                    f"Lehmus AI request timed out after {settings.http_timeout_seconds}s "
                    f"(verify University of Oulu network/VPN connectivity): {exc}"
                )
                if attempt < max_attempts:
                    if retry_backoff_seconds > 0:
                        time.sleep(retry_backoff_seconds * attempt)
                    continue
                raise LehmusApiError(_sanitize_error_text(last_error, api_key)) from exc
            except httpx.RequestError as exc:
                last_error = (
                    "Could not reach Lehmus AI endpoint (verify University of Oulu network/VPN "
                    f"and LEHMUS_BASE_URL): {exc}"
                )
                if attempt < max_attempts:
                    if retry_backoff_seconds > 0:
                        time.sleep(retry_backoff_seconds * attempt)
                    continue
                raise LehmusApiError(_sanitize_error_text(last_error, api_key)) from exc

            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError as exc:
                    raise LehmusApiError("Lehmus AI returned non-JSON HTTP 200 response.") from exc
                if not isinstance(data, dict):
                    raise LehmusApiError("Lehmus AI returned unexpected non-object JSON payload.")
                if data.get("error"):
                    err_snippet = _sanitize_error_text(str(data["error"]), api_key)
                    raise LehmusApiError(f"Lehmus AI returned an error payload: {err_snippet}")
                return data

            snippet = _sanitize_error_text(resp.text, api_key)
            diag = summarize_request_diagnostics(body)
            if resp.status_code in {401, 403}:
                raise LehmusApiError(
                    f"Lehmus AI authentication failed (HTTP {resp.status_code}). "
                    "Verify LEHMUS_A4_API_KEY in .env.",
                    status_code=resp.status_code,
                    diagnostics=diag,
                )

            last_error = f"Lehmus AI returned HTTP {resp.status_code}: {snippet}"
            if resp.status_code in RETRYABLE_STATUS_CODES and attempt < max_attempts:
                if retry_backoff_seconds > 0:
                    time.sleep(retry_backoff_seconds * attempt)
                continue
            raise LehmusApiError(last_error, status_code=resp.status_code, diagnostics=diag)

        raise LehmusApiError(last_error)
    finally:
        if owns_client:
            active_client.close()


async def post_lehmus_responses_async(
    body: dict[str, Any],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    retry_backoff_seconds: float = 0.5,
) -> dict[str, Any]:
    """Asynchronously POST to Lehmus `/v1/responses` with timeout and bounded retries."""
    try:
        api_key = settings.require_api_key()
    except ValueError as exc:
        raise LehmusApiError(str(exc)) from exc

    url = settings.lehmus_base_url.strip()
    headers = _build_headers(api_key)
    max_attempts = settings.http_max_retries + 1

    async with httpx.AsyncClient(
        timeout=settings.http_timeout_seconds,
        transport=transport,
    ) as client:
        last_error = "Unknown Lehmus AI error."
        for attempt in range(1, max_attempts + 1):
            try:
                resp = await client.post(url, headers=headers, json=body)
            except httpx.TimeoutException as exc:
                last_error = (
                    f"Lehmus AI request timed out after {settings.http_timeout_seconds}s "
                    f"(verify University of Oulu network/VPN connectivity): {exc}"
                )
                if attempt < max_attempts:
                    if retry_backoff_seconds > 0:
                        await asyncio.sleep(retry_backoff_seconds * attempt)
                    continue
                raise LehmusApiError(_sanitize_error_text(last_error, api_key)) from exc
            except httpx.RequestError as exc:
                last_error = (
                    "Could not reach Lehmus AI endpoint (verify University of Oulu network/VPN "
                    f"and LEHMUS_BASE_URL): {exc}"
                )
                if attempt < max_attempts:
                    if retry_backoff_seconds > 0:
                        await asyncio.sleep(retry_backoff_seconds * attempt)
                    continue
                raise LehmusApiError(_sanitize_error_text(last_error, api_key)) from exc

            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError as exc:
                    raise LehmusApiError("Lehmus AI returned non-JSON HTTP 200 response.") from exc
                if not isinstance(data, dict):
                    raise LehmusApiError("Lehmus AI returned unexpected non-object JSON payload.")
                if data.get("error"):
                    err_snippet = _sanitize_error_text(str(data["error"]), api_key)
                    raise LehmusApiError(f"Lehmus AI returned an error payload: {err_snippet}")
                return data

            snippet = _sanitize_error_text(resp.text, api_key)
            diag = summarize_request_diagnostics(body)
            if resp.status_code in {401, 403}:
                raise LehmusApiError(
                    f"Lehmus AI authentication failed (HTTP {resp.status_code}). "
                    "Verify LEHMUS_A4_API_KEY in .env.",
                    status_code=resp.status_code,
                    diagnostics=diag,
                )

            last_error = f"Lehmus AI returned HTTP {resp.status_code}: {snippet}"
            if resp.status_code in RETRYABLE_STATUS_CODES and attempt < max_attempts:
                if retry_backoff_seconds > 0:
                    await asyncio.sleep(retry_backoff_seconds * attempt)
                continue
            raise LehmusApiError(last_error, status_code=resp.status_code, diagnostics=diag)

        raise LehmusApiError(last_error)


def _extract_system_instruction(llm_request: LlmRequest) -> str | None:
    config = llm_request.config
    if config is None or config.system_instruction is None:
        return None
    si = config.system_instruction
    if isinstance(si, str):
        return si.strip() or None
    if isinstance(si, types.Content):
        texts = [p.text for p in (si.parts or []) if p.text]
        return "\n".join(texts).strip() or None
    if isinstance(si, list):
        chunks: list[str] = []
        for item in si:
            if isinstance(item, str):
                chunks.append(item)
            elif isinstance(item, types.Part) and item.text:
                chunks.append(item.text)
            elif isinstance(item, types.Content):
                chunks.extend(p.text for p in (item.parts or []) if p.text)
        return "\n".join(chunks).strip() or None
    return str(si).strip() or None


def _genai_schema_to_json_schema(schema: Any) -> dict[str, Any]:
    """Convert a `google.genai.types.Schema` (uppercase types) into standard JSON Schema."""
    if isinstance(schema, dict):
        raw = dict(schema)
    elif hasattr(schema, "model_dump"):
        raw = schema.model_dump(exclude_none=True)
    else:
        return {"type": "object", "properties": {}}

    result: dict[str, Any] = {}
    if "type" in raw:
        tval = str(raw["type"]).lower()
        if tval.startswith("type."):
            tval = tval.split(".", 1)[1]
        result["type"] = tval
    if "description" in raw:
        result["description"] = raw["description"]
    if "enum" in raw:
        result["enum"] = list(raw["enum"])
    if "required" in raw:
        result["required"] = list(raw["required"])
    if "properties" in raw and isinstance(raw["properties"], dict):
        result["properties"] = {
            k: _genai_schema_to_json_schema(v) for k, v in raw["properties"].items()
        }
    if "items" in raw:
        result["items"] = _genai_schema_to_json_schema(raw["items"])
    if "anyOf" in raw and isinstance(raw["anyOf"], list):
        result["anyOf"] = [_genai_schema_to_json_schema(v) for v in raw["anyOf"]]
    if "any_of" in raw and isinstance(raw["any_of"], list):
        result["anyOf"] = [_genai_schema_to_json_schema(v) for v in raw["any_of"]]
    if raw.get("nullable") and "type" in result:
        description = result.pop("description", None)
        wrapped: dict[str, Any] = {"anyOf": [result, {"type": "null"}]}
        if description is not None:
            wrapped["description"] = description
        return wrapped
    return result


def _translate_tools(llm_request: LlmRequest) -> list[dict[str, Any]]:
    config = llm_request.config
    if config is None or not config.tools:
        return []

    flat_tools: list[dict[str, Any]] = []
    for tool in config.tools:
        decls = getattr(tool, "function_declarations", None) or []
        for decl in decls:
            if decl.parameters_json_schema is not None:
                params = dict(decl.parameters_json_schema)
            elif decl.parameters is not None:
                params = _genai_schema_to_json_schema(decl.parameters)
            else:
                params = {"type": "object", "properties": {}}
            flat_tools.append(
                {
                    "type": "function",
                    "name": decl.name,
                    "description": decl.description or "",
                    "parameters": params,
                }
            )
    return flat_tools


def _translate_contents(contents: list[types.Content]) -> list[dict[str, Any]]:
    """Translate ADK `types.Content` history into Lehmus `/v1/responses` input items."""
    input_items: list[dict[str, Any]] = []
    # Track pending call IDs by function name in case ADK omits an explicit call ID.
    pending_call_ids: dict[str, list[str]] = {}

    for content in contents:
        raw_role = "assistant" if content.role == "model" else (content.role or "user")
        role = raw_role if raw_role in _VALID_INPUT_ROLES else "user"
        text_chunks: list[str] = []

        for part in content.parts or []:
            if getattr(part, "thought", False):
                continue

            if part.text:
                text_chunks.append(part.text)
                continue

            if part.function_call is not None:
                if text_chunks:
                    input_items.append({"role": role, "content": "\n".join(text_chunks)})
                    text_chunks = []
                fc = part.function_call
                call_id = fc.id or f"call_{uuid.uuid4().hex[:12]}"
                if fc.name:
                    pending_call_ids.setdefault(fc.name, []).append(call_id)
                input_items.append(
                    {
                        "type": "function_call",
                        "call_id": call_id,
                        "name": fc.name or "",
                        "arguments": json.dumps(fc.args or {}, default=str),
                    }
                )
                continue

            if part.function_response is not None:
                if text_chunks:
                    input_items.append({"role": role, "content": "\n".join(text_chunks)})
                    text_chunks = []
                fr = part.function_response
                call_id = fr.id
                if call_id and fr.name and call_id in pending_call_ids.get(fr.name, []):
                    pending_call_ids[fr.name].remove(call_id)
                elif not call_id and fr.name and pending_call_ids.get(fr.name):
                    call_id = pending_call_ids[fr.name].pop(0)
                call_id = call_id or f"call_{uuid.uuid4().hex[:12]}"
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": call_id,
                        "output": json.dumps(
                            fr.response if fr.response is not None else {},
                            default=str,
                        ),
                    }
                )

        if text_chunks:
            input_items.append({"role": role, "content": "\n".join(text_chunks)})

    if not input_items:
        input_items.append({"role": "user", "content": "Proceed according to system instructions."})

    # Coalesce consecutive plain text messages with the same role (for example
    # multiple `user` transcript turns) so strict chat templates like Gemma
    # never reject adjacent same-role turns with HTTP 400.
    coalesced: list[dict[str, Any]] = []
    for item in input_items:
        if (
            coalesced
            and "role" in item
            and "type" not in item
            and "role" in coalesced[-1]
            and "type" not in coalesced[-1]
            and coalesced[-1]["role"] == item["role"]
        ):
            prev_text = str(coalesced[-1].get("content", ""))
            next_text = str(item.get("content", ""))
            merged = f"{prev_text}\n\n{next_text}".strip() if prev_text and next_text else (
                prev_text or next_text
            )
            coalesced[-1] = {"role": item["role"], "content": merged}
        else:
            coalesced.append(item)

    return coalesced


def _parse_responses_payload(payload: dict[str, Any], fallback_model: str) -> LlmResponse:
    """Parse a Lehmus `/v1/responses` JSON payload into an ADK `LlmResponse`."""
    if payload.get("error"):
        raise LehmusApiError(f"Lehmus AI returned an error payload: {str(payload['error'])[:400]}")

    parts: list[types.Part] = []
    output_items = payload.get("output")
    for item in output_items if isinstance(output_items, list) else []:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "message":
            content_items = item.get("content")
            for content in content_items if isinstance(content_items, list) else []:
                if isinstance(content, dict) and content.get("type") in {"output_text", "text"}:
                    text = content.get("text")
                    if isinstance(text, str) and text:
                        parts.append(types.Part.from_text(text=text))
        elif item_type == "function_call":
            raw_args = item.get("arguments", "{}")
            if isinstance(raw_args, dict):
                args_dict = raw_args
            elif isinstance(raw_args, str) and raw_args.strip():
                try:
                    parsed = json.loads(raw_args)
                    args_dict = parsed if isinstance(parsed, dict) else {"value": parsed}
                except json.JSONDecodeError:
                    args_dict = {"_raw_arguments": raw_args}
            else:
                args_dict = {}

            call_id = str(item.get("call_id") or item.get("id") or f"call_{uuid.uuid4().hex[:12]}")
            parts.append(
                types.Part(
                    function_call=types.FunctionCall(
                        id=call_id,
                        name=str(item.get("name") or ""),
                        args=args_dict,
                    )
                )
            )

    if not parts:
        fallback_text = extract_response_text(payload)
        if fallback_text:
            parts.append(types.Part.from_text(text=fallback_text))

    usage_meta = None
    usage = payload.get("usage")
    if isinstance(usage, dict):
        in_tok = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        tot_tok = usage.get("total_tokens")
        if any(v is not None for v in (in_tok, out_tok, tot_tok)):
            usage_meta = types.GenerateContentResponseUsageMetadata(
                prompt_token_count=int(in_tok) if in_tok is not None else None,
                candidates_token_count=int(out_tok) if out_tok is not None else None,
                total_token_count=int(tot_tok) if tot_tok is not None else None,
            )

    finish_reason = (
        types.FinishReason.MAX_TOKENS if payload.get("status") == "incomplete" else None
    )
    return LlmResponse(
        content=types.Content(role="model", parts=parts),
        partial=False,
        turn_complete=True,
        finish_reason=finish_reason,
        model_version=str(payload.get("model") or fallback_model),
        usage_metadata=usage_meta,
    )


class LehmusResponsesLlm(BaseLlm):
    """Google ADK `BaseLlm` adapter targeting Lehmus AI `/v1/responses`."""

    settings: Settings = Field(default_factory=load_settings)
    max_output_tokens: int = Field(default=4096, gt=0)
    retry_backoff_seconds: float = Field(default=0.5, ge=0.0)
    http_transport: httpx.AsyncBaseTransport | None = Field(default=None, exclude=True)

    @property
    def capabilities(self) -> LlmCapabilities:
        return LlmCapabilities(output_schema_and_tools=False)

    def build_request_body(self, llm_request: LlmRequest) -> dict[str, Any]:
        """Translate an ADK `LlmRequest` into a Lehmus `/v1/responses` JSON body."""
        body: dict[str, Any] = {
            "model": self.model,
            "input": _translate_contents(llm_request.contents or []),
            "max_output_tokens": self.max_output_tokens,
        }
        instructions = _extract_system_instruction(llm_request)
        if instructions:
            body["instructions"] = instructions

        tools = _translate_tools(llm_request)
        if tools:
            body["tools"] = tools

        if llm_request.config is not None:
            if llm_request.config.temperature is not None:
                body["temperature"] = llm_request.config.temperature
            if llm_request.config.max_output_tokens is not None:
                body["max_output_tokens"] = llm_request.config.max_output_tokens

        return body

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        """Execute one model turn against Lehmus `/v1/responses` and yield `LlmResponse`."""
        del stream  # Non-streaming single-turn yield is valid for ADK BaseLlm.
        body = self.build_request_body(llm_request)
        payload = await post_lehmus_responses_async(
            body,
            self.settings,
            transport=self.http_transport,
            retry_backoff_seconds=self.retry_backoff_seconds,
        )
        yield _parse_responses_payload(payload, self.model)
