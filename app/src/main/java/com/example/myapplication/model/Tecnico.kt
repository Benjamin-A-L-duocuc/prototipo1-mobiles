package com.example.myapplication.model

data class Tecnico(
    val id: Long,
    val username: String,
    val nombre: String,
    val telefono: String,
    val disponible: Boolean,
    val activo: Boolean = true
)
