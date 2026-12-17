"""Truthful, Dossier-grounded 1-page resume tailoring package."""

from outwall.tailoring.compiler import (
    CompileResult,
    ResumePageLimitError,
    TypstCompileError,
    build_pdf_filename,
    compile_one_page_resume,
    escape_typst,
    resolve_candidate_header,
)
from outwall.tailoring.guardrails import (
    enforce_tailored_guardrails,
    filter_extracted_gaps,
)
from outwall.tailoring.service import (
    confirm_tailor_session,
    create_tailor_session,
    get_tailor_session,
    list_job_tailor_sessions,
    tailor_session_to_response,
)

__all__ = [
    "CompileResult",
    "ResumePageLimitError",
    "TypstCompileError",
    "build_pdf_filename",
    "compile_one_page_resume",
    "confirm_tailor_session",
    "create_tailor_session",
    "enforce_tailored_guardrails",
    "escape_typst",
    "filter_extracted_gaps",
    "get_tailor_session",
    "list_job_tailor_sessions",
    "resolve_candidate_header",
    "tailor_session_to_response",
]
