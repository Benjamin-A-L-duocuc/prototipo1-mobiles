# ACIS Sync API

Local microservice that acts as the authoritative database once the phone is online. The Android app keeps its SQLite database and outbox while offline, then pushes pending operations and pulls server changes.

## Run locally

Requires Python 3.13+ (verified on 3.14).

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

If `python -m uvicorn` reports `No module named uvicorn`, the virtual environment is active but its dependencies were never installed: run `python -m pip install -r requirements.txt` again.

- API docs: `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/health`
- Database: `backend/data/acis.db` (SQLite, WAL mode)
- Photos: `backend/data/evidence/`
- API key: header `X-API-Key`; default `acis-dev-key`, override with the `ACIS_API_KEY` environment variable.

## Expose it to the phone

1. Keep `uvicorn` running.
2. In VS Code, open the **Terminal → Ports** tab, click **Forward a Port**, enter `8000`.
3. Right-click the port → **Port Visibility → Public** (a native app cannot do the Microsoft private-tunnel login). The API key header is the protection in this development setup.
4. Copy the **Forwarded Address** (an `https://...` URL) into the Android app's `local.properties` as `acis.backend.url=https://...`.
5. The phone only needs internet; no USB connection is required for sync. VS Code and the PC must stay on.

The forwarded URL may change when the tunnel is recreated; change the config value, not the Kotlin code.

## Endpoints

- `GET /health` — liveness.
- `POST /sync/push` — batch of operations. Each operation has a client-generated `op_id`; re-sending the same `op_id` returns the original result without applying it twice. Results are per item, so one invalid operation cannot block the rest.
- `GET /sync/pull?since=<cursor>&limit=<n>` — changes after a cursor, with `next_cursor`.
- `POST /evidence/{ot_id}` — multipart photo upload; stores the file and an `evidence` row.

## Inspecting the data

Everything is stored in `backend/data/acis.db` (SQLite, WAL mode) and photos in `backend/data/evidence/`.

- Open the file with [DB Browser for SQLite](https://sqlitebrowser.org/) for a GUI.
- Or use the API: `GET /sync/pull?since=0&limit=500` with `X-API-Key` returns the full change log as JSON; interactive docs at `http://127.0.0.1:8000/docs`.
- Or print row counts per table:
  ```powershell
  @'
  import sqlite3
  c = sqlite3.connect("backend/data/acis.db")
  for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"):
      print(t, c.execute("select count(*) from " + t).fetchone()[0])
  '@ | .\.venv\Scripts\python.exe -
  ```

## Multiple devices

All devices configured with the same `acis.backend.url` and `acis.api.key` share this one database. Each device pushes its own queued operations (deduplicated by `op_id`) and pulls changes after its own cursor, so writes from one device appear on the others after they sync. `server_version`/`updated_at` are server-owned and bumped on every accepted write (last accepted write wins per row). Keep `uvicorn` running for devices to converge.

## Tests

```powershell
cd backend
python -m pytest -q
```

## Reliability rules

- Never acknowledge an operation before its row and change-log entry are committed.
- Client operation IDs are idempotency keys; the server deduplicates them.
- Server-owned columns (`server_version`, `updated_at`) cannot be set by the client.
- The app must keep local rows and photo files until the server acknowledges them.
