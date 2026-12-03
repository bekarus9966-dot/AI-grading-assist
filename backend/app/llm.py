"""Provider-neutral structured-JSON completion: Anthropic Claude or Google Gemini.

LLM_PROVIDER = auto | anthropic | gemini | off   (auto: Anthropic if its key is set, else Gemini)
"""
from __future__ import annotations

import copy
import json
import logging
import os
import time

from . import settings  # noqa: F401  (loads backend/.env)
from .settings import csv_env

log = logging.getLogger("codeassess.llm")

ANTHROPIC_MODEL = os.environ.get("CODEASSESS_MODEL", "claude-opus-5-5")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
GEMINI_FALLBACKS = csv_env("GEMINI_FALLBACK_MODELS") or ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
GEMINI_TIMEOUT_S = int(os.environ.get("GEMINI_TIMEOUT_S", "15"))  # per model; free-tier flash can stall
# How much the model thinks before answering. A review is a short structured verdict, so thinking mostly adds
# latency. minimal | low | medium | high; empty = the model's own default.
GEMINI_THINKING = os.environ.get("GEMINI_THINKING", "minimal").strip().lower()


# A model that ran out of quota or is overloaded keeps failing for a while; trying it first on every review only
# adds its timeout to every answer. Skip it until the cooldown ends (in-process; resets on restart).
COOLDOWN_QUOTA_S = 15 * 60   # 429: free-tier per-minute/per-day quota
COOLDOWN_BUSY_S = 3 * 60     # 5xx or timeout: overloaded
_skip_until: dict[str, float] = {}
_no_thinking: set[str] = set()  # models that reject GEMINI_THINKING
RETRY_PAUSE_S = 2


def _cool(model: str, seconds: int) -> None:
    _skip_until[model] = time.monotonic() + seconds


def _gemini_order() -> list[str]:
    """Models to try: healthy ones in the configured order, then cooling ones as a last resort."""
    models = list(dict.fromkeys([GEMINI_MODEL, *GEMINI_FALLBACKS]))
    now = time.monotonic()
    return [m for m in models if _skip_until.get(m, 0) <= now] + [m for m in models if _skip_until.get(m, 0) > now]


class LLMUnavailable(RuntimeError):
    pass


def _provider() -> tuple[str | None, str | None]:
    wanted = os.environ.get("LLM_PROVIDER", os.environ.get("CODEASSESS_LLM", "auto")).lower()
    has_anthropic = any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"))
    has_gemini = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    if wanted == "off":
        return None, "LLM отключён (LLM_PROVIDER=off) — используется эвристический режим"
    if wanted == "anthropic" or (wanted == "auto" and has_anthropic):
        return ("anthropic", None) if has_anthropic else (None, "Не задан ANTHROPIC_API_KEY")
    if wanted == "gemini" or (wanted == "auto" and has_gemini):
        return ("gemini", None) if has_gemini else (None, "Не задан GEMINI_API_KEY")
    return None, "Нет ключа LLM (ANTHROPIC_API_KEY или GEMINI_API_KEY) — используется эвристический режим"


PROVIDER, REASON = _provider()
_clients: dict = {}


def status() -> dict:
    model = {"anthropic": ANTHROPIC_MODEL, "gemini": GEMINI_MODEL}.get(PROVIDER or "")
    return {"available": PROVIDER is not None, "provider": PROVIDER, "model": model, "reason": REASON}


def available() -> bool:
    return PROVIDER is not None


# ----------------------------------------------------------------------------- Anthropic
def _anthropic(system: str, user: str, schema: dict, effort: str) -> tuple[dict, str]:
    if "anthropic" not in _clients:
        import anthropic

        _clients["anthropic"] = anthropic.Anthropic()
    response = _clients["anthropic"].beta.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=system,
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Модель отклонила запрос")
    return json.loads(next(b.text for b in response.content if b.type == "text")), response.model


# ----------------------------------------------------------------------------- Gemini
def _gemini_schema(schema: dict) -> dict:
    """Gemini's JSON-schema subset has no additionalProperties."""
    s = copy.deepcopy(schema)

    def walk(node):
        if isinstance(node, dict):
            node.pop("additionalProperties", None)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(s)
    return s


def _gemini(system: str, user: str, schema: dict, effort: str) -> tuple[dict, str]:
    from google import genai
    from google.genai import errors, types

    if "gemini" not in _clients:
        _clients["gemini"] = genai.Client(
            api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"),
            # No SDK-level retries: on overload or timeout we move straight to the next model.
            http_options=types.HttpOptions(
                timeout=GEMINI_TIMEOUT_S * 1000,  # ms
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
    def config(model: str):
        thinking = GEMINI_THINKING if GEMINI_THINKING and model not in _no_thinking else None
        return types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=_gemini_schema(schema),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=thinking) if thinking else None,
        )

    def attempt(model: str) -> tuple[dict, str]:
        started = time.monotonic()
        try:
            r = _clients["gemini"].models.generate_content(model=model, contents=user, config=config(model))
        except errors.APIError as exc:
            # Some models reject a thinking level (e.g. "minimal"): remember that and ask again with their default.
            if exc.code == 400 and "thinking" in str(exc).lower() and model not in _no_thinking:
                log.info("Gemini %s rejects thinking level %r, using its default", model, GEMINI_THINKING)
                _no_thinking.add(model)
                return attempt(model)
            raise
        finally:
            elapsed[model] = time.monotonic() - started
        if not r.text:
            raise RuntimeError("Пустой ответ модели")
        data = json.loads(r.text)
        _skip_until.pop(model, None)
        log.info("Gemini %s answered in %.1fs", model, elapsed[model])
        return data, model

    elapsed: dict[str, float] = {}
    last: Exception | None = None
    quick_busy: list[tuple[float, str]] = []  # overloaded models that answered fast: worth one more try
    for model in _gemini_order():
        try:
            return attempt(model)
        except errors.APIError as exc:
            # Free tier: 404 (retired) / 429 (quota) / 5xx (overloaded, deadline) → try the next model.
            if exc.code in (404, 429) or exc.code >= 500:
                _cool(model, COOLDOWN_BUSY_S if exc.code >= 500 else COOLDOWN_QUOTA_S)
                log.warning("Gemini %s failed with %s after %.1fs, trying next model", model, exc.code, elapsed.get(model, 0))
                if exc.code == 503 and elapsed.get(model, 99) < 5:
                    quick_busy.append((elapsed[model], model))
                last = exc
                continue
            raise
        except Exception as exc:  # network timeout (httpx), malformed JSON, empty answer
            if not isinstance(exc, (json.JSONDecodeError, RuntimeError)):
                _cool(model, COOLDOWN_BUSY_S)  # timeout or network error
            log.warning("Gemini %s failed (%s) after %.1fs, trying next model", model, type(exc).__name__, elapsed.get(model, 0))
            last = exc
    # Overload on the free tier often passes within seconds: one more try on the model that refused fastest.
    if quick_busy:
        model = min(quick_busy)[1]
        time.sleep(RETRY_PAUSE_S)
        try:
            return attempt(model)
        except Exception as exc:
            log.warning("Gemini %s retry failed (%s)", model, type(exc).__name__)
            last = exc
    raise RuntimeError(f"Все модели Gemini недоступны: {type(last).__name__}: {last}")


def complete_json(system: str, user: str, schema: dict, effort: str = "low") -> tuple[dict, str]:
    """Return (parsed JSON matching schema, model name)."""
    if PROVIDER == "anthropic":
        return _anthropic(system, user, schema, effort)
    if PROVIDER == "gemini":
        return _gemini(system, user, schema, effort)
    raise LLMUnavailable(REASON or "LLM недоступен")
