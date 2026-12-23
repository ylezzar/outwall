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
from outwall.connectors.eightfold import EightfoldConnector
from outwall.connectors.greenhouse import GreenhouseConnector
from outwall.connectors.http_client import PoliteHttpClient
from outwall.connectors.lever import LeverConnector
from outwall.connectors.oracle_recruiting import OracleRecruitingConnector
from outwall.connectors.smartrecruiters import SmartRecruitersConnector
from outwall.connectors.workday import WorkdayConnector

CONNECTOR_REGISTRY: dict[str, type[BaseConnector]] = {
    "apple": AppleConnector,
    "amazon": AmazonConnector,
    "eightfold": EightfoldConnector,
    "workday": WorkdayConnector,
    "greenhouse": GreenhouseConnector,
    "lever": LeverConnector,
    "ashby": AshbyConnector,
    "oracle_recruiting": OracleRecruitingConnector,
    "smartrecruiters": SmartRecruitersConnector,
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
    "ConnectorError",
    "EightfoldConnector",
    "GreenhouseConnector",
    "HealthCheckResult",
    "LeverConnector",
    "NormalizedJob",
    "OracleRecruitingConnector",
    "PoliteHttpClient",
    "PortalChallengeError",
    "RateLimitError",
    "SmartRecruitersConnector",
    "UnsupportedConnectorError",
    "WorkdayConnector",
    "WorkplaceType",
    "get_connector",
    "normalize_workplace_type",
    "supported_connector_types",
]
