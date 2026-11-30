from fastapi.testclient import TestClient

from app.main import create_app


def test_health_reports_db_down_without_crashing(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(database_url="postgresql+psycopg://x:y@127.0.0.1:1/none")
    resp = TestClient(create_app(s)).get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.json()["db"] == "down"


def test_health_reports_demo_switch_state(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(database_url="postgresql+psycopg://x:y@127.0.0.1:1/none")
    body = TestClient(create_app(s)).get("/health").json()
    assert body["demo_allow_unreviewed_criteria"] is False
