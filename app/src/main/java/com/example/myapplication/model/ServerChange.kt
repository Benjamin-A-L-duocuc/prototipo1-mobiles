package com.example.myapplication.model

data class ServerChange(
    val cursor: Long,
    val entity: String,
    val entityId: String,
    val action: String,
    val payload: Map<String, Any?>,
    val version: Int,
    val createdAt: Long
)
