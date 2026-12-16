"""Export the FastAPI OpenAPI 3.1 specification to docs/openapi.json."""

from __future__ import annotations

import json
from pathlib import Path

from outwall.main import create_app


def export_openapi_schema(output_path: Path | None = None) -> Path:
    """Write the OpenAPI 3.1 JSON schema to disk without starting DB connections."""
    repo_root = Path(__file__).resolve().parents[3]
    target = output_path or (repo_root / "docs" / "openapi.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    app = create_app(database_url="sqlite+pysqlite:///:memory:")
    schema = app.openapi()
    target.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    return target


if __name__ == "__main__":
    written = export_openapi_schema()
    print(f"Exported OpenAPI schema to {written}")
