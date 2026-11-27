package com.example.myapplication.model

data class UserSession(
    val id: Long,
    val username: String,
    val nombre: String,
    val role: String,
    val tecnicoId: Long?,
    val clienteId: Long?
)
