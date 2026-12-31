from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import HTTPException

from app.config import settings


@dataclass
class ProviderResult:
    content: str
    model: str
    provider: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    is_mock: bool = False


ALLOWED_AI_PROVIDERS = frozenset(
    {"mock", "disabled", "openai_compatible", "lm_studio"}
)


def get_effective_provider() -> str:
    return (settings.AI_PROVIDER or "disabled").strip().lower()


async def call_chat_completion(
    *,
    system_prompt: str,
    user_message: str,
    context_payload: dict[str, Any] | None = None,
) -> ProviderResult:
    """Call the configured AI provider safely without logging secrets or PII."""
    provider = get_effective_provider()

    if provider == "disabled":
        raise HTTPException(
            status_code=503,
            detail="AI assistant is currently disabled by configuration.",
        )

    if provider == "mock":
        summary = (
            context_payload.get("summary")
            if isinstance(context_payload, dict) and context_payload.get("summary")
            else "Mock AI response: request processed safely."
        )
        return ProviderResult(
            content=str(summary),
            model=settings.AI_MODEL or "mock-local",
            provider="mock",
            prompt_tokens=max(1, len(user_message) // 4),
            completion_tokens=max(1, len(str(summary)) // 4),
            total_tokens=(
                max(1, len(user_message) // 4) + max(1, len(str(summary)) // 4)
            ),
            is_mock=True,
        )

    if provider not in {"openai_compatible", "lm_studio"}:
        raise HTTPException(
            status_code=503,
            detail=f"Unsupported AI_PROVIDER '{provider}'.",
        )

    base_url = settings.AI_BASE_URL.rstrip("/")
    model = settings.AI_MODEL.strip()
    if not base_url or not model:
        raise HTTPException(
            status_code=503,
            detail="AI_BASE_URL and AI_MODEL must be configured for live AI.",
        )

    headers = {"Content-Type": "application/json"}
    if settings.AI_API_KEY:
        headers["Authorization"] = f"Bearer {settings.AI_API_KEY}"

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": 0.2,
    }

    try:
        async with httpx.AsyncClient(
            timeout=float(settings.AI_TIMEOUT_SECONDS)
        ) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=body,
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504,
            detail="AI provider request timed out.",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503,
            detail="AI provider is currently unavailable.",
        ) from exc

    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"AI provider returned HTTP {resp.status_code}.",
        )

    data = resp.json()
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise HTTPException(
            status_code=502,
            detail="AI provider returned an invalid response structure.",
        )
    message = choices[0].get("message") or {}
    content = str(message.get("content") or "").strip()
    usage = data.get("usage") or {}

    return ProviderResult(
        content=content,
        model=str(data.get("model") or model),
        provider=provider,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        total_tokens=int(usage.get("total_tokens") or 0),
        is_mock=False,
    )
