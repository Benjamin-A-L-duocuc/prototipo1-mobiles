# ACIS Servicios Técnicos — project and case context

This is the single source-of-truth document. It replaces the former `README.md` and `PROJECT_CONTEXT.md`, both of which were deleted because they contradicted the source tree. It was verified directly against `app/src/main`, the test sources and the recovered case material on 2026-11-25.

The Android app is offline-first: all writes still go to its local SQLite database first. A local FastAPI microservice in `backend/` is the authoritative store when reachable; the app pushes queued operations and pulls acknowledged changes. Weather, SLA calculation and digital signature remain prototype-only.

## 1. Case and course context (DSY1105)

- Course: `Desarrollo de Aplicaciones Móviles — DSY1105`, Duoc UC, Escuela de Informática y Telecomunicaciones.
- Case owner: ACIS Servicios Técnicos Ltda. (Concepción / Gerardo Galán).
- Domain: preventive and corrective maintenance of commercial HVAC and refrigeration systems for retail chains, supermarkets and malls in the Región Metropolitana. Each technician attends 4–6 sites per day.
- Problem as stated in the case: work orders (OT) are recorded on paper, spreadsheets or instant messaging; the supervisor assigns visits by phone, the technician writes the diagnosis in a notebook, and client conformity is at best a loose photo. The company loses traceability of the full OT cycle and cannot measure attention times or SLA compliance. Outdoor condenser units on roofs/patios are maintained in risky conditions when it rains or is windy.
- Expected improvement: a mobile app where technicians accept, execute and close OTs with evidence from the phone; the supervisor plans, supervises and reports with verifiable data; clients check status and validate conformity.
- Explicit case constraints: intermittent connectivity with offline check-in/check-out, diagnosis and photos plus automatic sync on reconnect; fast field registration; a public weather source for rain/wind alerts; Android devices; personal-data protection for technician photos and location.
- User profiles in the case: technician, maintenance supervisor/planner, client (site administrator).

### Recovered case material

The case and rubric files were removed from tracking in commit `145c8a9` ("chore: gitignore and remove context folders from tracking") and restored from that commit's parent on 2026-11-25 into `app/context/`. An identical duplicate set previously existed in `context(gitignoreit)/` (same blob hashes) and was not restored twice.

| File | Size | Contents |
| --- | --- | --- |
| `app/context/Caso_DSY1105 _ACIS.pdf` | 284 KB | The case brief: identification, organization context, current situation, problem, expected improvement, user tasks, required information, offline usage conditions, external weather source, success signals, Android/privacy restrictions |
| `app/context/Ev. Parcial 2_Estudiante_Encargo_DSY1105.pdf` | 912 KB | Midterm assignment and rubric (8%): functional interface, validated forms, functional navigation, state management, local persistence, native resources, animations, GitHub + Trello, README with student names/features/run steps |
| `app/context/Evaluación Parcial 3_Estudiante_Presentación_DSY1105.pdf` | 923 KB | Final presentation/defense rubric (32%): individual 15-minute demo in week 11–12, including live code modification |
| `app/context/Historias_Faltantes_ACIS.xlsx` | 7.5 KB | 12 additional user stories with full acceptance criteria, all marked `Pendiente`: OT detail, reject/reassign, cancel, check-in as state transition, offline activities/materials, signed conformity, catalog update/delete/query, sync conflicts, SLA rules, technician availability, user/role management |
| `app/context/deepseek_csv_20261016_57c411.txt` | 14 KB | Generated backlog: 9 epics (EP-01…EP-09) and 38 user stories with acceptance criteria |
| `app/context/repositorios de referencia.txt` | 58 B | Reference repository URL |

`app/context/` is still listed in `.gitignore` (as are `context/` and `context(gitignoreit)/`), so these restored files are present locally but untracked. Remove that ignore rule if they should be committed with the project.

## 2. Stack and build

- Kotlin `2.2.10`, AGP `9.3.3`, Gradle wrapper `9.8.2`.
- Jetpack Compose with Material 3 (BOM `2026.02.01`), Navigation Compose `2.7.7`, icons-extended.
- Android: local SQLite through `SQLiteOpenHelper`, `HttpURLConnection` + `org.json` for sync (no third-party HTTP dependency).
- Backend: Python 3.14, FastAPI, Pydantic, standard-library `sqlite3` (WAL), uvicorn, pytest.
- MVVM with `AndroidViewModel` + `StateFlow`/Compose state; synchronous repository calls on the caller's coroutine/dispatcher.
- `compileSdk` via `release(37)`, `targetSdk` 37, `minSdk` 24; Java source/target compatibility 11. The README previously recommended JDK 17 or newer to run Gradle.
- `namespace` and `applicationId`: `com.example.myapplication`; app label `ACIS Servicios Técnicos`; version 1.0 (code 1).
- Configuration cache is enabled; no custom lint rules or baseline exist (`lintDebug` is available as a standard AGP task).
- Commands: `.\gradlew.bat assembleDebug`, `.\gradlew.bat testDebugUnitTest`. Debug APK path: `app/build/outputs/apk/debug/app-debug.apk`.

### Capturing logcat errors

`scripts/capture-logcat.ps1` writes the app's recent logs and crash stack traces to `logs/logcat.txt` (git-ignored) so they can be inspected after a failure:

```powershell
# One-shot snapshot of the app's logs + crash blocks
powershell -ExecutionPolicy Bypass -File scripts/capture-logcat.ps1

# Clear the buffers, then stream live until Ctrl+C
powershell -ExecutionPolicy Bypass -File scripts/capture-logcat.ps1 -Clear -Follow

# Include every app's crashes and global error logs (noisy)
powershell -ExecutionPolicy Bypass -File scripts/capture-logcat.ps1 -All
```

The script resolves `adb` from `local.properties` (`sdk.dir`), `ANDROID_HOME`, or `PATH`, and requires the phone to be connected with USB debugging.


## 3. Architecture and navigation

- `MainActivity` creates one `AppViewModel` and hosts `AppNavigation` inside the Compose theme with `Scaffold` and edge-to-edge.
- `AppNavigation` uses a real `NavHost` starting at `login`, registering 15 destinations: `login`, `jornada`, `detalle`, `checkin`, `ejecucion`, `evidencias`, `cierre`, `sync`, `dashboard`, `jefe_detalle`, `crear`, `agenda`, `catalogo`, `cliente`, `cliente_detalle`. The route constant `CREAR_USUARIO` exists but has no composable and no navigation call.
- Back-stack rules: entering from login pops `login` inclusively; logout navigates to `login` and pops the whole graph; navigating to an already-present route pops back to it instead of pushing a duplicate. Global fade + slide transitions are applied to the `NavHost`.
- `AppViewModel` holds session fields, OT list/selection, catalogs, check-in, events, activities, materials, evidence, conformity, sync items and connectivity. `AuthViewModel` validates credentials against SQLite; only these two ViewModels exist.
- Repository layer: `OtRepository` (synchronous wrappers) → `LocalDatabaseHelper`. `MockRepository` is now only the seed-data source used by the helper, the `defaultOT` last-resort fallback in `AppViewModel`, and tests.
- Sync: SQLite triggers in database v8 append every local insert/update/delete to an `outbox` table. `SyncEngine` pushes those operations, uploads evidence photos, and pulls server changes with a cursor. Suppressed triggers prevent pulled rows from being pushed back.

## 4. Local database — `prototipo_acis.db`, version 8

Twelve domain tables, plus `outbox` (`op_id`, `entity`, `entity_id`, `action`, `queued_at`, `attempts`, `last_error`, `remote_id`, `remote_path`) and `sync_meta` (`pull_cursor`, `suppress_outbox`, `outbox_backfilled`). Every domain table also has `server_version` and `updated_at`; `evidence` has `remote_id`/`remote_path` so the phone keeps the local JPEG path after upload.

| Table | Columns |
| --- | --- |
| `ots` | `id`, `cliente`, `local`, `direccion`, `equipo`, `equipoId`, `tipo`, `prioridad`, `estado`, `sla`, `distancia`, `descripcion`, `exterior`, `cliente_id`, `local_id`, `tecnico_id`, `programada_para`, `creada_en`, `aceptada_en`, `check_in_en`, `check_out_en`, `cerrada_en`, `conformada_en`, `diagnostico` |
| `clients` | `id`, `nombre`, `contacto`, `email`, `telefono`, `activo` |
| `locations` | `id`, `cliente_id`, `nombre`, `direccion`, `comuna`, `latitud`, `longitud`, `activo` |
| `equipment` | `id`, `local_id`, `nombre`, `tipo`, `exterior`, `ultima_mantencion`, `activo` |
| `materials` | `id`, `ot_id`, `nombre`, `cantidad`, `unidad` |
| `sync_items` | `id`, `tipo`, `detalle`, `icono` |
| `users` | `id`, `username`, `role`, `name`, `password_hash`, `telefono`, `disponible`, `activo`, `cliente_id` |
| `evidence` | `id`, `ot_id`, `path`, `created_at`, `comentario` |
| `check_ins` | `ot_id`, `latitude`, `longitude`, `accuracy`, `created_at`, `source` |
| `ot_events` | `id`, `ot_id`, `tipo`, `actor`, `detalle`, `created_at` |
| `ot_activities` | `id`, `ot_id`, `descripcion`, `completada`, `created_at` |
| `ot_conformities` | `ot_id`, `firmante`, `observacion`, `conforme`, `created_at` |

Indexes: `idx_ots_tecnico`, `idx_events_ot`, `idx_activities_ot`, `idx_materials_ot`. There are no foreign keys, triggers, check constraints or explicit transactions; `deleteOt` removes child rows manually.

Seed data (on first creation and partially on v7 migration): 4 clients, 4 locations, 4 equipment items, 4 OTs (`OT-1042`…`OT-1045`), 12 material rows, 8 status events, 4 sync items and 5 users, all with the unsalted SHA-256 hash of `password123`. Seed OT/event timestamps are generated relative to "today" at class-load time, not historical data. The v7 migration overwrites seeded catalog/user/OT rows by id and re-inserts seed events without a duplicate guard; reassignment clears acceptance/check-in/check-out times but leaves `cerrada_en`/`conformada_en` intact.

## 5. What is implemented

### Authentication

- Login validates username (non-blank), password (non-blank, ≥8 characters) and credentials against `users` with role, hash and `activo = 1` in the same query. Roles are `tecnico`, `jefe`, `cliente`.
- Seeded users: `cristian.rojas` (technician), `camila.vega`, `diego.herrera` (technicians), `gerardo.jefe` (supervisor), `maria.cliente` (client, `cliente_id = 1`). All use `password123`.
- There is no session persistence: `AppViewModel` keeps in-memory fields with hardcoded defaults and resets them on logout. `AuthViewModel.loginError` is separate from `AppViewModel.login`.

### OT state machine and technician flow

`OtWorkflow` defines eight string states: `Pendiente`, `Asignada`, `Aceptada`, `En ejecución`, `Cerrada`, `Conformada`, `Rechazada por cliente`, `Cancelada`. Predicates enforce: only the assigned technician may accept/reject/check-in/execute; check-in requires `Aceptada`; closing requires `En ejecución` plus diagnosis, activity and evidence; only `Cerrada` may be conformed; final states are `Conformada`, `Rechazada por cliente`, `Cancelada`. Enforcement lives in `AppViewModel`; the repository itself accepts arbitrary status strings.

- Technician list/detail screens show assigned OTs, accept or reject (reason 10–300), and follow the next-step hint.
- Check-in uses real Android location (`LocationManager`, fine/coarse runtime permissions, 15 s timeout, cached fallback, settings shortcut, explicit "Continuar sin GPS") and persists coordinates, accuracy, source (`gps`/`network`/`last_known`/`none`), timestamp, state change, event and sync item.
- Diagnosis (`ots.diagnostico`), activities (`ot_activities`) and materials (`materials`) are persisted. Material quantity edits stay in Compose state until "Guardar materiales" or "Continuar al cierre".
- Evidence uses the real camera (`ActivityResultContracts.TakePicture`), runtime camera permission, `FileProvider`, JPEG files in `filesDir/evidencias/`, persisted paths in `evidence`, thumbnails from disk, comments, deletion of both row and file.
- Closing validates diagnosis/activities/evidence, sets `Cerrada`, `check_out_en` and `cerrada_en` to the same real timestamp, and writes an event and sync item.
- Almost every action appends a row to `ot_events` with actor, detail and timestamp.

### Supervisor

- Dashboard counts open/operating/closed-today/pending-assignment OTs and available technicians from live data; no 85% clamp exists.
- Create OT with cascading client/location/equipment selectors, type/priority chips, optional immediate assignment, inline validation and hardcoded `sla`/`distancia` values; failed assignment rolls the new OT back.
- Reassign/cancel existing OTs with validation (reason 10–500) and events; view dynamic traceability.
- Weekly agenda with technician filter and scheduled/unscheduled visits.
- Catalog screen has create/update/activate-deactivate for technicians, clients, locations and equipment, with guards against deactivating entities with open OTs. There is no delete action and no materials catalog.

### Client

- Tracking list and OT detail with status, dynamic event history and evidence thumbnails.
- Conformity: approve or reject (`Conformada` / `Rechazada por cliente`) with typed signer name, observations, checkbox and persisted `ot_conformities` row. There is no drawn signature image.

### Validation

`validation/Validators.kt` provides `loginUsername`, `loginPassword` and `evidenceComment` (used by login and evidence screens) plus `otCliente`, `otEquipo` and `otDescripcion` (defined but unused). Most other forms validate inline in the screens or in `AppViewModel`; error UI is `isError`/`supportingText` or red helper text.

## 6. Limitations and simulations

- **Sync scope:** the durable queue is now the `outbox` table; `sync_items` is only the human-readable activity list and is cleared after a successful sync. Push retries keep failed operations with an error message. Conflicts are not merged: a pulled change is skipped while a local operation is pending for the same entity/id, so the local edit wins and is pushed later.
- **Development transport:** the tunnel is a VS Code dev tunnel, not hosted infrastructure. It dies when VS Code/sleeps; the URL must be refreshed in `local.properties`. No server-side authentication beyond the shared dev API key, no per-device tokens, no TLS certificate management in the app itself.
- **Weather:** `AppViewModel.scenario` defaults to `"normal"`; `changeScenario` has no caller, so rain banners in dashboard/agenda/jornada are unreachable. No weather API or forecast data is consumed. A static outdoor-equipment warning on OT creation is independent of the scenario.
- **SLA/distance:** stored as free-text strings (`Alta → "2h"`, `Media → "4h"`, otherwise `"6h"`, `distancia = "—"` for new OTs). `monthlyCompliancePercentage` and `atRiskSlaCount` are computed in `AppViewModel` but displayed nowhere; no time-based SLA or breach calculation exists.
- **Signature:** typed name, not a drawn/stored image or certificate.
- **Identity:** unsalted SHA-256, shared demo password, no password complexity rule beyond 8 characters in login, no account lockout, no persistent session.
- **Domain data:** no per-record conflict resolution or vector clocks, no immutable audit log beyond `ot_events`, no geofencing, no distance computed from GPS, no EXIF geotagging, no gallery picker. Evidence JPEGs are uploaded, but the local file remains the one shown in the app.
- **Catalogs:** no deletion (only `activo` flags), no technical equipment fields such as brand/model/serial/capacity beyond the existing fields, no materials catalog.
- **Tests:** 26 Android unit tests and 9 backend API tests exist; there are no ViewModel/UI tests or on-device sync tests.

## 7. Corrections to the two deleted documents

| Old claim | Actual state |
| --- | --- |
| Database v3 with 6 tables | v8 with 12 domain tables plus outbox/sync metadata, including history/evidence/check-in/activity/conformity tables |
| 3 seeded users, password not validated or stored | 5 users, role + `activo` + SHA-256 hash validated against SQLite |
| Clients/equipment seeded only, no CRUD | Both have create/update/activate-deactivate in `JefeCatalogoScreen`; materials still have no catalog CRUD |
| No timestamps, status history, technician assignment or evidence records | Timestamps, `ot_events`, `tecnico_id`, `evidence` and `check_ins` are persisted |
| Diagnosis/activities/materials only in Compose state | Persisted to SQLite (materials saved on explicit action) |
| Closing does not set `Cerrada` | Closing validates inputs and sets `Cerrada` with check-out/close timestamps |
| Camera appends a text item; GPS hardcoded | Real `TakePicture` + `FileProvider` camera and real `LocationManager` GPS with fallbacks |
| SLA compliance clamped to 85%; technician count hardcoded | No clamp; compliance/risk values unused; available technicians counted from catalog |
| No audit trail or status timestamps | `ot_events` with actor/detail/created_at plus OT milestone columns |
| Five unit tests passed | 26 `@Test` methods in 4 classes (+1 instrumented test) |
| "Source of truth is the code; `PROJECT_CONTEXT.md` may be outdated" | That document was indeed outdated; this file supersedes both older documents |

## 8. Microservice and VS Code port forwarding

The phone does **not** connect to the PC by USB for sync. USB is only for installing/debugging the APK. The path is:

`phone (app) → https://<forwarded-url> → VS Code tunnel → backend on PC at 127.0.0.1:8000`

1. In `backend/`: `python -m venv .venv`, `.\.venv\Scripts\Activate.ps1`, `python -m pip install -r requirements.txt`, `python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000`.
2. In VS Code **Terminal → Ports**: forward `8000`, set visibility to **Public** (a native Android app cannot do the Microsoft private-tunnel login), and copy the **Forwarded Address**.
3. Put that URL into `local.properties` as `acis.backend.url=https://...` (see `local.properties.example`); keep `acis.api.key=acis-dev-key` or set `ACIS_API_KEY` to match on the server.
4. Install the debug APK and use the app normally. Offline writes stay queued; reconnecting triggers an automatic sync, or use **Sincronización → Sincronizar ahora**.

The forwarded URL changes when the tunnel is recreated; change the config, not Kotlin code. The PC and VS Code must stay awake. Backend API docs are at `http://127.0.0.1:8000/docs`; the durable DB is `backend/data/acis.db` and photos are in `backend/data/evidence/`.

Endpoints: `GET /health`, `POST /sync/push` (per-item results + idempotency by `op_id`), `GET /sync/pull?since=<cursor>&limit=<n>`, `POST /evidence/{ot_id}` (multipart JPEG).

### Troubleshooting sync

- `acis.backend.url` from `local.properties` is compiled into `BuildConfig.ACIS_BACKEND_URL`. After changing it you must rebuild and reinstall (`.\gradlew.bat :app:installDebug`). Android Studio's Apply Changes cannot update it because it is an inlined constant, so a stale APK keeps using the old URL.
- The sync network call runs off the UI thread (`withContext(Dispatchers.IO)` in `AppViewModel.syncAll`). Running it on the main thread throws `NetworkOnMainThreadException` (whose message is `null`), which the UI reports as "No se pudo contactar al microservicio: error de red".
- The real error is in logcat: `adb logcat -s ACIS_SYNC` prints the base URL, each HTTP method/path, the response code, and the full exception stack trace.

### Inspecting the server data

The microservice keeps everything in `backend/data/acis.db` (SQLite, WAL mode); photos are in `backend/data/evidence/`. You can inspect it three ways:

- **GUI:** open `backend/data/acis.db` with [DB Browser for SQLite](https://sqlitebrowser.org/).
- **API:** `GET /sync/pull?since=0&limit=500` with header `X-API-Key: acis-dev-key` returns every logged change as JSON (`http://127.0.0.1:8000/docs` is interactive).
- **Python (table row counts):**
  ```powershell
  @'
  import sqlite3
  c = sqlite3.connect("backend/data/acis.db")
  for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"):
      print(t, c.execute("select count(*) from " + t).fetchone()[0])
  '@ | backend\.venv\Scripts\python.exe -
  ```

### Multiple devices

Every device points at the same `acis.backend.url` + `acis.api.key`, so they share one server database. Each device keeps its own local SQLite/outbox, pushes its operations (deduplicated by `op_id`), then pulls changes after its own cursor (`/sync/pull?since=`). Changes from device A are therefore downloaded by device B on its next sync and vice versa. The server owns `server_version`/`updated_at` and increments the version on each accepted write, so the last accepted write wins per row. The server must stay running for devices to converge.

## 9. Tests and verification status

- `ValidatorsTest`: 6 tests (login fields and evidence comment).
- `PasswordHasherTest`: 2 tests (deterministic SHA-256, different inputs differ).
- `OtWorkflowTest`: 9 tests (state set, assignment/acceptance/check-in/close/conformity/cancel predicates, happy path, next-step descriptions).
- `MockRepositoryTest`: 9 tests (seed ID uniqueness, required fields, known states, catalog references, sync fields, technician/schedule defaults).
- `ExampleInstrumentedTest`: 1 test asserting the package name.
- `backend/test_api.py`: 9 tests (auth, idempotency, per-item errors, cursor pull, full entity round-trip, photo upload).
- Verified: `python -m pytest -q` in `backend/` (9 passed) and `.\gradlew.bat assembleDebug testDebugUnitTest` (BUILD SUCCESSFUL, 26 Android unit tests). No on-device sync test has been run.
- Git remote: `https://github.com/Benjamin-A-L-duocuc/prototipo1-mobiles`; branch `main`. Student names for the midterm README requirement must be supplied from the actual submission.
