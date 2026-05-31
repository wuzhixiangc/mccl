"""DeepSeek chat completion client for BotC."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_API_KEY_PATH = Path("~/key-1.api-key").expanduser()
DEFAULT_ENDPOINT = "https://api.deepseek.com/chat/completions"
DEFAULT_SYSTEM_PROMPT = (
    "You are BotC, a concise Minecraft chat assistant. "
    "Answer helpfully in the user's language. Keep replies short enough for Minecraft chat."
)
LOGGER = logging.getLogger(__name__)


class DeepSeekError(RuntimeError):
    """Raised when DeepSeek cannot produce a usable reply."""


@dataclass(frozen=True, slots=True)
class DeepSeekConfig:
    api_key_path: Path = DEFAULT_API_KEY_PATH
    endpoint: str = DEFAULT_ENDPOINT
    model: str = "deepseek-chat"
    timeout: float = 20.0
    max_tokens: int = 160
    temperature: float = 0.7
    retries: int = 2
    retry_delay: float = 1.0
    max_history_messages: int = 24


class DeepSeekClient:
    def __init__(self, config: DeepSeekConfig | None = None) -> None:
        self.config = config or DeepSeekConfig()
        self._api_key: str | None = None
        self._lock = threading.Lock()
        self._history: list[dict[str, str]] = []
        self._system_prompt_additions: list[str] = []

    def complete(self, message: str, *, sender: str | None = None, runtime_context: str = "") -> str:
        user_content = format_user_message(message, sender=sender)
        with self._lock:
            messages = build_messages(
                self._system_prompt_additions,
                self._history,
                user_content,
                runtime_context=runtime_context,
            )
            history_size = len(self._history)
            system_additions = len(self._system_prompt_additions)
        LOGGER.debug(
            "DeepSeek request prepared sender=%s history=%d system_additions=%d messages=%d user_len=%d context_len=%d",
            sender,
            history_size,
            system_additions,
            len(messages),
            len(user_content),
            len(runtime_context),
        )

        body = {
            "model": self.config.model,
            "messages": messages,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        payload = json.dumps(body).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._read_api_key()}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        for attempt in range(self.config.retries + 1):
            try:
                started = time.monotonic()
                LOGGER.debug("DeepSeek request attempt=%d endpoint=%s model=%s", attempt + 1, self.config.endpoint, self.config.model)
                request = Request(self.config.endpoint, data=payload, headers=headers, method="POST")
                with urlopen(request, timeout=self.config.timeout) as response:
                    response_body = response.read().decode("utf-8")
                reply = parse_deepseek_reply(response_body)
                LOGGER.debug(
                    "DeepSeek request completed attempt=%d elapsed=%.3fs response_bytes=%d reply_len=%d",
                    attempt + 1,
                    time.monotonic() - started,
                    len(response_body),
                    len(reply),
                )
                self._remember("user", user_content)
                self._remember("assistant", reply)
                return reply
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError) as exc:
                last_error = exc
                LOGGER.debug("DeepSeek request failed attempt=%d error=%r", attempt + 1, exc)
                if attempt < self.config.retries:
                    time.sleep(self.config.retry_delay * (attempt + 1))

        raise DeepSeekError(f"DeepSeek request failed: {last_error!r}")

    def append_history(self, history: str, *, sender: str | None = None) -> None:
        content = history.strip()
        if not content:
            raise DeepSeekError("history is empty")
        if sender:
            content = f"Context added by Minecraft player {sender}: {content}"
        LOGGER.debug("DeepSeek append history sender=%s len=%d", sender, len(content))
        self._remember("user", content)

    def append_system_prompt(self, prompt: str, *, sender: str | None = None) -> None:
        content = prompt.strip()
        if not content:
            raise DeepSeekError("system prompt is empty")
        if sender:
            content = f"Instruction added by Minecraft player {sender}: {content}"
        with self._lock:
            self._system_prompt_additions.append(content)
            LOGGER.debug("DeepSeek append system prompt sender=%s total_system_additions=%d len=%d", sender, len(self._system_prompt_additions), len(content))

    def clear_history(self) -> None:
        with self._lock:
            old_size = len(self._history)
            self._history.clear()
        LOGGER.debug("DeepSeek cleared history old_size=%d", old_size)

    def _read_api_key(self) -> str:
        if self._api_key is None:
            api_key = self.config.api_key_path.read_text(encoding="utf-8").strip()
            if not api_key:
                raise DeepSeekError(f"DeepSeek API key file is empty: {self.config.api_key_path}")
            self._api_key = api_key
        return self._api_key

    def _remember(self, role: str, content: str) -> None:
        with self._lock:
            self._history.append({"role": role, "content": content})
            overflow = len(self._history) - self.config.max_history_messages
            if overflow > 0:
                del self._history[:overflow]
            LOGGER.debug("DeepSeek remembered role=%s history_size=%d overflow=%d", role, len(self._history), max(overflow, 0))


def format_user_message(message: str, *, sender: str | None = None) -> str:
    content = message.strip()
    if sender:
        return f"Minecraft player {sender} says: {content}"
    return content


def build_messages(
    system_prompt_additions: list[str],
    history: list[dict[str, str]],
    user_content: str,
    *,
    runtime_context: str = "",
) -> list[dict[str, str]]:
    system_prompt = DEFAULT_SYSTEM_PROMPT
    if system_prompt_additions:
        system_prompt += "\n\nAdditional instructions:\n" + "\n".join(
            f"- {addition}" for addition in system_prompt_additions
        )
    runtime_context = runtime_context.strip()
    if runtime_context:
        system_prompt += "\n\nCurrent Minecraft context:\n" + runtime_context
    return [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": user_content},
    ]


def parse_deepseek_reply(response_body: str) -> str:
    data: dict[str, Any] = json.loads(response_body)
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise DeepSeekError("DeepSeek response did not include choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise DeepSeekError("DeepSeek response did not include message content")
    return content.strip()


def minecraft_safe_reply(text: str, *, limit: int = 220) -> str:
    compact = " ".join(text.replace("\r", " ").replace("\n", " ").split())
    if len(compact) <= limit:
        return compact
    return compact[: max(0, limit - 3)].rstrip() + "..."
