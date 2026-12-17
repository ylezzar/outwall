"""Offline tests for single-origin static PWA and API serving."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from outwall.main import create_app


def test_single_origin_static_serving_spa_fallback_and_api_json_404(
    tmp_path: Path,
) -> None:
    static_dir = tmp_path / "static"
    assets_dir = static_dir / "assets"
    assets_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text(
        "<!doctype html><html><body>Outwall Scout HQ</body></html>",
        encoding="utf-8",
    )
    (static_dir / "manifest.webmanifest").write_text(
        '{"name":"Outwall","short_name":"Outwall"}',
        encoding="utf-8",
    )
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    db_url = f"sqlite+pysqlite:///{tmp_path / 'static_test.db'}"
    app = create_app(
        database_url=db_url,
        enable_background_workers=False,
        static_dir=static_dir,
    )
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        manifest = client.get("/manifest.webmanifest")
        assert manifest.status_code == 200
        assert '"name":"Outwall"' in manifest.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text

        for route in ("/", "/expeditions", "/territories", "/dossier", "/settings"):
            spa = client.get(route)
            assert spa.status_code == 200
            assert "Outwall Scout HQ" in spa.text

        missing_api = client.get("/api/v1/does-not-exist")
        assert missing_api.status_code == 404
        assert missing_api.headers["content-type"].startswith("application/json")
        assert missing_api.json()["detail"] == "Not Found"
