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
    EducationEntry,
    TailoredExperienceSection,
    TailoredResumeContent,
    TailoredSkillGroup,
)

_TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "resume.typ"
_SAFE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAFE_USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_TYPST_ESCAPE_RE = re.compile(r"([\\#$*_\[\]<>@`])")

_UNICODE_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("\u2011", "-"),
    ("\u2010", "-"),
    ("\u2212", "-"),
    ("\u00a0", " "),
    ("\u202f", " "),
    ("\u2009", " "),
    ("\u200b", ""),
    ("\u200c", ""),
    ("\u200d", ""),
    ("\ufeff", ""),
)

_COMPACTION_LEVELS: tuple[dict[str, Any], ...] = (
    {
        "font_pt": 9.9,
        "margin_x_in": 0.54,
        "margin_top_in": 0.48,
        "margin_bottom_in": 0.46,
        "leading_em": 0.66,
        "par_spacing_em": 0.68,
        "bullet_spacing_em": 0.82,
        "header_below_em": 1.0,
        "section_above_em": 1.25,
        "section_below_em": 0.72,
        "skill_gap_em": 0.74,
        "subline_gap_em": 0.52,
        "role_first_above_em": 0.72,
        "role_next_above_em": 1.0,
        "role_below_em": 0.56,
        "edu_above_em": 0.72,
        "edu_below_em": 1.05,
        "max_bullets_recent": None,
        "max_bullets_older": None,
        "max_summary_chars": 900,
    },
    {
        "font_pt": 9.4,
        "margin_x_in": 0.46,
        "margin_top_in": 0.40,
        "margin_bottom_in": 0.38,
        "leading_em": 0.58,
        "par_spacing_em": 0.56,
        "bullet_spacing_em": 0.66,
        "header_below_em": 0.80,
        "section_above_em": 1.0,
        "section_below_em": 0.56,
        "skill_gap_em": 0.56,
        "subline_gap_em": 0.44,
        "role_first_above_em": 0.56,
        "role_next_above_em": 0.80,
        "role_below_em": 0.44,
        "edu_above_em": 0.56,
        "edu_below_em": 0.78,
        "max_bullets_recent": None,
        "max_bullets_older": None,
        "max_summary_chars": 750,
    },
    {
        "font_pt": 9.2,
        "margin_x_in": 0.44,
        "margin_top_in": 0.38,
        "margin_bottom_in": 0.36,
        "leading_em": 0.54,
        "par_spacing_em": 0.50,
        "bullet_spacing_em": 0.58,
        "header_below_em": 0.72,
        "section_above_em": 0.90,
        "section_below_em": 0.50,
        "skill_gap_em": 0.48,
        "subline_gap_em": 0.40,
        "role_first_above_em": 0.50,
        "role_next_above_em": 0.72,
        "role_below_em": 0.38,
        "edu_above_em": 0.50,
        "edu_below_em": 0.68,
        "max_bullets_recent": 6,
        "max_bullets_older": 3,
        "max_summary_chars": 650,
    },
    {
        "font_pt": 8.9,
        "margin_x_in": 0.40,
        "margin_top_in": 0.34,
        "margin_bottom_in": 0.32,
        "leading_em": 0.50,
        "par_spacing_em": 0.45,
        "bullet_spacing_em": 0.50,
        "header_below_em": 0.65,
        "section_above_em": 0.82,
        "section_below_em": 0.45,
        "skill_gap_em": 0.42,
        "subline_gap_em": 0.36,
        "role_first_above_em": 0.44,
        "role_next_above_em": 0.64,
        "role_below_em": 0.34,
        "edu_above_em": 0.44,
        "edu_below_em": 0.58,
        "max_bullets_recent": 4,
        "max_bullets_older": 2,
        "max_summary_chars": 480,
    },
)


_LAYOUT_NUMERIC_KEYS: tuple[str, ...] = (
    "font_pt",
    "margin_x_in",
    "margin_top_in",
    "margin_bottom_in",
    "leading_em",
    "par_spacing_em",
    "bullet_spacing_em",
    "header_below_em",
    "section_above_em",
    "section_below_em",
    "skill_gap_em",
    "subline_gap_em",
    "role_first_above_em",
    "role_next_above_em",
    "role_below_em",
    "edu_above_em",
    "edu_below_em",
)
_TYPOGRAPHY_REFINE_TARGET_FILL = 0.94
_TYPOGRAPHY_REFINE_STEPS = 3


def _interpolate_layout(
    lo_level: dict[str, Any],
    hi_level: dict[str, Any],
    t: float,
) -> dict[str, Any]:
    """Linearly interpolate numeric typography keys between overflowing and fitting levels."""
    blended = dict(hi_level)
    for key in _LAYOUT_NUMERIC_KEYS:
        lo_val = float(lo_level[key])
        hi_val = float(hi_level[key])
        blended[key] = round(lo_val + (hi_val - lo_val) * t, 3)
    return blended


def _select_compaction_levels(max_attempts: int) -> list[dict[str, Any]]:
    """Select compaction levels ensuring level 0 and the most compact level are included."""
    total = len(_COMPACTION_LEVELS)
    attempts = max(1, min(max_attempts, total))
    if attempts == 1:
        return [_COMPACTION_LEVELS[0]]
    if attempts == 2:
        return [_COMPACTION_LEVELS[0], _COMPACTION_LEVELS[-1]]
    if attempts == 3:
        return [_COMPACTION_LEVELS[0], _COMPACTION_LEVELS[1], _COMPACTION_LEVELS[-1]]
    return list(_COMPACTION_LEVELS)


def _normalize_unicode(text: str) -> str:
    """Normalize exotic Unicode hyphens and invisible spaces for clean PDF font rendering."""
    cleaned = text
    for old, new in _UNICODE_REPLACEMENTS:
        if old in cleaned:
            cleaned = cleaned.replace(old, new)
    return cleaned


def _normalize_payload(value: Any) -> Any:
    if isinstance(value, str):
        return _normalize_unicode(value)
    if isinstance(value, list):
        return [_normalize_payload(item) for item in value]
    if isinstance(value, dict):
        return {k: _normalize_payload(v) for k, v in value.items()}
    return value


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
    rendered_content: TailoredResumeContent
    page_fill_ratio: float
    remaining_pt: float
    dropped_bullets: bool


def escape_typst(text: str) -> str:
    """Escape Typst markup characters for direct Typst string interpolation."""
    return _TYPST_ESCAPE_RE.sub(r"\\\1", text)


def _header_file_path(user_id: str, output_root: Path) -> Path:
    if not _SAFE_USER_ID_RE.match(user_id):
        raise ValueError(f"Invalid user_id for local candidate header path: {user_id!r}")
    return output_root.resolve() / f"{user_id}_header.json"


def save_local_candidate_header(
    user_id: str,
    header: CandidateHeaderInput,
    output_root: Path,
) -> Path:
    """Persist local-only resume header fields under gitignored output_root."""
    path = _header_file_path(user_id, output_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {k: v for k, v in header.model_dump(mode="json").items() if v is not None}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_local_candidate_header(
    user_id: str,
    output_root: Path,
) -> CandidateHeaderInput | None:
    """Load local-only resume header fields if saved for user_id."""
    if not _SAFE_USER_ID_RE.match(user_id):
        return None
    path = output_root.resolve() / f"{user_id}_header.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return CandidateHeaderInput.model_validate(raw)
    except (OSError, ValueError):
        return None


def resolve_candidate_header(
    settings: Settings,
    user_display_name: str | None = None,
    override: CandidateHeaderInput | None = None,
    stored_header: CandidateHeaderInput | None = None,
) -> CandidateHeaderInput:
    """Resolve candidate header from override, env settings, stored YAML, and fallback."""

    def _pick(*values: str | None) -> str | None:
        for val in values:
            if val and val.strip():
                return val.strip()
        return None

    return CandidateHeaderInput(
        full_name=_pick(
            override.full_name if override else None,
            settings.resume_candidate_name,
            stored_header.full_name if stored_header else None,
            user_display_name or "Candidate",
        ),
        email=_pick(
            override.email if override else None,
            settings.resume_candidate_email,
            stored_header.email if stored_header else None,
        ),
        phone=_pick(
            override.phone if override else None,
            settings.resume_candidate_phone,
            stored_header.phone if stored_header else None,
        ),
        location=_pick(
            override.location if override else None,
            settings.resume_candidate_location,
            stored_header.location if stored_header else None,
        ),
        linkedin=_pick(
            override.linkedin if override else None,
            settings.resume_candidate_linkedin,
            stored_header.linkedin if stored_header else None,
        ),
        github=_pick(
            override.github if override else None,
            settings.resume_candidate_github,
            stored_header.github if stored_header else None,
        ),
        website=_pick(
            override.website if override else None,
            settings.resume_candidate_website,
            stored_header.website if stored_header else None,
        ),
    )


def build_pdf_filename(full_name: str | None) -> str:
    """Build a recruiter-clean '<Name>_Resume.pdf' download filename."""
    raw = (full_name or "").strip()
    tokens = re.findall(r"[A-Za-z0-9]+", raw)
    if not tokens:
        return "Candidate_Resume.pdf"
    joined = "_".join(tokens)[:80]
    return f"{joined}_Resume.pdf"


def _compact_content(
    content: TailoredResumeContent, level: dict[str, Any]
) -> tuple[TailoredResumeContent, bool]:
    summary = content.summary.strip()
    max_summary = int(level["max_summary_chars"])
    if len(summary) > max_summary:
        clipped = summary[: max_summary - 1].rsplit(" ", 1)[0].rstrip(".,;:")
        summary = f"{clipped}."

    max_recent = level["max_bullets_recent"]
    max_older = level["max_bullets_older"]
    dropped_bullets = False
    sections: list[TailoredExperienceSection] = []
    for idx, sec in enumerate(content.experience_sections):
        clean_bullets = [b.strip() for b in sec.bullets if b.strip()]
        cap = max_recent if idx == 0 else max_older
        if cap is not None and len(clean_bullets) > int(cap):
            dropped_bullets = True
            kept_bullets = clean_bullets[: int(cap)]
        else:
            kept_bullets = clean_bullets
        sections.append(
            TailoredExperienceSection(
                organization=sec.organization,
                role=sec.role,
                location=sec.location,
                period=sec.period,
                bullets=kept_bullets,
            )
        )

    skill_groups = [
        TailoredSkillGroup(
            category=g.category,
            items=[item.strip() for item in g.items if item.strip()],
        )
        for g in content.skill_groups
        if g.items
    ]

    education = [
        EducationEntry(
            degree=edu.degree.strip(),
            institution=edu.institution.strip(),
            location=edu.location.strip() if edu.location else None,
            period=edu.period.strip() if edu.period else None,
            note=edu.note.strip() if edu.note else None,
        )
        for edu in content.education
    ]
    publications = [pub.strip() for pub in content.publications if pub.strip()]

    rendered = TailoredResumeContent(
        headline=content.headline.strip(),
        summary=summary,
        skill_groups=skill_groups,
        experience_sections=sections,
        education=education,
        publications=publications,
        education_lines=[line.strip() for line in content.education_lines if line.strip()],
    )
    return rendered, dropped_bullets


def measure_page_fill(
    pdf_or_reader: Path | PdfReader,
    *,
    margin_top_in: float,
    margin_bottom_in: float,
    font_pt: float,
) -> tuple[float, float]:
    """Compute (page_fill_ratio, remaining_pt) from page 0 text baselines via pypdf."""
    reader = PdfReader(str(pdf_or_reader)) if isinstance(pdf_or_reader, Path) else pdf_or_reader
    page = reader.pages[0]
    page_height = float(page.mediabox.height)
    top_margin_pt = margin_top_in * 72.0
    bottom_margin_pt = margin_bottom_in * 72.0
    usable_pt = max(1.0, page_height - top_margin_pt - bottom_margin_pt)

    ys: list[float] = []

    def _visitor(text: str, cm: list[float], tm: list[float], _font_dict: Any, _size: Any) -> None:
        if text and text.strip():
            y = float(cm[1]) * float(tm[4]) + float(cm[3]) * float(tm[5]) + float(cm[5])
            ys.append(y)

    page.extract_text(visitor_text=_visitor)
    if not ys:
        return 0.0, round(usable_pt, 1)

    effective_bottom = min(ys) - (0.25 * font_pt)
    used_pt = max(0.0, (page_height - top_margin_pt) - effective_bottom)
    remaining_pt = round(max(0.0, effective_bottom - bottom_margin_pt), 1)
    page_fill_ratio = round(min(1.0, max(0.0, used_pt / usable_pt)), 4)
    return page_fill_ratio, remaining_pt


def _header_payload(header: CandidateHeaderInput) -> dict[str, Any]:
    contact_parts = [
        part
        for part in (
            header.location,
            header.phone,
            header.email,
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


def _compile_once(
    *,
    typst_bin: str,
    typst_path: Path,
    pdf_path: Path,
    data_path: Path,
    header_json: dict[str, Any],
    content: TailoredResumeContent,
    level: dict[str, Any],
) -> tuple[PdfReader, TailoredResumeContent, bool]:
    """Write resume_data.json for level and run Typst once."""
    rendered_content, dropped_bullets = _compact_content(content, level)
    payload = _normalize_payload(
        {
            "layout": level,
            "header": header_json,
            "content": rendered_content.model_dump(mode="json"),
        }
    )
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

    return PdfReader(str(pdf_path)), rendered_content, dropped_bullets


def compile_one_page_resume(
    *,
    session_id: str,
    content: TailoredResumeContent,
    candidate_header: CandidateHeaderInput,
    output_root: Path,
    typst_bin: str = "typst",
    max_attempts: int = 4,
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
    selected_levels = _select_compaction_levels(max_attempts)
    last_page_count = 0

    for attempt_idx, level in enumerate(selected_levels):
        reader, rendered_content, dropped_bullets = _compile_once(
            typst_bin=typst_bin,
            typst_path=typst_path,
            pdf_path=pdf_path,
            data_path=data_path,
            header_json=header_json,
            content=content,
            level=level,
        )
        last_page_count = len(reader.pages)
        if last_page_count == 1:
            page_fill_ratio, remaining_pt = measure_page_fill(
                reader,
                margin_top_in=float(level["margin_top_in"]),
                margin_bottom_in=float(level["margin_bottom_in"]),
                font_pt=float(level["font_pt"]),
            )
            prev_level = selected_levels[attempt_idx - 1] if attempt_idx > 0 else None
            if (
                prev_level is not None
                and not dropped_bullets
                and prev_level["max_bullets_recent"] is None
                and prev_level["max_bullets_older"] is None
                and page_fill_ratio < _TYPOGRAPHY_REFINE_TARGET_FILL
            ):
                best_pdf = pdf_path.read_bytes()
                best_data = data_path.read_bytes()
                best_rendered = rendered_content
                best_fill = page_fill_ratio
                best_remaining = remaining_pt

                lo = 0.0  # overflowing level (larger typography)
                hi = 1.0  # fitting level (smaller typography)
                for _ in range(_TYPOGRAPHY_REFINE_STEPS):
                    mid = (lo + hi) / 2.0
                    mid_level = _interpolate_layout(prev_level, level, mid)
                    mid_reader, mid_rendered, _ = _compile_once(
                        typst_bin=typst_bin,
                        typst_path=typst_path,
                        pdf_path=pdf_path,
                        data_path=data_path,
                        header_json=header_json,
                        content=content,
                        level=mid_level,
                    )
                    if len(mid_reader.pages) == 1:
                        mid_fill, mid_rem = measure_page_fill(
                            mid_reader,
                            margin_top_in=float(mid_level["margin_top_in"]),
                            margin_bottom_in=float(mid_level["margin_bottom_in"]),
                            font_pt=float(mid_level["font_pt"]),
                        )
                        best_pdf = pdf_path.read_bytes()
                        best_data = data_path.read_bytes()
                        best_rendered = mid_rendered
                        best_fill = mid_fill
                        best_remaining = mid_rem
                        hi = mid
                    else:
                        lo = mid

                pdf_path.write_bytes(best_pdf)
                data_path.write_bytes(best_data)
                rendered_content = best_rendered
                page_fill_ratio = best_fill
                remaining_pt = best_remaining

            return CompileResult(
                pdf_path=pdf_path,
                typst_path=typst_path,
                pdf_filename=pdf_filename,
                page_count=1,
                compile_attempts=attempt_idx + 1,
                rendered_content=rendered_content,
                page_fill_ratio=page_fill_ratio,
                remaining_pt=remaining_pt,
                dropped_bullets=dropped_bullets,
            )

    if pdf_path.exists():
        pdf_path.unlink()
    raise ResumePageLimitError(
        f"Compiled resume exceeded 1 page ({last_page_count} pages) after "
        f"{len(selected_levels)} attempts."
    )
