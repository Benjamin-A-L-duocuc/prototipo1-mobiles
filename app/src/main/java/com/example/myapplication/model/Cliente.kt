package com.example.myapplication.model

data class Cliente(
    val id: Long,
    val nombre: String,
    val contacto: String,
    val email: String,
    val telefono: String,
    val activo: Boolean = true
)
