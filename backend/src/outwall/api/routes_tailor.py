"""Resume Tailoring Studio REST endpoints (gap check, confirm, session, PDF stream)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from outwall.api.deps import (
    get_current_user_id,
    get_db,
    get_llm_http_client,
    get_sleep_fn,
)
from outwall.config import get_settings
from outwall.schemas import (
    TailorSessionConfirmRequest,
    TailorSessionCreateRequest,
    TailorSessionResponse,
)
from outwall.scoring.base import ScorerConfigError, ScorerError
from outwall.tailoring.service import (
    confirm_tailor_session,
    create_tailor_session,
    get_tailor_session,
    list_job_tailor_sessions,
    tailor_session_to_response,
)

router = APIRouter(prefix="/api/v1", tags=["tailor"])


@router.post(
    "/jobs/{job_id}/tailor/sessions",
    response_model=TailorSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_job_tailor_session(
    job_id: str,
    payload: TailorSessionCreateRequest | None = None,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    llm_http_client: httpx.Client | None = Depends(get_llm_http_client),
    sleep_fn: Callable[[float], None] | None = Depends(get_sleep_fn),
) -> TailorSessionResponse:
    """Compare JD vs. Dossier to extract 0–5 gap questions (or auto-compile if 0 gaps)."""
    req = payload or TailorSessionCreateRequest()
    settings = get_settings()
    try:
        session_obj = create_tailor_session(
            db,
            user_id=user_id,
            job_id=job_id,
            payload=req,
            settings=settings,
            http_client=llm_http_client,
            sleep_fn=sleep_fn,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (ValueError, ScorerConfigError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ScorerError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return tailor_session_to_response(session_obj)


@router.get(
    "/jobs/{job_id}/tailor/sessions",
    response_model=list[TailorSessionResponse],
)
def list_tailor_sessions_for_job(
    job_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> list[TailorSessionResponse]:
    """List user-scoped tailored resume version history for a job ordered newest first."""
    try:
        rows = list_job_tailor_sessions(db, user_id=user_id, job_id=job_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [tailor_session_to_response(row) for row in rows]


@router.get(
    "/tailor/sessions/{session_id}",
    response_model=TailorSessionResponse,
)
def get_tailor_session_detail(
    session_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> TailorSessionResponse:
    """Fetch metadata, gap Q&A, tailored content, and interview prep for a session."""
    session_obj = get_tailor_session(db, user_id=user_id, session_id=session_id)
    if session_obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tailor session '{session_id}' not found.",
        )
    return tailor_session_to_response(session_obj)


@router.post(
    "/tailor/sessions/{session_id}/confirm",
    response_model=TailorSessionResponse,
)
def confirm_job_tailor_session(
    session_id: str,
    payload: TailorSessionConfirmRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    llm_http_client: httpx.Client | None = Depends(get_llm_http_client),
    sleep_fn: Callable[[float], None] | None = Depends(get_sleep_fn),
) -> TailorSessionResponse:
    """Confirm gap answers, persist opted-in Dossier updates, and compile 1-page PDF."""
    settings = get_settings()
    try:
        session_obj = confirm_tailor_session(
            db,
            user_id=user_id,
            session_id=session_id,
            payload=payload,
            settings=settings,
            http_client=llm_http_client,
            sleep_fn=sleep_fn,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except ScorerConfigError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return tailor_session_to_response(session_obj)


@router.get(
    "/tailor/sessions/{session_id}/pdf",
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Compiled 1-page PDF resume"},
        404: {"description": "Tailor session not found"},
        409: {"description": "Tailor session PDF is not completed or failed 1-page gate"},
    },
)
def download_tailor_session_pdf(
    session_id: str,
    download: bool = Query(default=False),
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> Response:
    """Stream the compiled 1-page Typst PDF with a recruiter-clean filename."""
    session_obj = get_tailor_session(db, user_id=user_id, session_id=session_id)
    if session_obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tailor session '{session_id}' not found.",
        )

    if session_obj.status != "completed" or session_obj.page_count != 1 or not session_obj.pdf_path:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Tailor session '{session_id}' PDF is not ready "
                f"(status={session_obj.status})."
            ),
        )

    pdf_file = Path(session_obj.pdf_path)
    if not pdf_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Compiled PDF artifact for session '{session_id}' is missing on disk.",
        )

    filename = session_obj.pdf_filename or "Candidate_Resume.pdf"
    disposition = "attachment" if download else "inline"
    return Response(
        content=pdf_file.read_bytes(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
