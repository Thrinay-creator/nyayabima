from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def test_anonymous_session_init_refresh_and_cookie():
    with TestClient(app) as client:
        resp = client.post("/api/session")
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["retention_days"] == settings.SESSION_TTL_DAYS
        assert settings.SESSION_COOKIE_NAME in client.cookies

        # Calling POST /api/session again with valid cookie reuses the same session
        resp2 = client.post("/api/session")
        assert resp2.status_code == 200
        assert resp2.json()["session_id"] == data["session_id"]

        # Refresh rotates jti and keeps session valid
        old_cookie = client.cookies.get(settings.SESSION_COOKIE_NAME)
        ref = client.post("/api/session/refresh")
        assert ref.status_code == 200
        new_cookie = client.cookies.get(settings.SESSION_COOKIE_NAME)
        assert new_cookie != old_cookie

        # Replaying old rotated cookie is rejected
        with TestClient(app) as replay_client:
            replay_client.cookies.set(settings.SESSION_COOKIE_NAME, old_cookie)
            assert replay_client.get("/api/session").status_code == 401


def test_max_cases_per_session_limit(monkeypatch):
    monkeypatch.setattr(settings, "MAX_CASES_PER_SESSION", 2)
    with TestClient(app) as client:
        assert client.post("/api/session").status_code == 201
        assert client.post("/api/cases", json={"title": "Case 1", "insurance_type": "health"}).status_code == 201
        assert client.post("/api/cases", json={"title": "Case 2", "insurance_type": "health"}).status_code == 201
        c3 = client.post("/api/cases", json={"title": "Case 3", "insurance_type": "health"})
        assert c3.status_code == 429


def test_cross_session_case_isolation_and_delete():
    with TestClient(app) as c1, TestClient(app) as c2:
        assert c1.post("/api/session").status_code == 201
        assert c2.post("/api/session").status_code == 201

        created = c1.post(
            "/api/cases",
            json={"title": "Health Claim #101", "insurance_type": "health", "insurer_name": "Star Health"},
        )
        assert created.status_code == 201
        case_id = created.json()["case_id"]

        # Visitor 2 cannot read, delete, or get checklist for Visitor 1's case
        assert c2.get(f"/api/cases/{case_id}").status_code == 404
        assert c2.delete(f"/api/cases/{case_id}").status_code == 404
        assert c2.get(f"/api/cases/{case_id}/checklist").status_code == 404

        # Visitor 1 can read checklist and delete session
        chk = c1.get(f"/api/cases/{case_id}/checklist")
        assert chk.status_code == 200
        assert len(chk.json()["steps"]) == 3
        assert c1.delete("/api/session").status_code == 204
        assert c1.get("/api/cases").status_code == 401
