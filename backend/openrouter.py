import os
import json
from pathlib import Path
from typing import Any

import httpx


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
ROOT_ENV_PATH = Path(__file__).parent.parent / ".env"


class OpenRouterError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def get_openrouter_api_key() -> str | None:
    key = os.getenv("OPENROUTER_API_KEY")
    if key:
        return key
    if not ROOT_ENV_PATH.is_file():
        return None

    for line in ROOT_ENV_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("OPENROUTER_API_KEY="):
            key = stripped.split("=", 1)[1].strip().strip("\"'")
            return key or None
    return None


class OpenRouterService:
    def __init__(
        self,
        model: str,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.client = client

    def ask(self, prompt: str) -> str:
        api_key = get_openrouter_api_key()
        if not api_key:
            raise OpenRouterError(
                503,
                "OpenRouter is not configured",
            )

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            if self.client is not None:
                response = self.client.post(
                    OPENROUTER_URL,
                    headers=headers,
                    json=payload,
                )
            else:
                with httpx.Client(
                    timeout=httpx.Timeout(self.timeout_seconds)
                ) as client:
                    response = client.post(
                        OPENROUTER_URL,
                        headers=headers,
                        json=payload,
                    )
        except httpx.TimeoutException as error:
            raise OpenRouterError(
                504,
                "OpenRouter request timed out",
            ) from error
        except httpx.HTTPError as error:
            raise OpenRouterError(
                502,
                "OpenRouter is unavailable",
            ) from error

        if response.is_error:
            raise OpenRouterError(
                502,
                "OpenRouter rejected the request",
            )

        try:
            data: dict[str, Any] = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise OpenRouterError(
                502,
                "OpenRouter returned an invalid response",
            ) from error
        if not isinstance(content, str) or not content.strip():
            raise OpenRouterError(
                502,
                "OpenRouter returned an invalid response",
            )
        return content.strip()

    def ask_structured(
        self,
        messages: list[dict[str, str]],
        response_schema: dict[str, Any],
    ) -> dict[str, Any]:
        api_key = get_openrouter_api_key()
        if not api_key:
            raise OpenRouterError(503, "OpenRouter is not configured")

        payload = {
            "model": self.model,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "kanban_chat_response",
                    "strict": True,
                    "schema": response_schema,
                },
            },
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            if self.client is not None:
                response = self.client.post(
                    OPENROUTER_URL,
                    headers=headers,
                    json=payload,
                )
            else:
                with httpx.Client(
                    timeout=httpx.Timeout(self.timeout_seconds)
                ) as client:
                    response = client.post(
                        OPENROUTER_URL,
                        headers=headers,
                        json=payload,
                    )
        except httpx.TimeoutException as error:
            raise OpenRouterError(504, "OpenRouter request timed out") from error
        except httpx.HTTPError as error:
            raise OpenRouterError(502, "OpenRouter is unavailable") from error

        if response.is_error:
            raise OpenRouterError(502, "OpenRouter rejected the request")

        try:
            data: dict[str, Any] = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise OpenRouterError(
                502,
                "OpenRouter returned an invalid response",
            ) from error

        if isinstance(content, dict):
            return content
        if not isinstance(content, str):
            raise OpenRouterError(502, "OpenRouter returned an invalid response")
        try:
            parsed = json.loads(content)
        except (ValueError, TypeError) as error:
            raise OpenRouterError(
                502,
                "OpenRouter returned malformed structured output",
            ) from error
        if not isinstance(parsed, dict):
            raise OpenRouterError(
                502,
                "OpenRouter returned malformed structured output",
            )
        return parsed
