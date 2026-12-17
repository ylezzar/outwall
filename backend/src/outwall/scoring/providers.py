"""Pluggable LLM Flare scorer adapters (Gemini, OpenAI, Anthropic, Ollama, manual_batch)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from pydantic import ValidationError

from outwall.config import Settings
from outwall.schemas import ChunkScorePayload, FlareScoreOutput
from outwall.scoring.base import (
    BaseFlareScorer,
    ScorerConfigError,
    ScorerError,
    ScorerTransientError,
    ScorerValidationError,
    ScoringDossierInput,
    ScoringJobInput,
)
from outwall.scoring.prompts import (
    SYSTEM_PROMPT,
    build_scoring_user_prompt,
    chunk_response_json_schema,
)


def _strip_code_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _validate_chunk_payload(
    raw_data: str | dict[str, Any],
    expected_job_ids: list[str],
    provider_name: str,
) -> dict[str, FlareScoreOutput]:
    try:
        if isinstance(raw_data, str):
            cleaned = _strip_code_fences(raw_data)
            parsed = json.loads(cleaned)
        else:
            parsed = raw_data
        payload = ChunkScorePayload.model_validate(parsed)
    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        raise ScorerValidationError(
            f"{provider_name} returned invalid structured Flare output: {exc}"
        ) from exc

    by_id: dict[str, FlareScoreOutput] = {}
    for item in payload.results:
        by_id[item.job_id] = FlareScoreOutput(
            score=item.score,
            flare=item.flare,
            landing_odds=item.landing_odds,
            best_archetype=item.best_archetype,
            dealbreakers=list(item.dealbreakers),
            why_fit=item.why_fit,
            main_gap=item.main_gap,
            resume_angle=item.resume_angle,
        )

    missing = [jid for jid in expected_job_ids if jid not in by_id]
    if missing:
        partial = {jid: by_id[jid] for jid in expected_job_ids if jid in by_id}
        raise ScorerValidationError(
            f"{provider_name} omitted scores for job_ids: {', '.join(missing)}",
            partial_results=partial,
        )
    return {jid: by_id[jid] for jid in expected_job_ids}


def _extract_provider_error_detail(response: httpx.Response) -> str:
    """Safely extract a brief provider error message without echoing credentials."""
    try:
        payload = response.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    raw_err = payload.get("error")
    msg: str | None = None
    if isinstance(raw_err, dict):
        candidate = raw_err.get("message") or raw_err.get("status")
        if isinstance(candidate, str):
            msg = candidate
    elif isinstance(raw_err, str):
        msg = raw_err
    elif isinstance(payload.get("message"), str):
        msg = payload["message"]

    if not msg:
        return ""
    cleaned = " ".join(msg.split())
    return cleaned[:200] + ("…" if len(cleaned) > 200 else "")


def parse_retry_after(
    header_value: str | None, *, now: datetime | None = None
) -> float | None:
    """Parse an HTTP Retry-After header (seconds or HTTP-date) into non-negative seconds."""
    if not header_value or not header_value.strip():
        return None
    raw = header_value.strip()
    try:
        seconds = float(raw)
        return max(0.0, seconds)
    except ValueError:
        pass
    try:
        target = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=UTC)
    ref = now or datetime.now(UTC)
    return max(0.0, (target - ref).total_seconds())


_QUOTA_EXHAUSTED_MARKERS = (
    "resource_exhausted",
    "insufficient_quota",
    "quota exceeded",
    "exceeded your current quota",
    "daily limit",
    "billing hard limit",
    "check your plan and billing",
)


def is_quota_exhausted_response(status_code: int, detail: str, body_text: str = "") -> bool:
    """Classify HTTP 429 responses as daily/project quota exhaustion vs. short RPM bursts."""
    if status_code != 429:
        return False
    combined = f"{detail} {body_text}".lower()
    return any(marker in combined for marker in _QUOTA_EXHAUSTED_MARKERS)


class _HttpJsonScorer(BaseFlareScorer):
    """Shared HTTP POST and status-classification logic for REST LLM scorers."""

    def __init__(
        self,
        *,
        model_name: str,
        timeout_seconds: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    def _post_json(
        self,
        url: str,
        *,
        headers: dict[str, str],
        body: dict[str, Any],
    ) -> dict[str, Any]:
        owns_client = self._http_client is None
        client = self._http_client or httpx.Client(timeout=self._timeout_seconds)
        try:
            response = client.post(url, headers=headers, json=body, timeout=self._timeout_seconds)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ScorerTransientError(
                f"{self.provider_name} transport/timeout error: {exc}"
            ) from exc
        finally:
            if owns_client:
                client.close()

        status_code = response.status_code
        if status_code in (401, 403):
            raise ScorerConfigError(
                f"{self.provider_name} authentication failed (HTTP {status_code}). "
                "Verify the provider API key in .env."
            )
        detail = _extract_provider_error_detail(response)
        suffix = f" ({detail})" if detail else ""
        if status_code == 429 or status_code >= 500:
            retry_after = parse_retry_after(response.headers.get("Retry-After"))
            quota_exhausted = is_quota_exhausted_response(
                status_code, detail, response.text or ""
            )
            raise ScorerTransientError(
                f"{self.provider_name} transient HTTP {status_code} error{suffix}.",
                status_code=status_code,
                retry_after_seconds=retry_after,
                is_quota_exhausted=quota_exhausted,
            )
        if status_code >= 400:
            raise ScorerError(
                f"{self.provider_name} rejected scoring request (HTTP {status_code}){suffix}."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ScorerValidationError(
                f"{self.provider_name} returned non-JSON HTTP body."
            ) from exc
        if not isinstance(data, dict):
            raise ScorerValidationError(
                f"{self.provider_name} returned non-object JSON payload."
            )
        return data


class GeminiScorer(_HttpJsonScorer):
    """Google Gemini structured-output scorer via generateContent REST API."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None,
        model_name: str = "gemini-2.5-flash",
        timeout_seconds: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ScorerConfigError(
                "Missing API key for provider 'gemini'. "
                "Set GEMINI_API_KEY or OUTWALL_GEMINI_API_KEY in .env."
            )
        super().__init__(
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
        )
        self._api_key = api_key.strip()

    def score_chunk(
        self,
        jobs: list[ScoringJobInput],
        dossier: ScoringDossierInput,
    ) -> dict[str, FlareScoreOutput]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent"
        )
        body = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": build_scoring_user_prompt(jobs, dossier)}],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "responseSchema": chunk_response_json_schema(
                    include_additional_properties=False
                ),
            },
        }
        data = self._post_json(
            url,
            headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
            body=body,
        )
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ScorerValidationError(
                f"gemini response missing candidates[0].content.parts[0].text: {exc}"
            ) from exc
        return _validate_chunk_payload(text, [j.job_id for j in jobs], self.provider_name)


class OpenAIScorer(_HttpJsonScorer):
    """OpenAI Chat Completions strict JSON-schema scorer."""

    provider_name = "openai"

    def __init__(
        self,
        *,
        api_key: str | None,
        model_name: str = "gpt-4o-mini",
        timeout_seconds: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ScorerConfigError(
                "Missing API key for provider 'openai'. "
                "Set OPENAI_API_KEY or OUTWALL_OPENAI_API_KEY in .env."
            )
        super().__init__(
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
        )
        self._api_key = api_key.strip()

    def score_chunk(
        self,
        jobs: list[ScoringJobInput],
        dossier: ScoringDossierInput,
    ) -> dict[str, FlareScoreOutput]:
        body = {
            "model": self.model_name,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_scoring_user_prompt(jobs, dossier)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "flare_scores",
                    "strict": True,
                    "schema": chunk_response_json_schema(include_additional_properties=True),
                },
            },
        }
        data = self._post_json(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            body=body,
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ScorerValidationError(
                f"openai response missing choices[0].message.content: {exc}"
            ) from exc
        return _validate_chunk_payload(content, [j.job_id for j in jobs], self.provider_name)


class AnthropicScorer(_HttpJsonScorer):
    """Anthropic Messages API scorer using forced tool-use structured output."""

    provider_name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str | None,
        model_name: str = "claude-sonnet-4-20250514",
        timeout_seconds: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ScorerConfigError(
                "Missing API key for provider 'anthropic'. "
                "Set ANTHROPIC_API_KEY or OUTWALL_ANTHROPIC_API_KEY in .env."
            )
        super().__init__(
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
        )
        self._api_key = api_key.strip()

    def score_chunk(
        self,
        jobs: list[ScoringJobInput],
        dossier: ScoringDossierInput,
    ) -> dict[str, FlareScoreOutput]:
        body = {
            "model": self.model_name,
            "max_tokens": 4096,
            "temperature": 0.1,
            "system": SYSTEM_PROMPT,
            "messages": [
                {"role": "user", "content": build_scoring_user_prompt(jobs, dossier)}
            ],
            "tools": [
                {
                    "name": "submit_flare_scores",
                    "description": "Submit structured Flare evaluations for all jobs in chunk.",
                    "input_schema": chunk_response_json_schema(
                        include_additional_properties=True
                    ),
                }
            ],
            "tool_choice": {"type": "tool", "name": "submit_flare_scores"},
        }
        data = self._post_json(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            body=body,
        )
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ScorerValidationError("anthropic response missing 'content' block list.")

        for block in blocks:
            if (
                isinstance(block, dict)
                and block.get("type") == "tool_use"
                and block.get("name") == "submit_flare_scores"
                and isinstance(block.get("input"), dict)
            ):
                return _validate_chunk_payload(
                    block["input"], [j.job_id for j in jobs], self.provider_name
                )

        for block in blocks:
            if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                return _validate_chunk_payload(
                    str(block["text"]), [j.job_id for j in jobs], self.provider_name
                )

        raise ScorerValidationError(
            "anthropic response did not contain a 'submit_flare_scores' tool_use block."
        )


class OllamaScorer(_HttpJsonScorer):
    """Local Ollama structured-JSON chat scorer requiring no cloud API key."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model_name: str = "llama3.1:8b",
        timeout_seconds: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        super().__init__(
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
        )
        self._base_url = base_url.rstrip("/")

    def score_chunk(
        self,
        jobs: list[ScoringJobInput],
        dossier: ScoringDossierInput,
    ) -> dict[str, FlareScoreOutput]:
        body = {
            "model": self.model_name,
            "stream": False,
            "format": chunk_response_json_schema(include_additional_properties=True),
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_scoring_user_prompt(jobs, dossier)},
            ],
            "options": {"temperature": 0.1},
        }
        data = self._post_json(
            f"{self._base_url}/api/chat",
            headers={"Content-Type": "application/json"},
            body=body,
        )
        content: Any = None
        if isinstance(data.get("message"), dict):
            content = data["message"].get("content")
        elif "response" in data:
            content = data.get("response")
        if not content:
            raise ScorerValidationError("ollama response missing message.content.")
        return _validate_chunk_payload(content, [j.job_id for j in jobs], self.provider_name)


class ManualBatchScorer(BaseFlareScorer):
    """Offline sentinel scorer for manual or external-agent batch score submission."""

    provider_name = "manual_batch"

    def __init__(self, *, model_name: str = "manual") -> None:
        self.model_name = model_name

    def score_chunk(
        self,
        jobs: list[ScoringJobInput],
        dossier: ScoringDossierInput,
    ) -> dict[str, FlareScoreOutput]:
        raise ScorerConfigError(
            "Provider 'manual_batch' does not call an LLM; submit scores via "
            "POST /api/v1/jobs/scores."
        )


SCORER_REGISTRY: dict[str, type[BaseFlareScorer]] = {
    "gemini": GeminiScorer,
    "openai": OpenAIScorer,
    "anthropic": AnthropicScorer,
    "ollama": OllamaScorer,
    "manual_batch": ManualBatchScorer,
}


def supported_scorer_providers() -> list[str]:
    """Return sorted list of registered Flare scoring providers."""
    return sorted(SCORER_REGISTRY.keys())


@dataclass(frozen=True, slots=True)
class FallbackTarget:
    """Resolved provider/model candidate with non-secret credential availability."""

    provider: str
    model: str
    configured: bool
    reason: str | None = None


def default_model_for_provider(provider: str, settings: Settings) -> str:
    """Return the configured default model name for a scoring provider."""
    normalized = provider.strip().lower()
    if normalized == "gemini":
        return settings.gemini_model
    if normalized == "openai":
        return settings.openai_model
    if normalized == "anthropic":
        return settings.anthropic_model
    if normalized == "ollama":
        return settings.ollama_model
    return "manual"


def _target_credential_status(provider: str, settings: Settings) -> tuple[bool, str | None]:
    normalized = provider.strip().lower()
    if normalized == "gemini":
        if settings.gemini_api_key and settings.gemini_api_key.strip():
            return True, None
        return False, "Missing GEMINI_API_KEY"
    if normalized == "openai":
        if settings.openai_api_key and settings.openai_api_key.strip():
            return True, None
        return False, "Missing OPENAI_API_KEY"
    if normalized == "anthropic":
        if settings.anthropic_api_key and settings.anthropic_api_key.strip():
            return True, None
        return False, "Missing ANTHROPIC_API_KEY"
    if normalized == "ollama":
        if settings.ollama_base_url and settings.ollama_base_url.strip():
            return True, None
        return False, "Missing OUTWALL_OLLAMA_BASE_URL"
    if normalized == "manual_batch":
        return False, "manual_batch does not run automated LLM requests"
    return False, f"Unsupported provider '{provider}'"


def resolve_fallback_chain(settings: Settings) -> list[FallbackTarget]:
    """Parse OUTWALL_SCORING_FALLBACK_CHAIN into ordered provider/model targets."""
    raw = (settings.scoring_fallback_chain or "").strip()
    pairs: list[tuple[str, str]] = []
    if raw:
        for token in raw.split(","):
            entry = token.strip()
            if not entry:
                continue
            if ":" in entry:
                prov_raw, model_raw = entry.split(":", 1)
                prov = prov_raw.strip().lower()
                model = model_raw.strip() or default_model_for_provider(prov, settings)
            else:
                prov = entry.lower()
                model = default_model_for_provider(prov, settings)
            pairs.append((prov, model))
    if not pairs:
        primary = (settings.scorer_provider or "manual_batch").strip().lower()
        if primary != "manual_batch":
            pairs.append((primary, default_model_for_provider(primary, settings)))

    deduped: list[FallbackTarget] = []
    seen: set[tuple[str, str]] = set()
    for prov, model in pairs:
        if (prov, model) in seen:
            continue
        seen.add((prov, model))
        if prov not in SCORER_REGISTRY:
            deduped.append(
                FallbackTarget(
                    provider=prov,
                    model=model,
                    configured=False,
                    reason=f"Unsupported provider '{prov}'",
                )
            )
            continue
        configured, reason = _target_credential_status(prov, settings)
        deduped.append(
            FallbackTarget(
                provider=prov,
                model=model,
                configured=configured,
                reason=reason,
            )
        )
    return deduped


def configured_fallback_targets(settings: Settings) -> list[FallbackTarget]:
    """Return ordered automated fallback targets that have valid credentials configured."""
    return [t for t in resolve_fallback_chain(settings) if t.configured]


def get_scorer(
    provider: str,
    settings: Settings,
    *,
    http_client: httpx.Client | None = None,
    model_override: str | None = None,
) -> BaseFlareScorer:
    """Instantiate a registered Flare scorer from .env-backed Settings."""
    normalized = provider.strip().lower()
    if normalized not in SCORER_REGISTRY:
        supported = ", ".join(supported_scorer_providers())
        raise ValueError(
            f"Unsupported scoring provider '{provider}'. Supported providers: {supported}"
        )

    if normalized == "gemini":
        return GeminiScorer(
            api_key=settings.gemini_api_key,
            model_name=model_override or settings.gemini_model,
            timeout_seconds=settings.scoring_timeout_seconds,
            http_client=http_client,
        )
    if normalized == "openai":
        return OpenAIScorer(
            api_key=settings.openai_api_key,
            model_name=model_override or settings.openai_model,
            timeout_seconds=settings.scoring_timeout_seconds,
            http_client=http_client,
        )
    if normalized == "anthropic":
        return AnthropicScorer(
            api_key=settings.anthropic_api_key,
            model_name=model_override or settings.anthropic_model,
            timeout_seconds=settings.scoring_timeout_seconds,
            http_client=http_client,
        )
    if normalized == "ollama":
        return OllamaScorer(
            base_url=settings.ollama_base_url,
            model_name=model_override or settings.ollama_model,
            timeout_seconds=settings.scoring_timeout_seconds,
            http_client=http_client,
        )
    return ManualBatchScorer(model_name=model_override or "manual")
