"""Company management and ATS live health-check endpoints."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.api.deps import get_db, get_http_client
from outwall.connectors import PoliteHttpClient, UnsupportedConnectorError, get_connector
from outwall.models import Company
from outwall.schemas import (
    CompanyCheckItem,
    CompanyCheckRequest,
    CompanyCheckResponse,
    CompanyCreate,
    CompanyResponse,
    CompanyTestRequest,
    CompanyTestResponse,
    CompanyUpdate,
    CompanyUrlParseRequest,
    CompanyUrlParseResponse,
    assert_no_serpapi_secret_in_config,
)
from outwall.services.company_url_parser import parse_company_career_url

router = APIRouter(prefix="/api/v1/companies", tags=["companies"])


@router.get("", response_model=list[CompanyResponse])
def list_companies(
    enabled: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Company]:
    """List tracked companies, optionally filtered by enabled state."""
    stmt = select(Company).order_by(Company.id)
    if enabled is not None:
        stmt = stmt.where(Company.enabled.is_(enabled))
    return list(db.scalars(stmt).all())


@router.post("", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
def create_company(
    payload: CompanyCreate,
    db: Session = Depends(get_db),
) -> Company:
    """Register a new tracked ATS company portal."""
    existing = db.get(Company, payload.id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Company '{payload.id}' already exists.",
        )

    company = Company(
        id=payload.id,
        name=payload.name,
        connector_type=payload.connector_type,
        connector_config_json=payload.connector_config_json,
        broad_portal=payload.broad_portal,
        requires_leetcode=payload.requires_leetcode,
        enabled=payload.enabled,
    )
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


@router.post("/check", response_model=CompanyCheckResponse)
def check_companies(
    payload: CompanyCheckRequest | None = None,
    db: Session = Depends(get_db),
    http_client: PoliteHttpClient = Depends(get_http_client),
) -> CompanyCheckResponse:
    """Run live ATS connector health checks across enabled or specified companies."""
    company_ids = payload.company_ids if payload else None
    if company_ids:
        companies = list(
            db.scalars(select(Company).where(Company.id.in_(company_ids)).order_by(Company.id)).all()
        )
        found_ids = {c.id for c in companies}
        missing = [cid for cid in company_ids if cid not in found_ids]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown company_ids: {', '.join(missing)}",
            )
    else:
        companies = list(
            db.scalars(
                select(Company).where(Company.enabled.is_(True)).order_by(Company.id)
            ).all()
        )

    results: list[CompanyCheckItem] = []
    bypass_circuit = company_ids is not None and len(company_ids) == 1
    now = datetime.now(UTC)
    for company in companies:
        try:
            connector = get_connector(
                connector_type=company.connector_type,
                company_id=company.id,
                config=company.connector_config_json or {},
                http_client=http_client,
            )
            health = connector.check(bypass_circuit=bypass_circuit)
            company.last_checked_at = now
            company.last_error = None if health.ok else health.error
            results.append(
                CompanyCheckItem(
                    company_id=company.id,
                    ok=health.ok,
                    sample_count=health.sample_count,
                    note=health.note,
                    error=health.error,
                )
            )
        except UnsupportedConnectorError as exc:
            err = str(exc)
            company.last_checked_at = now
            company.last_error = err
            results.append(
                CompanyCheckItem(
                    company_id=company.id,
                    ok=False,
                    sample_count=0,
                    note="Unsupported connector type",
                    error=err,
                )
            )
        except Exception as exc:
            err = str(exc)
            company.last_checked_at = now
            company.last_error = err
            results.append(
                CompanyCheckItem(
                    company_id=company.id,
                    ok=False,
                    sample_count=0,
                    note="Health check error",
                    error=err,
                )
            )

    db.commit()
    return CompanyCheckResponse(results=results)


@router.post("/test", response_model=CompanyTestResponse)
def test_company_connection(
    payload: CompanyTestRequest,
    http_client: PoliteHttpClient = Depends(get_http_client),
) -> CompanyTestResponse:
    """Run a stateless pre-save ATS connector check without writing to the database."""
    try:
        connector = get_connector(
            connector_type=payload.connector_type,
            company_id="__preview__",
            config=payload.connector_config_json or {},
            http_client=http_client,
        )
        health = connector.check(bypass_circuit=True)
        return CompanyTestResponse(
            ok=health.ok,
            sample_count=health.sample_count,
            note=health.note,
            error=health.error,
        )
    except UnsupportedConnectorError as exc:
        return CompanyTestResponse(
            ok=False,
            sample_count=0,
            note="Unsupported connector type",
            error=str(exc),
        )
    except Exception as exc:
        return CompanyTestResponse(
            ok=False,
            sample_count=0,
            note="Health check error",
            error=str(exc),
        )


@router.post("/parse-url", response_model=CompanyUrlParseResponse)
def parse_company_url(payload: CompanyUrlParseRequest) -> CompanyUrlParseResponse:
    """Deterministically parse a supported public ATS career URL into a company draft."""
    try:
        draft = parse_company_career_url(payload.url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    return CompanyUrlParseResponse(
        id=draft.id,
        name=draft.name,
        connector_type=draft.connector_type,
        connector_config_json=draft.connector_config_json,
        broad_portal=draft.broad_portal,
    )


@router.patch("/{company_id}", response_model=CompanyResponse)
def update_company(
    company_id: str,
    payload: CompanyUpdate,
    db: Session = Depends(get_db),
) -> Company:
    """Update a tracked company's configuration or enabled status."""
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Company '{company_id}' not found.",
        )

    effective_type = (
        payload.connector_type
        if payload.connector_type is not None
        else company.connector_type
    )
    effective_config = (
        payload.connector_config_json
        if payload.connector_config_json is not None
        else company.connector_config_json
    )
    try:
        assert_no_serpapi_secret_in_config(effective_type, effective_config)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(company, field_name, value)

    db.commit()
    db.refresh(company)
    return company


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(
    company_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Remove a tracked company portal and cascade its ingested jobs."""
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Company '{company_id}' not found.",
        )
    db.delete(company)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
