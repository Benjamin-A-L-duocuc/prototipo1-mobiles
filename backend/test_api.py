import sqlite3

import pytest
from fastapi.testclient import TestClient

import db
import main

KEY = "acis-dev-key"
HEADERS = {"X-API-Key": KEY}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ACIS_API_KEY", KEY)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "acis.db")
    monkeypatch.setattr(db, "EVIDENCE_DIR", tmp_path / "evidence")
    db.init_db()
    with TestClient(main.app) as test_client:
        yield test_client


def _op(op_id, entity="ots", entity_id="OT-9001", action="upsert", **payload):
    return {
        "op_id": op_id,
        "entity": entity,
        "entity_id": entity_id,
        "action": action,
        "payload": {"id": entity_id, **payload},
        "device_time": 1000,
        "client_version": 1,
    }


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_push_requires_api_key(client):
    response = client.post("/sync/push", json={"device_id": "phone-1", "ops": []})
    assert response.status_code == 401


def test_push_is_idempotent(client):
    op = _op("op-idempotency-0001", estado="Asignada", prioridad="Alta")
    first = client.post("/sync/push", headers=HEADERS, json={"device_id": "phone-1", "ops": [op]})
    second = client.post("/sync/push", headers=HEADERS, json={"device_id": "phone-1", "ops": [op]})

    assert first.status_code == 200
    assert first.json()["results"][0]["status"] == "accepted"
    assert first.json()["results"][0]["duplicate"] is False
    assert second.json()["results"][0]["duplicate"] is True

    with db.connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM ots WHERE id = 'OT-9001'").fetchone()[0]
    assert count == 1


def test_one_bad_operation_does_not_block_the_batch(client):
    good = _op("op-batch-good-0001", estado="Aceptada")
    bad = _op("op-batch-bad--0001", entity="tabla_inexistente")
    response = client.post(
        "/sync/push", headers=HEADERS, json={"device_id": "phone-1", "ops": [good, bad]}
    )

    results = response.json()["results"]
    assert results[0]["status"] == "accepted"
    assert results[1]["status"] == "rejected"

    with db.connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM ots WHERE id = 'OT-9001'").fetchone()[0]
    assert count == 1


def test_pull_returns_changes_with_cursor(client):
    op = _op("op-pull-cursor-0001", estado="Cerrada", diagnostico="Revisado")
    client.post("/sync/push", headers=HEADERS, json={"device_id": "phone-1", "ops": [op]})

    first = client.get("/sync/pull", headers=HEADERS, params={"since": 0}).json()
    assert len(first["changes"]) == 1
    assert first["changes"][0]["entity"] == "ots"
    assert first["changes"][0]["payload"]["id"] == "OT-9001"
    assert first["next_cursor"] > 0

    second = client.get(
        "/sync/pull", headers=HEADERS, params={"since": first["next_cursor"]}
    ).json()
    assert second["changes"] == []


def test_server_rejects_client_supplied_server_version(client):
    op = _op("op-no-forge-version", server_version=999, updated_at=1)
    response = client.post("/sync/push", headers=HEADERS, json={"device_id": "phone-1", "ops": [op]})
    assert response.json()["results"][0]["status"] == "rejected"

    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM ots").fetchone()[0] == 0


def test_delete_is_logged_as_a_change(client):
    client.post(
        "/sync/push",
        headers=HEADERS,
        json={"device_id": "phone-1", "ops": [_op("op-delete-create-01", estado="Pendiente")]},
    )
    client.post(
        "/sync/push",
        headers=HEADERS,
        json={
            "device_id": "phone-1",
            "ops": [_op("op-delete-apply-001", action="delete")],
        },
    )

    changes = client.get("/sync/pull", headers=HEADERS).json()["changes"]
    assert [change["action"] for change in changes] == ["upsert", "delete"]


def test_all_mirrored_entities_round_trip(client):
    samples = {
        "ots": {"id": "OT-9100", "estado": "Pendiente", "diagnostico": ""},
        "clients": {"id": 91, "nombre": "Cliente prueba"},
        "locations": {"id": 91, "cliente_id": 91, "nombre": "Local prueba"},
        "equipment": {"id": "EQ-910", "local_id": 91, "nombre": "Equipo prueba"},
        "materials": {"id": 910, "ot_id": "OT-9100", "nombre": "Material", "cantidad": 1, "unidad": "un"},
        "sync_items": {"id": 910, "tipo": "Prueba", "detalle": "Detalle", "icono": "check"},
        "users": {
            "id": 91,
            "username": "prueba.usuario",
            "role": "tecnico",
            "name": "Prueba",
            "password_hash": "hash-secreto",
        },
        "evidence": {"id": 910, "ot_id": "OT-9100", "path": "evidence/foto.jpg", "created_at": 1000},
        "check_ins": {"ot_id": "OT-9100", "source": "gps", "created_at": 1000},
        "ot_events": {"id": 910, "ot_id": "OT-9100", "tipo": "Creación", "created_at": 1000},
        "ot_activities": {"id": 910, "ot_id": "OT-9100", "descripcion": "Actividad", "created_at": 1000},
        "ot_conformities": {"ot_id": "OT-9100", "firmante": "Cliente", "conforme": 1, "created_at": 1000},
    }
    ops = [
        {
            "op_id": f"op-roundtrip-{index:03d}",
            "entity": entity,
            "entity_id": str(next(iter(payload.values()))),
            "action": "upsert",
            "payload": payload,
        }
        for index, (entity, payload) in enumerate(samples.items())
    ]
    response = client.post("/sync/push", headers=HEADERS, json={"device_id": "phone-1", "ops": ops})
    results = response.json()["results"]
    assert all(item["status"] == "accepted" for item in results), results

    changes = client.get("/sync/pull", headers=HEADERS, params={"limit": 200}).json()["changes"]
    assert {item["entity"] for item in changes} == set(samples)
    user_change = next(item for item in changes if item["entity"] == "users")
    assert "password_hash" not in user_change["payload"]


def test_evidence_upload_stores_file_and_row(client):
    response = client.post(
        "/evidence/OT-9001",
        headers=HEADERS,
        files={"file": ("foto.jpg", b"contenido-jpeg", "image/jpeg")},
        data={"comentario": "Evidencia de prueba"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "accepted"

    stored = db.DB_PATH.parent / body["file"]
    assert stored.read_bytes() == b"contenido-jpeg"

    with db.connection() as conn:
        row = conn.execute("SELECT comentario FROM evidence WHERE ot_id = 'OT-9001'").fetchone()
    assert row["comentario"] == "Evidencia de prueba"
