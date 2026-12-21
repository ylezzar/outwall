"""User-scoped candidate Dossier CRUD and runtime YAML import endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from outwall.api.deps import get_current_user_id, get_db
from outwall.config import get_settings
from outwall.schemas import (
    DossierAppendRequest,
    DossierResponse,
    DossierUpsertRequest,
    DossierYamlExportResponse,
    DossierYamlImportRequest,
)
from outwall.services.dossier import (
    append_to_dossier,
    dossier_to_response,
    export_dossier_yaml,
    extract_candidate_header_from_yaml,
    get_dossier,
    import_dossier_yaml,
    upsert_dossier,
)
from outwall.tailoring.compiler import (
    load_local_candidate_header,
    save_local_candidate_header,
)

router = APIRouter(prefix="/api/v1/dossier", tags=["dossier"])


@router.get("", response_model=DossierResponse)
def read_dossier(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> DossierResponse:
    """Return the active user's configured Dossier."""
    dossier = get_dossier(db, user_id)
    if dossier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dossier not configured for current user.",
        )
    return dossier_to_response(dossier)


@router.put("", response_model=DossierResponse)
def put_dossier(
    payload: DossierUpsertRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> DossierResponse:
    """Create or replace the active user's Dossier."""
    dossier = upsert_dossier(db, user_id, payload, source_format="json")
    return dossier_to_response(dossier)


@router.patch("", response_model=DossierResponse)
def patch_dossier(
    payload: DossierAppendRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> DossierResponse:
    """Incrementally append skills, guardrails, verified facts, or experience bullets."""
    dossier = append_to_dossier(db, user_id, payload)
    return dossier_to_response(dossier)


@router.get("/export-yaml", response_model=DossierYamlExportResponse)
def get_export_dossier_yaml(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> DossierYamlExportResponse:
    """Export the active user's Dossier as import-compatible master_experience.yaml."""
    dossier = get_dossier(db, user_id)
    if dossier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dossier not configured for current user.",
        )
    header = load_local_candidate_header(user_id, get_settings().tailor_output_dir)
    return DossierYamlExportResponse(
        filename="master_experience.yaml",
        yaml_content=export_dossier_yaml(dossier, header=header),
    )


@router.post("/import-yaml", response_model=DossierResponse)
def post_import_dossier_yaml(
    payload: DossierYamlImportRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> DossierResponse:
    """Import a runtime experience YAML document into the active user's Dossier."""
    try:
        dossier = import_dossier_yaml(db, user_id, payload.yaml_content)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    header = extract_candidate_header_from_yaml(payload.yaml_content)
    if header is not None:
        save_local_candidate_header(user_id, header, output_root=get_settings().tailor_output_dir)
    return dossier_to_response(dossier)
