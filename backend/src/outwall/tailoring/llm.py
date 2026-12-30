"""Multi-provider structured LLM client for resume gap extraction and drafting."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from outwall.config import Settings
from outwall.models import Job
from outwall.schemas import (
    EducationEntry,
    GapTalkingPoint,
    TailoredExperienceSection,
    TailoredResumeContent,
    TailoredSkillGroup,
    TailorGapAnswerRecord,
)
from outwall.scoring.base import (
    ScorerConfigError,
    ScorerError,
    ScorerTransientError,
    ScorerValidationError,
    ScoringDossierInput,
)
from outwall.scoring.providers import (
    _extract_provider_error_detail,
    _strip_code_fences,
    supported_scorer_providers,
)
from outwall.tailoring.prompts import (
    GAP_EXTRACTION_SYSTEM_PROMPT,
    RESUME_DRAFT_SYSTEM_PROMPT,
    RESUME_EXPAND_SYSTEM_PROMPT,
    build_gap_extraction_prompt,
    build_resume_expansion_prompt,
    build_tailored_resume_prompt,
    gap_extraction_json_schema,
    tailored_resume_json_schema,
)


class ExtractedGapItem(BaseModel):
    """Single candidate gap returned by the LLM before deterministic suppression."""

    skill: str = Field(..., min_length=1, max_length=128)
    importance: Literal["high", "medium", "low"] = "high"
    jd_context: str = Field(..., min_length=1, max_length=500)
    question: str = Field(..., min_length=1, max_length=500)


class GapExtractionPayload(BaseModel):
    """Structured LLM response for JD gap extraction."""

    gaps: list[ExtractedGapItem] = Field(default_factory=list)


class TailoredResumePayload(BaseModel):
    """Structured LLM response containing tailored resume sections and interview prep."""

    headline: str = Field(..., min_length=1, max_length=255)
    summary: str = Field(..., min_length=1, max_length=1200)
    skill_groups: list[TailoredSkillGroup] = Field(default_factory=list)
    experience_sections: list[TailoredExperienceSection] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    publications: list[str] = Field(default_factory=list)
    education_lines: list[str] = Field(default_factory=list)
    matched_keywords: list[str] = Field(default_factory=list)
    gap_talking_points: list[GapTalkingPoint] = Field(default_factory=list)


def _validate_structured[T: BaseModel](
    raw_data: str | dict[str, Any],
    model_cls: type[T],
    provider_name: str,
) -> T:
    try:
        if isinstance(raw_data, str):
            parsed = json.loads(_strip_code_fences(raw_data))
        else:
            parsed = raw_data
        return model_cls.model_validate(parsed)
    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        raise ScorerValidationError(
            f"{provider_name} returned invalid structured tailoring output: {exc}"
        ) from exc


class TailorLlmClient:
    """Provider-agnostic structured LLM client for Slice 4 tailoring workflows."""

    def __init__(
        self,
        *,
        provider: str,
        model_name: str,
        api_key: str | None = None,
        ollama_base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 60.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.provider_name = provider
        self.model_name = model_name
        self._api_key = api_key
        self._ollama_base_url = ollama_base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._backoff_base = max(0.0, backoff_base_seconds)
        self._http_client = http_client
        self._sleeper = sleep_fn or time.sleep

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        provider_override: str | None = None,
        model_override: str | None = None,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> TailorLlmClient:
        """Build a configured tailoring LLM client from Settings."""
        raw = (provider_override or settings.tailor_provider or settings.scorer_provider).strip()
        normalized = raw.lower()
        supported = supported_scorer_providers()
        if normalized not in supported:
            raise ValueError(
                f"Unsupported tailoring provider '{raw}'. Supported providers: "
                f"{', '.join(supported)}"
            )
        if normalized == "manual_batch":
            raise ScorerConfigError(
                "Provider 'manual_batch' cannot run interactive resume tailoring; "
                "configure gemini, openai, anthropic, or ollama."
            )

        if normalized == "gemini":
            if not settings.gemini_api_key or not settings.gemini_api_key.strip():
                raise ScorerConfigError(
                    "Missing API key for provider 'gemini'. "
                    "Set GEMINI_API_KEY or OUTWALL_GEMINI_API_KEY in .env."
                )
            return cls(
                provider="gemini",
                model_name=model_override or settings.gemini_model,
                api_key=settings.gemini_api_key.strip(),
                timeout_seconds=settings.scoring_timeout_seconds,
                max_retries=settings.scoring_max_retries,
                backoff_base_seconds=settings.scoring_backoff_base_seconds,
                http_client=http_client,
                sleep_fn=sleep_fn,
            )

        if normalized == "openai":
            if not settings.openai_api_key or not settings.openai_api_key.strip():
                raise ScorerConfigError(
                    "Missing API key for provider 'openai'. "
                    "Set OPENAI_API_KEY or OUTWALL_OPENAI_API_KEY in .env."
                )
            return cls(
                provider="openai",
                model_name=model_override or settings.openai_model,
                api_key=settings.openai_api_key.strip(),
                timeout_seconds=settings.scoring_timeout_seconds,
                max_retries=settings.scoring_max_retries,
                backoff_base_seconds=settings.scoring_backoff_base_seconds,
                http_client=http_client,
                sleep_fn=sleep_fn,
            )

        if normalized == "anthropic":
            if not settings.anthropic_api_key or not settings.anthropic_api_key.strip():
                raise ScorerConfigError(
                    "Missing API key for provider 'anthropic'. "
                    "Set ANTHROPIC_API_KEY or OUTWALL_ANTHROPIC_API_KEY in .env."
                )
            return cls(
                provider="anthropic",
                model_name=model_override or settings.anthropic_model,
                api_key=settings.anthropic_api_key.strip(),
                timeout_seconds=settings.scoring_timeout_seconds,
                max_retries=settings.scoring_max_retries,
                backoff_base_seconds=settings.scoring_backoff_base_seconds,
                http_client=http_client,
                sleep_fn=sleep_fn,
            )

        return cls(
            provider="ollama",
            model_name=model_override or settings.ollama_model,
            ollama_base_url=settings.ollama_base_url,
            timeout_seconds=settings.scoring_timeout_seconds,
            max_retries=settings.scoring_max_retries,
            backoff_base_seconds=settings.scoring_backoff_base_seconds,
            http_client=http_client,
            sleep_fn=sleep_fn,
        )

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
            raise ScorerTransientError(
                f"{self.provider_name} transient HTTP {status_code} error{suffix}."
            )
        if status_code >= 400:
            raise ScorerError(
                f"{self.provider_name} rejected tailoring request (HTTP {status_code}){suffix}."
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

    def _invoke_once[T: BaseModel](
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        schema_with_additional_props: dict[str, Any],
        schema_no_additional_props: dict[str, Any],
        model_cls: type[T],
    ) -> T:
        if self.provider_name == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model_name}:generateContent"
            )
            body = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                    "responseSchema": schema_no_additional_props,
                },
            }
            data = self._post_json(
                url,
                headers={"x-goog-api-key": self._api_key or "", "Content-Type": "application/json"},
                body=body,
            )
            try:
                text = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError, TypeError) as exc:
                raise ScorerValidationError(
                    f"gemini response missing candidates[0].content.parts[0].text: {exc}"
                ) from exc
            return _validate_structured(text, model_cls, self.provider_name)

        if self.provider_name == "openai":
            body = {
                "model": self.model_name,
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema_name,
                        "strict": True,
                        "schema": schema_with_additional_props,
                    },
                },
            }
            data = self._post_json(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key or ''}",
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
            return _validate_structured(content, model_cls, self.provider_name)

        if self.provider_name == "anthropic":
            tool_name = f"submit_{schema_name}"
            body = {
                "model": self.model_name,
                "max_tokens": 4096,
                "temperature": 0.1,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
                "tools": [
                    {
                        "name": tool_name,
                        "description": f"Submit structured {schema_name} output.",
                        "input_schema": schema_with_additional_props,
                    }
                ],
                "tool_choice": {"type": "tool", "name": tool_name},
            }
            data = self._post_json(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self._api_key or "",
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
                    and block.get("name") == tool_name
                    and isinstance(block.get("input"), dict)
                ):
                    return _validate_structured(block["input"], model_cls, self.provider_name)
            for block in blocks:
                if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                    return _validate_structured(str(block["text"]), model_cls, self.provider_name)
            raise ScorerValidationError(
                f"anthropic response did not contain '{tool_name}' tool_use block."
            )

        body = {
            "model": self.model_name,
            "stream": False,
            "format": schema_with_additional_props,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": {"temperature": 0.1},
        }
        data = self._post_json(
            f"{self._ollama_base_url}/api/chat",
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
        return _validate_structured(content, model_cls, self.provider_name)

    def _invoke_with_retries[T: BaseModel](
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        schema_with_additional_props: dict[str, Any],
        schema_no_additional_props: dict[str, Any],
        model_cls: type[T],
    ) -> T:
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                return self._invoke_once(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    schema_name=schema_name,
                    schema_with_additional_props=schema_with_additional_props,
                    schema_no_additional_props=schema_no_additional_props,
                    model_cls=model_cls,
                )
            except ScorerConfigError:
                raise
            except (ScorerTransientError, ScorerValidationError) as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    self._sleeper(self._backoff_base * (2**attempt))
            except ScorerError:
                raise
        assert last_exc is not None
        raise last_exc

    def extract_gaps(
        self,
        *,
        job: Job,
        company_name: str,
        dossier: ScoringDossierInput,
        resume_angle: str | None = None,
    ) -> GapExtractionPayload:
        """Call configured LLM provider to extract candidate JD gaps."""
        return self._invoke_with_retries(
            system_prompt=GAP_EXTRACTION_SYSTEM_PROMPT,
            user_prompt=build_gap_extraction_prompt(
                job=job,
                company_name=company_name,
                dossier=dossier,
                resume_angle=resume_angle,
            ),
            schema_name="jd_gaps",
            schema_with_additional_props=gap_extraction_json_schema(
                include_additional_properties=True
            ),
            schema_no_additional_props=gap_extraction_json_schema(
                include_additional_properties=False
            ),
            model_cls=GapExtractionPayload,
        )

    def draft_tailored_resume(
        self,
        *,
        job: Job,
        company_name: str,
        dossier: ScoringDossierInput,
        answers: list[TailorGapAnswerRecord],
        resume_angle: str | None = None,
    ) -> TailoredResumePayload:
        """Call configured LLM provider to draft truthful tailored resume + prep notes."""
        return self._invoke_with_retries(
            system_prompt=RESUME_DRAFT_SYSTEM_PROMPT,
            user_prompt=build_tailored_resume_prompt(
                job=job,
                company_name=company_name,
                dossier=dossier,
                answers=answers,
                resume_angle=resume_angle,
            ),
            schema_name="tailored_resume",
            schema_with_additional_props=tailored_resume_json_schema(
                include_additional_properties=True,
                openapi_nullable=False,
            ),
            schema_no_additional_props=tailored_resume_json_schema(
                include_additional_properties=False,
                openapi_nullable=True,
            ),
            model_cls=TailoredResumePayload,
        )

    def expand_tailored_resume(
        self,
        *,
        job: Job,
        company_name: str,
        dossier: ScoringDossierInput,
        answers: list[TailorGapAnswerRecord],
        current_content: TailoredResumeContent,
        page_fill_ratio: float,
        remaining_pt: float,
        unused_inventory: dict[str, Any],
        resume_angle: str | None = None,
    ) -> TailoredResumePayload:
        """Expand an underfilled 1-page resume using unused verified Dossier items."""
        return self._invoke_with_retries(
            system_prompt=RESUME_EXPAND_SYSTEM_PROMPT,
            user_prompt=build_resume_expansion_prompt(
                job=job,
                company_name=company_name,
                dossier=dossier,
                answers=answers,
                current_content=current_content,
                page_fill_ratio=page_fill_ratio,
                remaining_pt=remaining_pt,
                unused_inventory=unused_inventory,
                resume_angle=resume_angle,
            ),
            schema_name="tailored_resume",
            schema_with_additional_props=tailored_resume_json_schema(
                include_additional_properties=True,
                openapi_nullable=False,
            ),
            schema_no_additional_props=tailored_resume_json_schema(
                include_additional_properties=False,
                openapi_nullable=True,
            ),
            model_cls=TailoredResumePayload,
        )
