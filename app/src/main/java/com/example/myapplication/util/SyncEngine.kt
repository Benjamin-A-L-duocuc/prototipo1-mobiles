package com.example.myapplication.util

import android.util.Log
import com.example.myapplication.BuildConfig
import com.example.myapplication.data.repository.OtRepository
import com.example.myapplication.model.OutboxOperation
import com.example.myapplication.model.ServerChange
import com.example.myapplication.model.SyncOutcome
import org.json.JSONArray
import org.json.JSONObject
import java.io.DataOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

/**
 * Offline-first bridge to the local FastAPI microservice.
 *
 * Local SQLite and the outbox are always written first by the app. This class
 * only sends queued operations and pulls acknowledged server changes; it never
 * deletes local data before the server has answered.
 */
class SyncEngine(private val repository: OtRepository) {

    private val baseUrl: String = BuildConfig.ACIS_BACKEND_URL.trim().trimEnd('/')
    private val apiKey: String = BuildConfig.ACIS_API_KEY

    private val keyColumns = mapOf(
        "ots" to "id", "clients" to "id", "locations" to "id", "equipment" to "id",
        "materials" to "id", "sync_items" to "id", "users" to "id", "evidence" to "id",
        "check_ins" to "ot_id", "ot_events" to "id", "ot_activities" to "id",
        "ot_conformities" to "ot_id"
    )

    fun syncNow(deviceId: String): SyncOutcome {
        if (baseUrl.isBlank() || !baseUrl.startsWith("http")) {
            return SyncOutcome(false, message = "Configura acis.backend.url en local.properties.")
        }

        val ops = repository.getPendingOutboxOperations(MAX_BATCH)
        Log.i(TAG, "syncNow: url=$baseUrl pending=${ops.size}")
        var accepted = 0
        var rejected = 0
        val errors = mutableListOf<String>()
        val sendable = mutableListOf<Pair<OutboxOperation, JSONObject>>()

        ops.forEach { op ->
            try {
                val built = buildOperation(op)
                if (built.optBoolean("handled_locally")) {
                    accepted++
                } else {
                    sendable += op to built
                }
            } catch (e: Exception) {
                val detail = describe(e)
                Log.e(TAG, "buildOperation failed for ${op.entity}/${op.entityId}: $detail", e)
                rejected++
                errors += "${op.entity}/${op.entityId}: $detail"
                repository.failOutboxOperation(op.opId, detail)
            }
        }

        if (sendable.isNotEmpty()) {
            val payload = JSONObject().apply {
                put("device_id", deviceId)
                put("ops", JSONArray().apply { sendable.forEach { put(it.second) } })
            }

            try {
                val response = request("/sync/push", "POST") { conn ->
                    conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                    conn.doOutput = true
                    conn.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
                    readJson(conn)
                }
                val results = response.optJSONArray("results") ?: JSONArray()
                val byOpId = (0 until results.length()).associate { i ->
                    val item = results.getJSONObject(i)
                    item.optString("op_id") to item
                }
                sendable.forEach { (op, _) ->
                    val result = byOpId[op.opId]
                    when {
                        result == null -> {
                            rejected++
                            errors += "${op.entity}/${op.entityId}: sin respuesta del servidor"
                            repository.failOutboxOperation(op.opId, "Sin respuesta del servidor")
                        }
                        result.optString("status") in setOf("accepted", "duplicate") -> {
                            accepted++
                            repository.ackOutboxOperation(op.opId)
                        }
                        else -> {
                            rejected++
                            val reason = result.optString("reason", "rechazado")
                            errors += "${op.entity}/${op.entityId}: $reason"
                            repository.failOutboxOperation(op.opId, reason)
                        }
                    }
                }
            } catch (e: Exception) {
                val detail = describe(e)
                Log.e(TAG, "push failed: $detail", e)
                sendable.forEach { (op, _) -> repository.failOutboxOperation(op.opId, detail) }
                return SyncOutcome(
                    ok = false,
                    pushed = ops.size,
                    rejected = rejected + sendable.size,
                    message = "No se pudo contactar al microservicio: $detail"
                )
            }
        }

        val pulled = try {
            pullChanges()
        } catch (e: Exception) {
            val detail = describe(e)
            Log.e(TAG, "pull failed: $detail", e)
            return SyncOutcome(
                ok = false,
                pushed = ops.size,
                accepted = accepted,
                rejected = rejected,
                message = "Datos enviados, pero no se pudo descargar: $detail"
            )
        }

        val ok = rejected == 0 && errors.isEmpty()
        return SyncOutcome(
            ok = ok,
            pushed = ops.size,
            accepted = accepted,
            rejected = rejected,
            pulled = pulled,
            message = if (ok) {
                if (ops.isEmpty() && pulled == 0) "Todo está sincronizado." else "Sincronización completada."
            } else errors.take(2).joinToString(" · ")
        )
    }

    private fun buildOperation(op: OutboxOperation): JSONObject {
        if (op.entity == "evidence" && op.action == "upsert") {
            return buildEvidenceOperation(op)
        }

        val serverEntityId = if (op.entity == "evidence" && op.remoteId.isNotBlank()) op.remoteId else op.entityId
        val snapshot = repository.getEntitySnapshot(op.entity, op.entityId)
        val payload = JSONObject()
        if (snapshot != null) {
            snapshot.forEach { (key, value) -> payload.put(key, value ?: JSONObject.NULL) }
            if (op.entity == "evidence" && op.remoteId.isNotBlank()) {
                payload.put("id", op.remoteId.toLongOrNull() ?: op.remoteId)
            }
            if (op.entity == "evidence" && op.remotePath.isNotBlank()) {
                payload.put("path", op.remotePath)
            }
        } else {
            val key = keyColumns[op.entity] ?: throw IllegalArgumentException("Entidad desconocida: ${op.entity}")
            payload.put(key, coerceKey(op.entity, serverEntityId))
        }

        return JSONObject().apply {
            put("op_id", op.opId)
            put("entity", op.entity)
            put("entity_id", serverEntityId)
            put("action", op.action)
            put("payload", payload)
            put("device_time", op.queuedAt)
            put("client_version", op.attempts + 1)
        }
    }

    /**
     * Photos are uploaded as files first. The returned server id/path are kept
     * locally so the gallery still reads the original file and later edits
     * update the same server row.
     */
    private fun buildEvidenceOperation(op: OutboxOperation): JSONObject {
        if (op.remoteId.isBlank()) {
            val snapshot = repository.getEntitySnapshot("evidence", op.entityId)
                ?: throw IllegalStateException("La evidencia ya no existe localmente")
            val localPath = snapshot["path"] as? String
            val file = if (localPath.isNullOrBlank()) null else File(localPath)
            if (file == null || !file.exists()) {
                throw IllegalStateException("El archivo de la evidencia no existe localmente")
            }

            val response = uploadFile(file, op, snapshot)
            val serverId = response.optString("entity_id")
            val serverPath = response.optString("file")
            if (serverId.isBlank() || serverPath.isBlank()) {
                throw IllegalStateException("El servidor no confirmó la evidencia")
            }
            repository.setEvidenceRemote(op.entityId.toLong(), serverId, serverPath)
            repository.ackOutboxOperation(op.opId)
            return JSONObject().apply { put("op_id", op.opId); put("handled_locally", true) }
        }

        val snapshot = repository.getEntitySnapshot("evidence", op.entityId).orEmpty()
        val payload = JSONObject()
        snapshot.forEach { (key, value) -> payload.put(key, value ?: JSONObject.NULL) }
        payload.put("id", op.remoteId.toLongOrNull() ?: op.remoteId)
        if (op.remotePath.isNotBlank()) payload.put("path", op.remotePath)
        return JSONObject().apply {
            put("op_id", op.opId)
            put("entity", "evidence")
            put("entity_id", op.remoteId)
            put("action", "upsert")
            put("payload", payload)
            put("device_time", op.queuedAt)
            put("client_version", op.attempts + 1)
        }
    }

    private fun uploadFile(file: File, op: OutboxOperation, snapshot: Map<String, Any?>): JSONObject {
        val boundary = "----ACIS${UUID.randomUUID().toString().replace("-", "")}"
        val body = StringBuilder()
        body.append("--$boundary\r\n")
        body.append("Content-Disposition: form-data; name=\"comentario\"\r\n\r\n")
        body.append((snapshot["comentario"] as? String).orEmpty().take(300)).append("\r\n")
        body.append("--$boundary\r\n")
        body.append("Content-Disposition: form-data; name=\"created_at\"\r\n\r\n")
        body.append((snapshot["created_at"] as? Number)?.toLong() ?: System.currentTimeMillis()).append("\r\n")
        body.append("--$boundary\r\n")
        body.append("Content-Disposition: form-data; name=\"file\"; filename=\"evidencia.jpg\"\r\n")
        body.append("Content-Type: image/jpeg\r\n\r\n")

        val prefix = body.toString().toByteArray(Charsets.UTF_8)
        val suffix = "\r\n--$boundary--\r\n".toByteArray(Charsets.UTF_8)
        val bytes = prefix + file.readBytes() + suffix

        return request("/evidence/${op.entityId}", "POST") { conn ->
            conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
            conn.doOutput = true
            DataOutputStream(conn.outputStream).use { it.write(bytes) }
            readJson(conn)
        }
    }

    private fun pullChanges(): Int {
        val since = repository.getSyncCursor()
        val response = request("/sync/pull?since=$since&limit=$PULL_LIMIT", "GET") { readJson(it) }
        val array = response.optJSONArray("changes") ?: JSONArray()
        val changes = mutableListOf<ServerChange>()
        for (i in 0 until array.length()) {
            val item = array.getJSONObject(i)
            val payloadObject = item.optJSONObject("payload") ?: JSONObject()
            val payload = mutableMapOf<String, Any?>()
            payloadObject.keys().forEach { key ->
                val value = payloadObject.get(key)
                payload[key] = if (value == JSONObject.NULL) null else value
            }
            changes += ServerChange(
                cursor = item.optLong("cursor"),
                entity = item.optString("entity"),
                entityId = item.optString("entity_id"),
                action = item.optString("action"),
                payload = payload,
                version = item.optInt("version"),
                createdAt = item.optLong("created_at")
            )
        }
        if (changes.isNotEmpty()) repository.applyServerChanges(changes)
        return changes.size
    }

    private fun request(path: String, method: String, body: (HttpURLConnection) -> JSONObject): JSONObject {
        val connection = URL(baseUrl + path).openConnection() as HttpURLConnection
        connection.requestMethod = method
        connection.connectTimeout = 10_000
        connection.readTimeout = 20_000
        connection.setRequestProperty("X-API-Key", apiKey)
        connection.setRequestProperty("Accept", "application/json")
        try {
            val response = body(connection)
            val status = connection.responseCode
            Log.d(TAG, "$method $path -> HTTP $status")
            if (status >= 400) {
                throw IllegalStateException("HTTP $status: ${response.optString("detail", "error")}")
            }
            return response
        } catch (e: Exception) {
            Log.e(TAG, "$method $path failed: ${describe(e)}", e)
            throw e
        } finally {
            connection.disconnect()
        }
    }

    private fun readJson(connection: HttpURLConnection): JSONObject {
        val stream = if (connection.responseCode < 400) connection.inputStream else connection.errorStream
        val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
        if (text.isNotBlank() && !text.trimStart().startsWith("{")) {
            Log.w(TAG, "Non-JSON response (${text.length} chars): ${text.take(200)}")
        }
        return if (text.isBlank()) JSONObject() else JSONObject(text)
    }

    private fun coerceKey(entity: String, value: String): Any {
        val key = keyColumns[entity]
        return if (key == "id" && entity != "ots" && entity != "equipment") {
            value.toLongOrNull() ?: value
        } else if (entity == "ots" || entity == "equipment") {
            value
        } else if (key == "id") {
            value.toLongOrNull() ?: value
        } else value
    }

    companion object {
        private const val TAG = "ACIS_SYNC"
        private const val MAX_BATCH = 200
        private const val PULL_LIMIT = 200

        private fun describe(error: Throwable): String =
            "${error.javaClass.name}: ${error.message ?: "(sin mensaje)"}"
    }
}
