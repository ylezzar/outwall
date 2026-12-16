"""Typst 1-page resume compiler, escaping helpers, and page-count gate."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from outwall.config import Settings
from outwall.schemas import (
    CandidateHeaderInput,
    TailoredExperienceSection,
    TailoredResumeContent,
    TailoredSkillGroup,
)

_TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "resume.typ"
_SAFE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TYPST_ESCAPE_RE = re.compile(r"([\\#$*_\[\]<>@`])")

_COMPACTION_LEVELS: tuple[dict[str, Any], ...] = (
    {
        "font_pt": 10.0,
        "margin_x_in": 0.50,
        "margin_y_in": 0.45,
        "section_gap_pt": 7.0,
        "leading_em": 0.55,
        "par_spacing_pt": 4.0,
        "bullet_spacing_pt": 2.5,
        "role_gap_pt": 4.0,
        "max_bullets_recent": 4,
        "max_bullets_older": 4,
        "max_summary_chars": 900,
    },
    {
        "font_pt": 9.5,
        "margin_x_in": 0.42,
        "margin_y_in": 0.38,
        "section_gap_pt": 5.5,
        "leading_em": 0.48,
        "par_spacing_pt": 3.0,
        "bullet_spacing_pt": 2.0,
        "role_gap_pt": 3.0,
        "max_bullets_recent": 4,
        "max_bullets_older": 3,
        "max_summary_chars": 650,
    },
    {
        "font_pt": 9.0,
        "margin_x_in": 0.36,
        "margin_y_in": 0.32,
        "section_gap_pt": 4.0,
        "leading_em": 0.42,
        "par_spacing_pt": 2.2,
        "bullet_spacing_pt": 1.5,
        "role_gap_pt": 2.2,
        "max_bullets_recent": 3,
        "max_bullets_older": 2,
        "max_summary_chars": 420,
    },
)


class TypstCompileError(RuntimeError):
    """Raised when the Typst binary is unavailable or fails to compile."""


class ResumePageLimitError(RuntimeError):
    """Raised when compiled resume PDF still exceeds 1 page after compaction retries."""


@dataclass(slots=True)
class CompileResult:
    """Metadata for a successfully compiled 1-page Typst PDF."""

    pdf_path: Path
    typst_path: Path
    pdf_filename: str
    page_count: int
    compile_attempts: int


def escape_typst(text: str) -> str:
    """Escape Typst markup characters for direct Typst string interpolation."""
    return _TYPST_ESCAPE_RE.sub(r"\\\1", text)


def resolve_candidate_header(
    settings: Settings,
    user_display_name: str | None = None,
    override: CandidateHeaderInput | None = None,
) -> CandidateHeaderInput:
    """Resolve local-only candidate header from overrides, settings, and fallback display name."""
    def _pick(ov_val: str | None, env_val: str | None, fallback: str | None = None) -> str | None:
        for val in (ov_val, env_val, fallback):
            if val and val.strip():
                return val.strip()
        return None

    return CandidateHeaderInput(
        full_name=_pick(
            override.full_name if override else None,
            settings.resume_candidate_name,
            user_display_name or "Candidate",
        ),
        email=_pick(override.email if override else None, settings.resume_candidate_email),
        phone=_pick(override.phone if override else None, settings.resume_candidate_phone),
        location=_pick(
            override.location if override else None, settings.resume_candidate_location
        ),
        linkedin=_pick(
            override.linkedin if override else None, settings.resume_candidate_linkedin
        ),
        github=_pick(override.github if override else None, settings.resume_candidate_github),
        website=_pick(override.website if override else None, settings.resume_candidate_website),
    )


def build_pdf_filename(full_name: str | None) -> str:
    """Build a recruiter-clean '<Name>_Resume.pdf' download filename."""
    raw = (full_name or "").strip()
    tokens = re.findall(r"[A-Za-z0-9]+", raw)
    if not tokens:
        return "Candidate_Resume.pdf"
    joined = "_".join(tokens)[:80]
    return f"{joined}_Resume.pdf"


def _compact_content(content: TailoredResumeContent, level: dict[str, Any]) -> dict[str, Any]:
    summary = content.summary.strip()
    max_summary = int(level["max_summary_chars"])
    if len(summary) > max_summary:
        clipped = summary[: max_summary - 1].rsplit(" ", 1)[0].rstrip(".,;:")
        summary = f"{clipped}."

    max_recent = int(level["max_bullets_recent"])
    max_older = int(level["max_bullets_older"])
    sections: list[dict[str, Any]] = []
    for idx, sec in enumerate(content.experience_sections):
        cap = max_recent if idx == 0 else max_older
        sections.append(
            TailoredExperienceSection(
                organization=sec.organization,
                role=sec.role,
                period=sec.period,
                bullets=[b.strip() for b in sec.bullets[:cap] if b.strip()],
            ).model_dump(mode="json")
        )

    skill_groups = [
        TailoredSkillGroup(
            category=g.category,
            items=[item.strip() for item in g.items if item.strip()],
        ).model_dump(mode="json")
        for g in content.skill_groups
        if g.items
    ]

    return {
        "headline": content.headline.strip(),
        "summary": summary,
        "skill_groups": skill_groups,
        "experience_sections": sections,
        "education_lines": [line.strip() for line in content.education_lines if line.strip()],
    }


def _header_payload(header: CandidateHeaderInput) -> dict[str, Any]:
    contact_parts = [
        part
        for part in (
            header.location,
            header.email,
            header.phone,
            header.linkedin,
            header.github,
            header.website,
        )
        if part and part.strip()
    ]
    return {
        "full_name": (header.full_name or "Candidate").strip(),
        "contact_parts": contact_parts,
    }


def compile_one_page_resume(
    *,
    session_id: str,
    content: TailoredResumeContent,
    candidate_header: CandidateHeaderInput,
    output_root: Path,
    typst_bin: str = "typst",
    max_attempts: int = 3,
) -> CompileResult:
    """Compile tailored resume via Typst and enforce a strict 1-page PDF gate."""
    if not _SAFE_SESSION_ID_RE.match(session_id):
        raise ValueError(f"Invalid tailor session_id for local artifact path: {session_id!r}")

    session_dir = (output_root / session_id).resolve()
    session_dir.mkdir(parents=True, exist_ok=True)
    typst_path = session_dir / "resume.typ"
    data_path = session_dir / "resume_data.json"
    pdf_path = session_dir / "resume.pdf"
    shutil.copyfile(_TEMPLATE_PATH, typst_path)

    pdf_filename = build_pdf_filename(candidate_header.full_name)
    header_json = _header_payload(candidate_header)
    attempts = max(1, min(max_attempts, len(_COMPACTION_LEVELS)))
    last_page_count = 0

    for attempt_idx in range(attempts):
        level = _COMPACTION_LEVELS[attempt_idx]
        payload = {
            "layout": level,
            "header": header_json,
            "content": _compact_content(content, level),
        }
        data_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        try:
            proc = subprocess.run(
                [typst_bin, "compile", str(typst_path), str(pdf_path)],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except FileNotFoundError as exc:
            raise TypstCompileError(
                f"Typst CLI '{typst_bin}' not found. Install Typst to compile 1-page PDFs."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise TypstCompileError("Typst PDF compilation timed out after 15s.") from exc

        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "Unknown Typst compile error").strip()
            raise TypstCompileError(f"Typst compilation failed: {err_msg}")

        reader = PdfReader(str(pdf_path))
        last_page_count = len(reader.pages)
        if last_page_count == 1:
            return CompileResult(
                pdf_path=pdf_path,
                typst_path=typst_path,
                pdf_filename=pdf_filename,
                page_count=1,
                compile_attempts=attempt_idx + 1,
            )

    if pdf_path.exists():
        pdf_path.unlink()
    raise ResumePageLimitError(
        f"Compiled resume exceeded 1 page ({last_page_count} pages) after {attempts} attempts."
    )
