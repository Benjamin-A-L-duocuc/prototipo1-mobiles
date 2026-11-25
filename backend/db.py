"""Durable local SQLite store for the ACIS sync microservice.

The app's local database stays authoritative while the phone is offline.
This service is the authoritative store once operations are acknowledged.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

_BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("ACIS_DB_PATH", str(_BASE_DIR / "data" / "acis.db")))
EVIDENCE_DIR = Path(os.getenv("ACIS_EVIDENCE_DIR", str(DB_PATH.parent / "evidence")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS ots (
    id TEXT PRIMARY KEY, cliente TEXT NOT NULL DEFAULT '', local TEXT NOT NULL DEFAULT '',
    direccion TEXT NOT NULL DEFAULT '', equipo TEXT NOT NULL DEFAULT '', equipoId TEXT NOT NULL DEFAULT '',
    tipo TEXT NOT NULL DEFAULT '', prioridad TEXT NOT NULL DEFAULT '', estado TEXT NOT NULL DEFAULT '',
    sla TEXT NOT NULL DEFAULT '', distancia TEXT NOT NULL DEFAULT '', descripcion TEXT NOT NULL DEFAULT '',
    exterior INTEGER NOT NULL DEFAULT 0, cliente_id INTEGER, local_id INTEGER, tecnico_id INTEGER,
    programada_para INTEGER, creada_en INTEGER NOT NULL DEFAULT 0, aceptada_en INTEGER,
    check_in_en INTEGER, check_out_en INTEGER, cerrada_en INTEGER, conformada_en INTEGER,
    diagnostico TEXT NOT NULL DEFAULT '', server_version INTEGER NOT NULL DEFAULT 1,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY, nombre TEXT NOT NULL DEFAULT '', contacto TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '', telefono TEXT NOT NULL DEFAULT '', activo INTEGER NOT NULL DEFAULT 1,
    server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL, nombre TEXT NOT NULL DEFAULT '',
    direccion TEXT NOT NULL DEFAULT '', comuna TEXT NOT NULL DEFAULT '', latitud REAL, longitud REAL,
    activo INTEGER NOT NULL DEFAULT 1, server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS equipment (
    id TEXT PRIMARY KEY, local_id INTEGER NOT NULL, nombre TEXT NOT NULL DEFAULT '',
    tipo TEXT NOT NULL DEFAULT '', exterior INTEGER NOT NULL DEFAULT 0,
    ultima_mantencion TEXT NOT NULL DEFAULT '', activo INTEGER NOT NULL DEFAULT 1,
    server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS materials (
    id INTEGER PRIMARY KEY, ot_id TEXT, nombre TEXT NOT NULL DEFAULT '', cantidad INTEGER NOT NULL DEFAULT 0,
    unidad TEXT NOT NULL DEFAULT '', server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_items (
    id INTEGER PRIMARY KEY, tipo TEXT NOT NULL DEFAULT '', detalle TEXT NOT NULL DEFAULT '',
    icono TEXT NOT NULL DEFAULT '', server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '', password_hash TEXT NOT NULL DEFAULT '', telefono TEXT NOT NULL DEFAULT '',
    disponible INTEGER NOT NULL DEFAULT 1, activo INTEGER NOT NULL DEFAULT 1, cliente_id INTEGER,
    server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY, ot_id TEXT NOT NULL, path TEXT NOT NULL, created_at INTEGER NOT NULL,
    comentario TEXT NOT NULL DEFAULT '', server_version INTEGER NOT NULL DEFAULT 1,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS check_ins (
    ot_id TEXT PRIMARY KEY, latitude REAL, longitude REAL, accuracy REAL, created_at INTEGER NOT NULL,
    source TEXT NOT NULL DEFAULT 'none', server_version INTEGER NOT NULL DEFAULT 1,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ot_events (
    id INTEGER PRIMARY KEY, ot_id TEXT NOT NULL, tipo TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT '', detalle TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL,
    server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ot_activities (
    id INTEGER PRIMARY KEY, ot_id TEXT NOT NULL, descripcion TEXT NOT NULL DEFAULT '',
    completada INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL,
    server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ot_conformities (
    ot_id TEXT PRIMARY KEY, firmante TEXT NOT NULL DEFAULT '', observacion TEXT NOT NULL DEFAULT '',
    conforme INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL,
    server_version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS change_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, entity_id TEXT NOT NULL,
    action TEXT NOT NULL, payload_json TEXT NOT NULL, version INTEGER NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_ops (
    op_id TEXT PRIMARY KEY, entity TEXT NOT NULL, entity_id TEXT NOT NULL, response_json TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_change_log_id ON change_log(id);
CREATE INDEX IF NOT EXISTS idx_change_log_entity ON change_log(entity, entity_id);
"""

# Columns accepted from clients. Server-owned columns (server_version, updated_at)
# are deliberately excluded so a phone cannot forge them.
ENTITY_SPECS: dict[str, dict[str, Any]] = {
    "ots": {
        "key": "id",
        "columns": (
            "id", "cliente", "local", "direccion", "equipo", "equipoId", "tipo", "prioridad",
            "estado", "sla", "distancia", "descripcion", "exterior", "cliente_id", "local_id",
            "tecnico_id", "programada_para", "creada_en", "aceptada_en", "check_in_en",
            "check_out_en", "cerrada_en", "conformada_en", "diagnostico",
        ),
    },
    "clients": {"key": "id", "columns": ("id", "nombre", "contacto", "email", "telefono", "activo")},
    "locations": {
        "key": "id",
        "columns": ("id", "cliente_id", "nombre", "direccion", "comuna", "latitud", "longitud", "activo"),
    },
    "equipment": {
        "key": "id",
        "columns": ("id", "local_id", "nombre", "tipo", "exterior", "ultima_mantencion", "activo"),
    },
    "materials": {"key": "id", "columns": ("id", "ot_id", "nombre", "cantidad", "unidad")},
    "sync_items": {"key": "id", "columns": ("id", "tipo", "detalle", "icono")},
    "users": {
        "key": "id",
        "columns": (
            "id", "username", "role", "name", "password_hash", "telefono", "disponible",
            "activo", "cliente_id",
        ),
        "private": ("password_hash",),
    },
    "evidence": {"key": "id", "columns": ("id", "ot_id", "path", "created_at", "comentario")},
    "check_ins": {
        "key": "ot_id",
        "columns": ("ot_id", "latitude", "longitude", "accuracy", "created_at", "source"),
    },
    "ot_events": {
        "key": "id",
        "columns": ("id", "ot_id", "tipo", "actor", "detalle", "created_at"),
    },
    "ot_activities": {
        "key": "id",
        "columns": ("id", "ot_id", "descripcion", "completada", "created_at"),
    },
    "ot_conformities": {
        "key": "ot_id",
        "columns": ("ot_id", "firmante", "observacion", "conforme", "created_at"),
    },
}


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with connection() as conn:
        conn.executescript(SCHEMA)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)


def now_ms() -> int:
    return int(time.time() * 1000)


def _row_dict(row: sqlite3.Row | None, private: tuple[str, ...] = ()) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: v for k, v in dict(row).items() if k not in private}


def fetch_row(conn: sqlite3.Connection, entity: str, entity_id: Any) -> dict[str, Any] | None:
    spec = ENTITY_SPECS[entity]
    private = spec.get("private", ())
    cur = conn.execute(
        f"SELECT * FROM {entity} WHERE {spec['key']} = ?", (entity_id,)
    )
    return _row_dict(cur.fetchone(), private)


def log_change(
    conn: sqlite3.Connection,
    entity: str,
    entity_id: Any,
    action: str,
    payload: dict[str, Any],
    version: int,
    created_at: int,
) -> None:
    conn.execute(
        "INSERT INTO change_log(entity, entity_id, action, payload_json, version, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (entity, str(entity_id), action, json.dumps(payload, ensure_ascii=False), version, created_at),
    )


def upsert_entity(
    conn: sqlite3.Connection, entity: str, payload: dict[str, Any], created_at: int
) -> dict[str, Any]:
    spec = ENTITY_SPECS[entity]
    allowed = spec["columns"]
    unknown = set(payload) - set(allowed)
    if unknown:
        raise ValueError(f"Campos no permitidos para {entity}: {', '.join(sorted(unknown))}")
    key = spec["key"]
    if payload.get(key) in (None, ""):
        raise ValueError(f"Falta la clave {key} para {entity}")

    previous = fetch_row(conn, entity, payload[key])
    version = int(previous.get("server_version", 0)) + 1 if previous else 1
    # Only send columns the client actually provided: inserting NULL explicitly
    # would override SQLite's NOT NULL DEFAULT '' columns, and on conflict it
    # would erase fields the client did not touch.
    values = {col: payload[col] for col in allowed if col in payload}
    values["server_version"] = version
    values["updated_at"] = created_at

    columns = list(values)
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(f"{col}=excluded.{col}" for col in columns if col != key)
    conn.execute(
        f"INSERT INTO {entity} ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT({key}) DO UPDATE SET {updates}",
        tuple(values[col] for col in columns),
    )

    stored = fetch_row(conn, entity, payload[key])
    if stored is None:
        raise RuntimeError("No se pudo leer la fila escrita")
    log_change(conn, entity, str(payload[key]), "upsert", stored, version, created_at)
    return {"status": "accepted", "entity": entity, "entity_id": str(payload[key]), "version": version}


def delete_entity(
    conn: sqlite3.Connection, entity: str, entity_id: Any, created_at: int
) -> dict[str, Any]:
    spec = ENTITY_SPECS[entity]
    previous = fetch_row(conn, entity, entity_id)
    if previous is None:
        return {"status": "accepted", "entity": entity, "entity_id": str(entity_id), "version": 0}
    version = int(previous.get("server_version", 0)) + 1
    conn.execute(f"DELETE FROM {entity} WHERE {spec['key']} = ?", (entity_id,))
    log_change(
        conn,
        entity,
        str(entity_id),
        "delete",
        {spec["key"]: entity_id},
        version,
        created_at,
    )
    return {"status": "accepted", "entity": entity, "entity_id": str(entity_id), "version": version}
