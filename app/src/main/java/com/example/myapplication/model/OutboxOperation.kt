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
