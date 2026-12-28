"""Registry of supported public ATS connectors."""

from __future__ import annotations

from typing import Any

from outwall.connectors.amazon import AmazonConnector
from outwall.connectors.apple import AppleConnector
from outwall.connectors.ashby import AshbyConnector
from outwall.connectors.base import (
    BaseConnector,
    CircuitOpenError,
    ConnectorError,
    HealthCheckResult,
    NormalizedJob,
    PortalChallengeError,
    RateLimitError,
    UnsupportedConnectorError,
    WorkplaceType,
    normalize_workplace_type,
)
from outwall.connectors.comeet import ComeetConnector
from outwall.connectors.eightfold import EightfoldConnector
from outwall.connectors.google_careers import GoogleCareersConnector
from outwall.connectors.greenhouse import GreenhouseConnector
from outwall.connectors.http_client import PoliteHttpClient
from outwall.connectors.lever import LeverConnector
from outwall.connectors.oracle_recruiting import OracleRecruitingConnector
from outwall.connectors.rippling import RipplingConnector
from outwall.connectors.serpapi_google_jobs import SerpApiGoogleJobsConnector
from outwall.connectors.smartrecruiters import SmartRecruitersConnector
from outwall.connectors.ukg_pro import UkgProConnector
from outwall.connectors.workday import WorkdayConnector

CONNECTOR_REGISTRY: dict[str, type[BaseConnector]] = {
    "apple": AppleConnector,
    "amazon": AmazonConnector,
    "comeet": ComeetConnector,
    "eightfold": EightfoldConnector,
    "google_careers": GoogleCareersConnector,
    "workday": WorkdayConnector,
    "greenhouse": GreenhouseConnector,
    "lever": LeverConnector,
    "ashby": AshbyConnector,
    "oracle_recruiting": OracleRecruitingConnector,
    "rippling": RipplingConnector,
    "serpapi_google_jobs": SerpApiGoogleJobsConnector,
    "smartrecruiters": SmartRecruitersConnector,
    "ukg_pro": UkgProConnector,
}


def supported_connector_types() -> list[str]:
    """Return sorted list of supported connector type identifiers."""
    return sorted(CONNECTOR_REGISTRY.keys())


def get_connector(
    connector_type: str,
    company_id: str,
    config: dict[str, Any],
    http_client: PoliteHttpClient,
) -> BaseConnector:
    """Instantiate a registered ATS connector or raise UnsupportedConnectorError."""
    cls = CONNECTOR_REGISTRY.get(connector_type)
    if cls is None:
        supported = ", ".join(supported_connector_types())
        raise UnsupportedConnectorError(
            f"Unsupported connector_type '{connector_type}'. Supported types: {supported}"
        )
    return cls(company_id=company_id, config=config, http_client=http_client)


__all__ = [
    "AmazonConnector",
    "AppleConnector",
    "AshbyConnector",
    "BaseConnector",
    "CONNECTOR_REGISTRY",
    "CircuitOpenError",
    "ComeetConnector",
    "ConnectorError",
    "EightfoldConnector",
    "GoogleCareersConnector",
    "GreenhouseConnector",
    "HealthCheckResult",
    "LeverConnector",
    "NormalizedJob",
    "OracleRecruitingConnector",
    "PoliteHttpClient",
    "PortalChallengeError",
    "RateLimitError",
    "RipplingConnector",
    "SerpApiGoogleJobsConnector",
    "SmartRecruitersConnector",
    "UkgProConnector",
    "UnsupportedConnectorError",
    "WorkdayConnector",
    "WorkplaceType",
    "get_connector",
    "normalize_workplace_type",
    "supported_connector_types",
]
