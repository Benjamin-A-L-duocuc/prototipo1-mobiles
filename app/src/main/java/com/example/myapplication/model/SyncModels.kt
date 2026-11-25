package com.example.myapplication.model

data class OutboxOperation(
    val opId: String,
    val entity: String,
    val entityId: String,
    val action: String,
    val attempts: Int,
    val lastError: String,
    val queuedAt: Long,
    val remoteId: String = "",
    val remotePath: String = ""
)

data class ServerChange(
    val cursor: Long,
    val entity: String,
    val entityId: String,
    val action: String,
    val payload: Map<String, Any?>,
    val version: Int,
    val createdAt: Long
)

data class SyncOutcome(
    val ok: Boolean,
    val pushed: Int = 0,
    val accepted: Int = 0,
    val rejected: Int = 0,
    val pulled: Int = 0,
    val message: String = ""
)
