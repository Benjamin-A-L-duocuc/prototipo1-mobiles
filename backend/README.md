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
