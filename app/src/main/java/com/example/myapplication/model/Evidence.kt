package com.example.myapplication.model

data class Evidence(
    val id: Long,
    val otId: String,
    val path: String,
    val createdAt: Long,
    val comentario: String = ""
)
