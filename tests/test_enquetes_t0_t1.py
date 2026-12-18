from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.database import get_db
from app.main import app
from app.routers import dashboard


def _cliente(monkeypatch, payloads):
    monkeypatch.setattr(dashboard, "_latest_payload", lambda db, endpoint: payloads.get(endpoint))
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1, role="usuario")
    return TestClient(app)


def test_sem_enquete_gravada_avisa_que_nao_ha_dados(monkeypatch):
    try:
        r = _cliente(monkeypatch, {}).get("/api/v1/enquetes-t0-t1?trilha=45")
        assert r.status_code == 200
        assert r.json() == {"disponivel": False, "trilha_id": "45"}
    finally:
        app.dependency_overrides.clear()


def test_devolve_o_ultimo_resultado_gravado_da_trilha(monkeypatch):
    payload = {"trilha_id": "45", "respondentes": {"t0": 14, "t1": 4, "pareados": 4}, "comparacao": []}
    try:
        r = _cliente(monkeypatch, {"/enquetes/t0-t1/45": payload}).get("/api/v1/enquetes-t0-t1?trilha=45")
        assert r.json()["disponivel"] is True
        assert r.json()["respondentes"]["pareados"] == 4
    finally:
        app.dependency_overrides.clear()


def test_exige_login():
    app.dependency_overrides.clear()
    r = TestClient(app).get("/api/v1/enquetes-t0-t1?trilha=45")
    assert r.status_code == 401
