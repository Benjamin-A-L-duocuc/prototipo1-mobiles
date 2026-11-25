"""ACIS sync microservice.

Run from this folder:
    uvicorn main:app --reload --host 127.0.0.1 --port 8000

Then forward port 8000 in the VS Code Ports tab and put the forwarded HTTPS URL
in the Android app's local.properties as acis.backend.url.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import uuid
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

import db


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="ACIS Sync API", version="1.0.0", lifespan=lifespan)

DEFAULT_API_KEY = "acis-dev-key"
MAX_PULL = 500


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = os.getenv("ACIS_API_KEY", DEFAULT_API_KEY)
    if x_api_key is None or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="API key inválida")


class SyncOp(BaseModel):
    op_id: str = Field(min_length=8, max_length=100)
    entity: str
    entity_id: str
    action: Literal["upsert", "delete"]
    payload: dict[str, Any] = Field(default_factory=dict)
    device_time: int | None = None
    client_version: int | None = None


class PushRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=100)
    ops: list[SyncOp] = Field(default_factory=list, max_length=200)


def _apply_op(conn, op: SyncOp, created_at: int) -> dict[str, Any]:
    if op.entity not in db.ENTITY_SPECS:
        raise ValueError(f"Entidad desconocida: {op.entity}")
    payload = dict(op.payload)
    key = db.ENTITY_SPECS[op.entity]["key"]
    if op.action == "upsert":
        payload[key] = payload.get(key, op.entity_id)
        return db.upsert_entity(conn, op.entity, payload, created_at)
    return db.delete_entity(conn, op.entity, op.entity_id, created_at)


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "acis-sync", "db": str(db.DB_PATH)}


@app.post("/sync/push", dependencies=[Depends(require_api_key)])
def push(request: PushRequest) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    with db.connection() as conn:
        for op in request.ops:
            conn.execute("SAVEPOINT acis_op")
            try:
                seen = conn.execute(
                    "SELECT response_json FROM sync_ops WHERE op_id = ?", (op.op_id,)
                ).fetchone()
                if seen is not None:
                    response = json.loads(seen["response_json"])
                    response["duplicate"] = True
                else:
                    response = _apply_op(conn, op, db.now_ms())
                    response["duplicate"] = False
                    conn.execute(
                        "INSERT INTO sync_ops(op_id, entity, entity_id, response_json, created_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (
                            op.op_id,
                            op.entity,
                            op.entity_id,
                            json.dumps(response, ensure_ascii=False),
                            db.now_ms(),
                        ),
                    )
                conn.execute("RELEASE acis_op")
            except Exception as exc:  # one bad op must not block the rest of the batch
                conn.execute("ROLLBACK TO acis_op")
                conn.execute("RELEASE acis_op")
                response = {
                    "status": "rejected",
                    "entity": op.entity,
                    "entity_id": op.entity_id,
                    "reason": str(exc),
                    "duplicate": False,
                }
            results.append({"op_id": op.op_id, **response})
    return {"server_time": db.now_ms(), "results": results}


@app.get("/sync/pull", dependencies=[Depends(require_api_key)])
def pull(since: int = 0, limit: int = 100) -> dict[str, Any]:
    safe_limit = max(1, min(limit, MAX_PULL))
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT id, entity, entity_id, action, payload_json, version, created_at "
            "FROM change_log WHERE id > ? ORDER BY id ASC LIMIT ?",
            (since, safe_limit),
        ).fetchall()
    changes = [
        {
            "cursor": row["id"],
            "entity": row["entity"],
            "entity_id": row["entity_id"],
            "action": row["action"],
            "payload": json.loads(row["payload_json"]),
            "version": row["version"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]
    next_cursor = changes[-1]["cursor"] if changes else since
    return {"changes": changes, "next_cursor": next_cursor, "server_time": db.now_ms()}


@app.post("/evidence/{ot_id}", dependencies=[Depends(require_api_key)])
async def upload_evidence(
    ot_id: str,
    file: UploadFile = File(...),
    comentario: str = Form(""),
    created_at: int | None = Form(None),
) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", ot_id):
        raise HTTPException(status_code=400, detail="ID de OT inválido")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Archivo vacío")
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="La imagen supera 20 MB")

    db.EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"evidencia_{ot_id}_{uuid.uuid4().hex}.jpg"
    target = db.EVIDENCE_DIR / filename
    target.write_bytes(content)

    stamp = created_at or db.now_ms()
    payload = {
        "id": int(stamp),
        "ot_id": ot_id,
        "path": str(target.relative_to(db.DB_PATH.parent)),
        "created_at": stamp,
        "comentario": comentario[:300],
    }
    with db.connection() as conn:
        result = db.upsert_entity(conn, "evidence", payload, db.now_ms())
    return {**result, "file": payload["path"]}
