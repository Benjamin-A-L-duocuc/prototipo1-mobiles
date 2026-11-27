# Handoff — sync fix + class organization (2026-11-27)

## What was wrong

The app never sent any sync request. The backend DB stayed empty and the UI showed
`No se pudo conectar al microservicio: error de red`.

Root cause confirmed from logcat:

```
android.os.NetworkOnMainThreadException
  at com.example.myapplication.util.SyncEngine.request(SyncEngine.kt)
  at com.example.myapplication.viewmodel.AppViewModel.syncAll(AppViewModel.kt)
  at ... Compose AndroidUiDispatcher ... main thread
```

`syncAll()` is launched from Compose on `Dispatchers.Main` and called the blocking
`HttpURLConnection` code in `SyncEngine.syncNow()` directly. Android blocks all
network calls on the main thread, so the request never left the phone. The
exception had a null message, which is why the UI only said `error de red`.

The tunnel and backend were fine all along:
- `https://3jkrdc34-8000.brs.devtunnels.ms/health` returns JSON anonymously.
- `GET /sync/pull` and `POST /sync/push` work from PC with `X-API-Key: acis-dev-key`.
- Phone browser loads `/health` fine; phone DNS/TCP 443 works even as the app UID.
- Installed APK had the correct HTTPS URL (not the old `10.0.2.2`).

## Changes made

### 1. Actual fix
- `app/src/main/java/com/example/myapplication/viewmodel/AppViewModel.kt`
  - `syncAll()` now calls `syncEngine.syncNow(...)` inside
    `withContext(Dispatchers.IO) { ... }`.
  - Added imports `kotlinx.coroutines.Dispatchers` and `kotlinx.coroutines.withContext`.

### 2. Diagnostics (so failures are never silent again)
- `app/src/main/java/com/example/myapplication/util/SyncEngine.kt`
  - Added `android.util.Log`, tag `ACIS_SYNC`.
  - Logs `syncNow` start (URL + pending count), each request method/path/HTTP status,
    exceptions with class name + stack trace, and warns on non-JSON responses
    (e.g. a tunnel login/interstitial HTML page).
  - `describe(error)` returns `ClassName: message` with `(sin mensaje)` fallback.
  - Persisted `outbox.last_error` and UI messages now use that detail instead of
    the null-message fallback (`Error de red` / `Error local`).
  - No API key or payload values are logged.

### 3. Class organization (behavior-preserving, no logic changes)
Split `model/OT.kt` into one data class per file, keeping package
`com.example.myapplication.model`:
`OT` (kept in `OT.kt`), `Material`, `SyncItem`, `Evidence`, `CheckIn`,
`TimelineItem`, `ClienteInfo`, `TecnicoInfo`, `Cliente`, `LocalComercial`,
`Equipo`, `Tecnico`, `OtEvento`, `ActividadOT`, `Conformidad`, `UserSession`.

Split `model/SyncModels.kt` into `OutboxOperation.kt`, `ServerChange.kt`,
`SyncOutcome.kt`; deleted `SyncModels.kt`.

Moved `LocationResult` out of `util/LocationProvider.kt` into
`model/LocationResult.kt`; added the model import to `LocationProvider.kt` and
changed the import in `view/tecnico/TecnicoCheckInScreen.kt`.

`data/LocalDatabaseHelper.kt` was intentionally left untouched (one class, not
a multi-class file).

## Verification done

- `.\gradlew.bat assembleDebug testDebugUnitTest --console=plain` → BUILD SUCCESSFUL.
- Fixed APK installed on the connected phone with
  `adb install -r app\build\outputs\apk\debug\app-debug.apk`.
- Last backend check still showed 0 rows because the fresh sync tap had not been
  confirmed yet. **This is the only remaining verification.**

## Next agent: finish verification

1. Ask the user to open the app → Sincronización → tap **Sincronizar ahora**.
2. Watch logcat:
   ```powershell
   $adb='C:\Users\co-alumno\AppData\Local\Android\Sdk\platform-tools\adb.exe'
   & $adb logcat -c
   & $adb logcat -v threadtime -s ACIS_SYNC:V
   ```
   Expect `POST /sync/push -> HTTP 200`, then `GET /sync/pull?... -> HTTP 200`.
3. Check backend rows:
   ```powershell
   .\backend\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('backend/data/acis.db'); print([(t, c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0]) for t in ('change_log','ots','clients','sync_ops','evidence')])"
   ```
   `change_log` should become non-zero.
4. Two `evidence/1` outbox rows previously failed with `Error local` (stale local
   file after reinstall). With the IO fix they may now upload; if they still
   fail, inspect the new `last_error` in the app DB:
   ```powershell
   $adb='C:\Users\co-alumno\AppData\Local\Android\Sdk\platform-tools\adb.exe'
   cmd /c "`"$adb`" exec-out run-as com.example.myapplication cat databases/prototipo_acis.db > phone_db.sqlite"
   ```
5. If anything still fails, the logcat `ACIS_SYNC` lines give the exact cause.

## Environment notes

- `local.properties` holds `acis.backend.url=https://3jkrdc34-8000.brs.devtunnels.ms/`
  and `acis.api.key=acis-dev-key` (gitignored, do not commit).
- adb: `C:\Users\co-alumno\AppData\Local\Android\Sdk\platform-tools\adb.exe`.
- Phone serial seen: `ZT3226JXRX`.
- Pre-existing staged file `.idea/markdown.xml` was left as-is.
