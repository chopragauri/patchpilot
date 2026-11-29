from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar, cast

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class TransientError(Exception):
    """A provider or network failure that is worth retrying."""


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


class LLMClient(Protocol):
    async def complete(
        self,
        *,
        schema_name: str,
        schema: type[T],
        system: str,
        user: str,
    ) -> tuple[T, Usage]: ...


class ScriptedLLM:
    """Fixture model. It replays prepared structured outputs and is not an eval score."""

    def __init__(self, turns: list[dict[str, Any]]) -> None:
        self.turns = turns
        self.calls = 0

    async def complete(
        self,
        *,
        schema_name: str,
        schema: type[T],
        system: str,
        user: str,
    ) -> tuple[T, Usage]:
        del system, user
        if self.calls >= len(self.turns):
            raise RuntimeError(f"scripted model has no turn left for {schema_name}")
        turn = self.turns[self.calls]
        self.calls += 1
        if turn.get("schema") != schema_name:
            raise RuntimeError(
                f"expected scripted schema {turn.get('schema')} but node asked for {schema_name}"
            )
        parsed = schema.model_validate(turn["data"])
        return parsed, Usage(input_tokens=12, output_tokens=24)


class LangChainLLM:
    """Provider-agnostic adapter. Model and provider names come from the caller."""

    def __init__(self, provider: str, model: str, api_key: str) -> None:
        from langchain.chat_models import init_chat_model

        self.model = init_chat_model(model, model_provider=provider, api_key=api_key)

    async def complete(
        self,
        *,
        schema_name: str,
        schema: type[T],
        system: str,
        user: str,
    ) -> tuple[T, Usage]:
        del schema_name

        async def call() -> tuple[T, Usage]:
            structured = self.model.with_structured_output(schema, include_raw=True)
            result = await structured.ainvoke(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ]
            )
            return _parse_structured(result, schema)

        return cast(tuple[T, Usage], await retry(call))


def build_llm(provider: str, model: str, api_key: str) -> LangChainLLM:
    if not provider or not model or not api_key:
        raise RuntimeError("LLM_PROVIDER, LLM_MODEL, and LLM_API_KEY are required")
    return LangChainLLM(provider, model, api_key)


async def retry(operation: Any, attempts: int = 3) -> Any:
    delay = 0.05
    for attempt in range(attempts):
        try:
            return await operation()
        except TransientError:
            if attempt == attempts - 1:
                raise
            await asyncio.sleep(delay)
            delay *= 2
    raise RuntimeError("retry fell through")


def _parse_structured(result: Any, schema: type[T]) -> tuple[T, Usage]:  # noqa: UP047
    if isinstance(result, schema):
        return result, Usage()
    if isinstance(result, dict):
        parsed = result.get("parsed")
        raw = result.get("raw")
        usage_meta = getattr(raw, "usage_metadata", None) or {}
        usage = Usage(
            input_tokens=int(usage_meta.get("input_tokens") or 0),
            output_tokens=int(usage_meta.get("output_tokens") or 0),
        )
        if isinstance(parsed, schema):
            return parsed, usage
        if isinstance(parsed, dict):
            return schema.model_validate(parsed), usage
    raise RuntimeError("model response did not match the requested schema")
